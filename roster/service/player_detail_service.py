"""The player detail page: one player, one season, their games and statistics.

Keyed on ``Player`` -- the person-level identity -- never on one ``Playerlist``
row: a transfer closes a row and opens another for the same person, and the
page must keep one URL across it (issue #3237). A season is a path segment and
the page shows, for that season:

- the header the roster list row shows (same ``RosterRowSerializer`` fields and
  obfuscation),
- every appearance of the player in the season (one row per game their team
  played on a gameday they were selected for),
- the statistics attributed from scorecard v2 events, and
- how complete that data is: a game without recorded events is listed and
  marked (scorecard v1 rows are legacy and not attributable, an empty game is
  no events), never silently dropped.

The query count is fixed: the season's rows, participations, games, log rows,
event payloads and gameday snapshot are each read once with ``__in`` filters,
so a page costs the same with one game as with a hundred.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from django.db.models import Prefetch, Q

from django.utils.translation import gettext

from core.serializer_utils import Obfuscator
from gameevents.models import GameEvent
from gamedays.models import Gameday, Gameresult, Gameinfo, Season, TeamLog
from gamedays.service.draft_visibility import hide_drafts
from gamedays.service.team_permission import UserRequestPermission
from gamedays.service.team_urls import team_dashboard_url
from roster.models import Playerlist, PlayerlistGameday
from roster.serializers import RosterRowSerializer
from roster.service.player_event_stats import PlayerStats, attribute_player

RECORDED = "recorded"
LEGACY = "legacy"
NO_EVENTS = "no_events"
NO_GAME = "no_game"

# A season slug that is exactly a four-digit year: only then can a legacy row
# (season NULL) be attributed to it by its joined_on year, the rule
# RosterSeasonService.roster_for states for the roster page.
YEAR_SLUG_LENGTH = 4


def plain_year(slug):
    """The year a plain four-digit ``slug`` spells, else ``None``."""
    if slug and len(slug) == YEAR_SLUG_LENGTH and slug.isdigit():
        return int(slug)
    return None


@dataclass
class Appearance:
    """One game the player was available for, or a gameday without a game."""

    gameday: object
    team: object
    game: object = None
    opponent: object = None
    is_home: bool = False
    own_points: object = None
    opponent_points: object = None
    outcome: str = ""
    status: str = NO_GAME
    stats: PlayerStats = field(default_factory=PlayerStats)

    @property
    def league(self):
        return self.gameday.league

    @property
    def date(self):
        return self.gameday.date

    def display_stats(self):
        """The player's key numbers of this game as ``(label_key, value)``.

        Static label keys from this module's own gettext calls: the template
        renders them through ``{% translate %}``-free ``label`` strings, so
        makemessages still finds them as literals here.
        """
        return per_game_lines(self.stats)


def _yards(value):
    """A yardage with its translated unit."""
    return f"{value} {gettext('roster.player_detail.yards')}"


def per_game_lines(stats):
    """The non-zero numbers of one game, labelled in the active language."""
    lines = []
    if stats.points:
        lines.append((gettext("roster.player_detail.stat_points"), stats.points))
    if stats.touchdowns:
        lines.append(
            (gettext("roster.player_detail.stat_touchdowns"), stats.touchdowns)
        )
    if stats.pat1:
        lines.append((gettext("roster.player_detail.stat_pat1"), stats.pat1))
    if stats.pat2:
        lines.append((gettext("roster.player_detail.stat_pat2"), stats.pat2))
    if stats.pat_missed:
        lines.append(
            (gettext("roster.player_detail.stat_pat_missed"), stats.pat_missed)
        )
    if stats.safeties:
        lines.append((gettext("roster.player_detail.stat_safeties"), stats.safeties))
    if stats.interceptions:
        lines.append(
            (gettext("roster.player_detail.stat_interceptions"), stats.interceptions)
        )
    if stats.first_downs:
        lines.append(
            (gettext("roster.player_detail.stat_first_downs"), stats.first_downs)
        )
    if stats.pass_attempts:
        lines.append(
            (
                gettext("roster.player_detail.stat_passing"),
                f"{stats.pass_completions}/{stats.pass_attempts} · "
                f"{_yards(stats.pass_yards)}",
            )
        )
    if stats.pass_touchdowns:
        lines.append(
            (
                gettext("roster.player_detail.stat_pass_touchdowns"),
                stats.pass_touchdowns,
            )
        )
    if stats.interceptions_thrown:
        lines.append(
            (
                gettext("roster.player_detail.stat_interceptions_thrown"),
                stats.interceptions_thrown,
            )
        )
    if stats.rush_attempts:
        lines.append(
            (
                gettext("roster.player_detail.stat_rushing"),
                f"{stats.rush_attempts} · {_yards(stats.rush_yards)}",
            )
        )
    if stats.rush_touchdowns:
        lines.append(
            (
                gettext("roster.player_detail.stat_rush_touchdowns"),
                stats.rush_touchdowns,
            )
        )
    if stats.targets:
        lines.append(
            (
                gettext("roster.player_detail.stat_receiving"),
                f"{stats.receptions}/{stats.targets} · {_yards(stats.receiving_yards)}",
            )
        )
    if stats.receiving_touchdowns:
        lines.append(
            (
                gettext("roster.player_detail.stat_receiving_touchdowns"),
                stats.receiving_touchdowns,
            )
        )
    if stats.sacks_taken:
        lines.append(
            (gettext("roster.player_detail.stat_sacks_taken"), stats.sacks_taken)
        )
    if stats.tackles:
        lines.append((gettext("roster.player_detail.stat_tackles"), stats.tackles))
    if stats.deflections:
        lines.append(
            (gettext("roster.player_detail.stat_deflections"), stats.deflections)
        )
    return lines


def _row_in_season(row, season, participation_seasons):
    """The roster-season rule of RosterSeasonService, for one player's row."""
    if row.season_id == season.pk:
        return True
    if season.pk in participation_seasons.get(row.pk, ()):
        return True
    year = plain_year(season.slug)
    return row.season_id is None and year is not None and row.joined_on.year == year


def _score(result):
    """A team's own score from its result row: fh + sh, or ``None``."""
    if result is None or (result.fh is None and result.sh is None):
        return None
    return (result.fh or 0) + (result.sh or 0)


def _outcome(own, other):
    if own is None or other is None:
        return ""
    if own > other:
        return "win"
    if own < other:
        return "loss"
    return "draw"


class PlayerDetailService:
    """Builds the player detail page for one ``Player`` and one season."""

    def __init__(self, player, user_permission=None, actor=None):
        self.player = player
        self.actor = actor  # decides which draft gamedays the page may show
        self.user_permission = user_permission or UserRequestPermission()
        self._rows = None
        self._participations = None
        self._participation_seasons = None

    # -- the player's rows and gamedays, read once --------------------------

    @property
    def rows(self):
        if self._rows is None:
            self._rows = list(
                Playerlist.objects.filter(player=self.player)
                .select_related(
                    "team__club", "season", "sideline_role", "player__person"
                )
                .order_by("-joined_on", "-pk")
            )
        return self._rows

    @property
    def participations(self):
        if self._participations is None:
            self._participations = list(
                PlayerlistGameday.objects.filter(playerlist__player=self.player)
                .select_related(
                    "gameday",
                    "gameday__season",
                    "gameday__league",
                    "playerlist__team",
                )
                .order_by("gameday__date", "gameday_id", "pk")
            )
        return self._participations

    @property
    def participation_seasons(self):
        """Per roster row, the seasons its gamedays took part in."""
        if self._participation_seasons is None:
            seasons = defaultdict(set)
            for participation in self.participations:
                seasons[participation.playerlist_id].add(
                    participation.gameday.season_id
                )
            self._participation_seasons = seasons
        return self._participation_seasons

    def rows_for_season(self, season):
        """The player's rows of one season, by the roster-season rule."""
        if season is None:
            return []
        return [
            row
            for row in self.rows
            if _row_in_season(row, season, self.participation_seasons)
        ]

    def team_for_season(self, season):
        """The team a read of the season page is decided on.

        The header row of the season's rows -- the same row the page shows --
        so a transfer in a later season does not take the team account of an
        earlier season's team off its own player page. A season without rows
        falls back to the latest row, which is the header the page renders.
        """
        row = self._header_row(self.rows_for_season(season))
        return row.team if row is not None else None

    def seasons(self):
        """Every season with a row or an appearance, newest slug first."""
        participation_seasons = {p.gameday.season_id for p in self.participations}
        ids = {row.season_id for row in self.rows if row.season_id}
        ids |= {season_id for season_id in participation_seasons if season_id}
        years = {str(row.joined_on.year) for row in self.rows if row.season_id is None}
        if not ids and not years:
            return []
        return list(
            Season.objects.filter(Q(pk__in=ids) | Q(slug__in=years)).order_by("-slug")
        )

    def current_season(self):
        """The season of the current row, else the latest with data."""
        active = [row for row in self.rows if row.left_on is None]
        active_seasons = [row.season for row in active if row.season_id]
        if active_seasons:
            # A transfer leaves two active rows for a moment (or a data fix
            # does): the newest season wins, not the newest row.
            return max(active_seasons, key=lambda season: season.slug)
        seasons = self.seasons()
        return seasons[0] if seasons else None

    # -- the page ----------------------------------------------------------

    def page(self, season):
        rows = self.rows_for_season(season)
        participations = self._without_hidden_drafts(
            [
                participation
                for participation in self.participations
                if participation.gameday.season_id == season.pk
            ]
        )
        teams = {row.team_id: row.team for row in rows}
        gamedays = {}
        for participation in participations:
            gamedays[participation.gameday_id] = participation.gameday
        pairs = {
            (participation.gameday_id, participation.playerlist.team_id)
            for participation in participations
        }
        games = self._games(gamedays, teams)
        appearances = self._appearances(pairs, gamedays, teams, games)
        attribution = self._attribute(games, appearances)
        summary = attribution.totals
        recorded = sum(1 for appearance in appearances if appearance.status == RECORDED)
        league_counter = Counter(
            participation.gameday.league_id for participation in participations
        )
        league_by_id = {
            participation.gameday.league_id: participation.gameday.league
            for participation in participations
        }
        return {
            "player": self._header(rows, participations),
            "player_model": self.player,
            "person_name": self._person_name(),
            "season": season,
            "seasons": self._season_pills(season),
            "team_id": rows[0].team_id if rows else None,
            "team_url": (team_dashboard_url(rows[0].team, season.pk) if rows else ""),
            "is_user_or_staff": self.user_permission.is_user_or_staff(),
            "appearance_count": len(appearances),
            "recorded_count": recorded,
            "missing_count": len(appearances) - recorded,
            "league_groups": self._group_by_league(appearances),
            "league_counters": [
                {"league": league_by_id[league_id], "count": count}
                for league_id, count in sorted(
                    league_counter.items(),
                    key=lambda item: league_by_id[item[0]].name,
                )
            ],
            "summary": summary,
            "summary_lines": per_game_lines(summary),
            "quality_notes": self._quality_notes(attribution, games),
        }

    def _without_hidden_drafts(self, participations):
        """The participations whose gameday the reader may see.

        A draft gameday is not public, and its games answer 404 to anyone else.
        Only a page that has a draft pays for the visibility rule.
        """
        drafts = {
            participation.gameday_id
            for participation in participations
            if participation.gameday.status == Gameday.STATUS_DRAFT
        }
        if not drafts:
            return participations
        hidden = drafts - set(
            hide_drafts(Gameday.objects.filter(pk__in=drafts), self.actor).values_list(
                "pk", flat=True
            )
        )
        return [
            participation
            for participation in participations
            if participation.gameday_id not in hidden
        ]

    def _season_pills(self, season):
        """The seasons to offer, always including the one being shown."""
        seasons = self.seasons()
        if season is not None and all(pill.pk != season.pk for pill in seasons):
            seasons = sorted(
                [*seasons, season], key=lambda pill: pill.slug, reverse=True
            )
        return seasons

    def _games(self, gamedays, teams):
        if not gamedays or not teams:
            return []
        return list(
            Gameinfo.objects.filter(
                gameday_id__in=gamedays, gameresult__team_id__in=teams
            )
            .distinct()
            .select_related("gameday", "gameday__league")
            .prefetch_related(
                Prefetch(
                    "gameresult_set",
                    queryset=Gameresult.objects.select_related("team__club"),
                )
            )
            .order_by("gameday__date", "scheduled", "pk")
        )

    def _appearances(self, pairs, gamedays, teams, games):
        games_by_pair = defaultdict(list)
        for game in games:
            for result in game.gameresult_set.all():
                if (game.gameday_id, result.team_id) in pairs:
                    games_by_pair[(game.gameday_id, result.team_id)].append(game)
        appearances = []
        for pair in sorted(pairs, key=lambda item: (gamedays[item[0]].date, item)):
            gameday, team = gamedays[pair[0]], teams[pair[1]]
            pair_games = games_by_pair.get(pair, [])
            if not pair_games:
                appearances.append(Appearance(gameday=gameday, team=team))
            for game in pair_games:
                appearances.append(self._appearance(game, gameday, team))
        return appearances

    def _appearance(self, game, gameday, team):
        results = list(game.gameresult_set.all())
        mine = next((result for result in results if result.team_id == team.pk), None)
        other = next(
            (
                result
                for result in results
                if result.team_id is not None and result.team_id != team.pk
            ),
            None,
        )
        own = _score(mine)
        against = mine.pa if mine is not None and mine.pa is not None else _score(other)
        return Appearance(
            gameday=gameday,
            team=team,
            game=game,
            opponent=other.team if other is not None else None,
            is_home=bool(mine is not None and mine.isHome),
            own_points=own,
            opponent_points=against,
            outcome=_outcome(own, against),
        )

    def _attribute(self, games, appearances):
        game_ids = [game.pk for game in games]
        if not game_ids:
            return attribute_player(self.player.pk, [], {}, {}, {})
        log_rows = list(
            TeamLog.objects.filter(gameinfo_id__in=game_ids)
            .exclude(isDeleted=True)
            .values(
                "id",
                "gameinfo_id",
                "gameinfo__gameday_id",
                "team_id",
                "player",
                "event",
                "value",
                "sequence",
            )
        )
        events = list(
            GameEvent.objects.filter(
                team_log_id__in=[row["id"] for row in log_rows]
            ).values("team_log_id", "team_log__gameinfo_id", "payload", "source")
        )
        payloads = {
            event["team_log_id"]: event["payload"] or {}
            for event in events
            if event["source"] == "v2"
        }
        v2_per_game = Counter(
            event["team_log__gameinfo_id"]
            for event in events
            if event["source"] == "v2"
        )
        event_per_game = Counter(event["team_log__gameinfo_id"] for event in events)
        rows_per_game = Counter(row["gameinfo_id"] for row in log_rows)
        # Only a row a scorecard v2 event wrote is attributable: a legacy row
        # (or one from before the event store) carries no structured payload
        # and its jersey meaning is not the v2 one.
        log_rows = [row for row in log_rows if row["id"] in payloads]
        snapshot = {}
        gameday_ids = {game.gameday_id for game in games}
        for snapshot_row in PlayerlistGameday.objects.filter(
            gameday_id__in=gameday_ids
        ).values(
            "gameday_id",
            "playerlist__team_id",
            "gameday_jersey",
            "playerlist__player_id",
        ):
            key = (
                snapshot_row["gameday_id"],
                snapshot_row["playerlist__team_id"],
                snapshot_row["gameday_jersey"],
            )
            snapshot.setdefault(key, set()).add(snapshot_row["playerlist__player_id"])
        game_teams = {
            game.pk: tuple(
                result.team_id
                for result in game.gameresult_set.all()
                if result.team_id is not None
            )
            for game in games
        }
        attribution = attribute_player(
            self.player.pk, log_rows, payloads, snapshot, game_teams
        )
        for appearance in appearances:
            if appearance.game is None:
                continue
            appearance.stats = attribution.per_game.get(
                appearance.game.pk, PlayerStats()
            )
            if v2_per_game.get(appearance.game.pk):
                appearance.status = RECORDED
            elif event_per_game.get(appearance.game.pk) or rows_per_game.get(
                appearance.game.pk
            ):
                appearance.status = LEGACY
            else:
                appearance.status = NO_EVENTS
        return attribution

    def _quality_notes(self, attribution, games):
        gameday_names = {game.gameday_id: game.gameday.name for game in games}
        team_names = {}
        for game in games:
            for result in game.gameresult_set.all():
                if result.team_id is not None:
                    team_names[result.team_id] = result.team.description
        return [
            {
                "gameday": gameday_names.get(note.gameday_id, f"#{note.gameday_id}"),
                "team": team_names.get(note.team_id, f"#{note.team_id}"),
                "jersey": note.jersey,
                "count": note.count,
            }
            for note in attribution.ambiguous
        ]

    def _person_name(self):
        """The heading's fallback name, obfuscated like the serialized header."""
        person = self.player.person
        if self.user_permission.is_user_or_staff():
            return {"first_name": person.first_name, "last_name": person.last_name}
        return {
            "first_name": Obfuscator.obfuscate(person.first_name),
            "last_name": Obfuscator.obfuscate(person.last_name),
        }

    def _header(self, rows, participations):
        row = self._header_row(rows)
        if row is None:
            return None
        leagues = {}
        for participation in participations:
            league = participation.gameday.league
            leagues[league.pk] = league.name
        counter = Counter(
            participation.gameday.league_id for participation in participations
        )
        row_dict = {
            "id": row.pk,
            "player_id": self.player.pk,
            "jersey_number": row.jersey_number,
            "gameday_jersey": None,
            "player__person__first_name": row.player.person.first_name,
            "player__person__last_name": row.player.person.last_name,
            "player__pass_number": row.player.pass_number,
            "player__foreigner_marker": row.player.foreigner_marker,
            "player__has_youth_pass": row.player.has_youth_pass,
            "player__person__sex": row.player.person.sex,
            "player__person__year_of_birth": row.player.person.year_of_birth,
            "is_selected": False,
            "joined_on": row.joined_on,
            "left_on": row.left_on,
            "left_reason": row.left_reason,
            "sideline_role": row.sideline_role_id,
            "sideline_role__name": (
                row.sideline_role.name if row.sideline_role_id else ""
            ),
        }
        for league_id in leagues:
            row_dict[str(league_id)] = counter[league_id]
        header = RosterRowSerializer(
            instance=[row_dict],
            is_staff=self.user_permission.is_user_or_staff(),
            context={
                "all_leagues": [
                    {"gamedays__league": pk, "gamedays__league__name": name}
                    for pk, name in sorted(leagues.items())
                ]
            },
            many=True,
        ).data[0]
        header["team_id"] = row.team_id
        header["team_name"] = row.team.description
        return header

    def _header_row(self, rows):
        candidates = rows or self.rows
        if not candidates:
            return None
        active = [row for row in candidates if row.left_on is None]
        return max(active or candidates, key=lambda row: (row.joined_on, row.pk))

    @staticmethod
    def _group_by_league(appearances):
        groups = []
        by_league = {}
        for appearance in appearances:
            league = appearance.league
            if league.pk not in by_league:
                by_league[league.pk] = {"league": league, "appearances": []}
                groups.append(by_league[league.pk])
            by_league[league.pk]["appearances"].append(appearance)
        return groups
