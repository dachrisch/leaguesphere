"""On-the-fly Wechselsperren (§60a) and the ban query (plan Phase 4).

Three pieces:

- :class:`TransferClassifier` decides whether a move is a *transfer* at all
  (§59): same Verein and an upward move allowed by an ``EligibilityRule`` is
  no transfer, everything else (other club, downward, same league) is.
- :class:`TransferBanService` quotes the ban for one transfer: the receiving
  team's next N Spieltage after the transfer's ``created_at`` (§62 reference
  date), where N comes from the league config, floored for adult males and
  shortened for youth. Nothing is stored: a schedule change moves the end.
- :class:`BanQuery` answers "who of these players is banned on this date".
  The ``PlayerBan`` row is a link (created at completion) that carries a staff
  override and the lift; its effective end is derived here.

The club group and the eligibility direction are passcheck's data and are read
through ``core.roster_port`` -- roster never imports its sibling.

Every quote for a batch of transfers is computed from one preloaded context
(one query per lookup, not per transfer), so a page's query count stays flat.
"""

from dataclasses import dataclass
from datetime import date

from django.db.models import Min, Q
from django.utils import timezone
from django.utils.translation import gettext

from core import roster_port
from gamedays.models import Gameday, Person, SeasonLeagueTeam
from league_table.models import LeagueSeasonConfig
from roster.models import PlayerBan, Playerlist, PlayerlistGameday, PlayerlistTransfer

RULE_REFERENCE = "§60a"
YOUTH_AGE = 19


@dataclass
class BanQuote:
    """What §60a says about one transfer, right now.

    ``ban_end`` is the N-th receiving Spieltag (``None`` = open end: not
    scheduled yet), ``first_eligible_gameday`` the one after it.
    """

    is_transfer: bool
    ban_gamedays: int
    ban_end: date | None
    first_eligible_gameday: date | None
    rule_reference: str
    reason: str
    overridden: bool


@dataclass
class BanInfo:
    """One active ban of one player, as the roster and the port show it."""

    pk: int
    player_id: int
    rule: str
    reason: str
    end: date | None
    first_eligible_gameday: date | None
    overridden: bool
    ban_type: str = "transfer"

    @property
    def message(self) -> str:
        if self.end is None:
            return gettext("Gesperrt ({rule}), Ende offen.").format(
                rule=self.rule or gettext("Sperre")
            )
        if self.first_eligible_gameday is None:
            return gettext("Gesperrt bis {end} ({rule}).").format(
                end=_format(self.end), rule=self.rule or gettext("Sperre")
            )
        return gettext(
            "Gesperrt bis {end} ({rule}). Erster spielberechtigter Spieltag: {first}."
        ).format(
            end=_format(self.end),
            rule=self.rule or gettext("Sperre"),
            first=_format(self.first_eligible_gameday),
        )


def _format(day: date) -> str:
    return day.strftime("%d.%m.%Y")


def _reference(transfer: PlayerlistTransfer) -> date:
    """§62: the reference date is the transfer's ``created_at``."""
    return timezone.localdate(transfer.created_at)


def _season_of(transfer: PlayerlistTransfer):
    return transfer.season_id or transfer.current_team.season_id


def _current_leagues(team_ids) -> dict[int, set[int]]:
    """Each team's leagues in its newest season (D32), one query."""
    rows = SeasonLeagueTeam.objects.filter(teams__id__in=team_ids).values_list(
        "teams__id", "season__slug", "league_id"
    )
    newest: dict[int, str] = {}
    leagues: dict[int, set[int]] = {}
    for team_id, slug, league_id in rows:
        if team_id not in newest or slug > newest[team_id]:
            newest[team_id] = slug
            leagues[team_id] = {league_id}
        elif slug == newest[team_id]:
            leagues[team_id].add(league_id)
    return leagues


def _load_home_clubs(player_ids):
    """Active non-SG roster entries per player: home club candidates.

    A player's home club is the club of their current (not left) non-SG
    roster entry; an SG roster row itself has no club and never counts.
    Rows arrive oldest first, so a same-season/recent entry wins below.
    """
    rows = (
        Playerlist.objects.filter(
            player_id__in=player_ids,
            team__is_sg=False,
            team__club_id__isnull=False,
            left_on__isnull=True,
        )
        .order_by("joined_on", "pk")
        .values_list("player_id", "team__club_id", "season_id")
    )
    clubs = {}
    for player_id, club_id, season_id in rows:
        clubs.setdefault(player_id, []).append((season_id, club_id))
    return clubs


class TransferClassifier:
    """§59: is this move a transfer (and thus subject to §60a)?"""

    @staticmethod
    def classify(playerlist: Playerlist, new_team) -> tuple[bool, str]:
        context = _QuoteContext(
            team_ids={playerlist.team_id, new_team.pk},
            seasons={playerlist.season_id},
        )
        return context.classify(
            playerlist.team_id,
            new_team.pk,
            playerlist.season_id,
            player_id=playerlist.player_id,
        )


class _QuoteContext:
    """One preloaded pass over every lookup a batch of quotes needs."""

    def __init__(self, transfers=(), team_ids=(), seasons=()):
        transfers = list(transfers)
        self.transfers = {transfer.pk: transfer for transfer in transfers}
        # One batch load instead of three lazy queries per transfer: the
        # playerlist row, its player and the person carry team, season and age.
        pending = [
            transfer
            for transfer in transfers
            if "current_team" not in transfer._state.fields_cache
        ]
        if pending:
            rows = {
                row.pk: row
                for row in Playerlist.objects.select_related("player__person").filter(
                    pk__in={transfer.current_team_id for transfer in pending}
                )
            }
            for transfer in pending:
                transfer.current_team = rows[transfer.current_team_id]
        self.seasons = {season for season in seasons if season}
        self.seasons |= {season for season in map(_season_of, transfers) if season}
        team_ids = set(team_ids)
        pairs = set()
        for transfer in transfers:
            team_ids.update((transfer.current_team.team_id, transfer.new_team_id))
            season = _season_of(transfer)
            if season:
                pairs.update(
                    (
                        (transfer.current_team.team_id, season),
                        (transfer.new_team_id, season),
                    )
                )
        self.season_teams: dict[tuple[int, int], set[int]] = {}
        if pairs:
            rows = SeasonLeagueTeam.objects.filter(
                season_id__in={season for _, season in pairs},
                teams__id__in={team for team, _ in pairs},
            ).values_list("teams__id", "season_id", "league_id")
            for team_id, season_id, league_id in rows:
                if (team_id, season_id) in pairs:
                    self.season_teams.setdefault((team_id, season_id), set()).add(
                        league_id
                    )
        self.current_leagues = _current_leagues(team_ids)
        all_league_ids = (
            set().union(*self.season_teams.values()) if self.season_teams else set()
        )
        all_league_ids |= (
            set().union(*self.current_leagues.values())
            if self.current_leagues
            else set()
        )
        self.configs = {
            (config.season_id, config.league_id): config
            for config in LeagueSeasonConfig.objects.filter(
                season_id__in=self.seasons, league_id__in=all_league_ids
            )
        }
        self.season_start = {
            row["season_id"]: row["first"]
            for row in Gameday.objects.filter(season_id__in=self.seasons)
            .values("season_id")
            .annotate(first=Min("date"))
        }
        self.receiving: dict[int, list[date]] = {}
        for team_id, day in (
            Gameday.objects.filter(gameinfo__gameresult__team_id__in=team_ids)
            .values_list("gameinfo__gameresult__team_id", "date")
            .distinct()
            .order_by("date")
        ):
            self.receiving.setdefault(team_id, []).append(day)
        player_ids = {transfer.current_team.player_id for transfer in transfers}
        max_reference = max((_reference(t) for t in transfers), default=date.today())
        self.participations = set(
            PlayerlistGameday.objects.filter(
                playerlist__player_id__in=player_ids,
                gameday__season_id__in=self.seasons,
                gameday__date__lte=max_reference,
            ).values_list(
                "playerlist__player_id", "gameday__season_id", "gameday__date"
            )
        )
        self.other_rows = set(
            Playerlist.objects.filter(
                player_id__in=player_ids,
                season_id__in=self.seasons,
                joined_on__lte=max_reference,
            ).values_list("player_id", "season_id", "pk", "joined_on")
        )
        self.bans = {}
        for ban in PlayerBan.objects.filter(transfer_id__in=self.transfers).order_by(
            "pk"
        ):
            self.bans[ban.transfer_id] = ban
        if team_ids:
            groups = roster_port.club_groups(team_ids)
            self.club_groups = groups
            self.club_by_team = getattr(groups, "club_by_team", {})
            self.sg_clubs = getattr(groups, "sg_clubs", {})
            self.home_clubs, self.home_loaded = self._needed_home_state(transfers)
            self.upward = roster_port.upward_pairs(all_league_ids, all_league_ids)
        else:
            self.club_groups = {}
            self.club_by_team = {}
            self.sg_clubs = {}
            self.home_clubs = {}
            self.home_loaded = set()
            self.upward = set()

    # -- pieces ------------------------------------------------------------

    def _needed_home_state(self, transfers):
        needed = {
            transfer.current_team.player_id
            for transfer in transfers
            if transfer.current_team.team_id in self.sg_clubs
            and self.club_by_team.get(transfer.new_team_id)
            in self.sg_clubs[transfer.current_team.team_id]
        }
        home_clubs = _load_home_clubs(needed) if needed else {}
        return home_clubs, needed

    def is_sg_loan(self, source_team_id, target_team_id, player_id, season) -> bool:
        """Is the move a loan into the SG or back to the player's home club?"""
        target_clubs = self.sg_clubs.get(target_team_id)
        if target_clubs is not None:
            return self.club_by_team.get(source_team_id) in target_clubs
        source_clubs = self.sg_clubs.get(source_team_id)
        if source_clubs is None:
            return False
        target_club = self.club_by_team.get(target_team_id)
        if target_club is None or target_club not in source_clubs:
            return False
        self._ensure_home_club(player_id)
        return self._home_club(player_id, season) == target_club

    def _ensure_home_club(self, player_id) -> None:
        if player_id in self.home_loaded:
            return
        self.home_loaded.add(player_id)
        self.home_clubs.update(_load_home_clubs({player_id}))

    def _home_club(self, player_id, season):
        rows = self.home_clubs.get(player_id) or ()
        if not rows:
            return None
        if season:
            same_season = [
                club_id for row_season, club_id in rows if row_season == season
            ]
            if same_season:
                return same_season[-1]
        return rows[-1][1]

    def _leagues(self, team_id, season):
        if season:
            found = self.season_teams.get((team_id, season))
            if found:
                return found
        return self.current_leagues.get(team_id, set())

    def classify(self, source_team_id, target_team_id, season, player_id=None):
        if self.is_sg_loan(source_team_id, target_team_id, player_id, season):
            return False, gettext("SG-Leihe: kein Transfer (§59).")
        source = self._leagues(source_team_id, season)
        target = self._leagues(target_team_id, season)
        same_club = self.club_groups.get(source_team_id) == self.club_groups.get(
            target_team_id
        )
        upward = any(
            (lower, higher) in self.upward
            for lower in source
            for higher in target
            if lower != higher
        )
        if same_club and upward:
            return False, gettext("Vereinsinterner Aufstieg: kein Transfer (§59).")
        if same_club:
            return True, gettext(
                "Gleicher Verein, aber abwärts oder gleiche Liga: Transfer (§59)."
            )
        return True, gettext("Anderer Verein: Transfer (§59).")

    def _config(self, transfer):
        season = _season_of(transfer)
        leagues = self.current_leagues.get(
            transfer.new_team_id, set()
        ) & self.season_teams.get((transfer.new_team_id, season), set())
        for league_id in sorted(leagues):
            config = self.configs.get((season, league_id))
            if config is not None:
                return config
        return None

    def ban_gamedays(self, transfer, reference) -> int:
        person = transfer.current_team.player.person
        config = self._config(transfer)
        count = 1
        if config is not None and config.transfer_ban_gamedays is not None:
            count = config.transfer_ban_gamedays
        age = reference.year - person.year_of_birth
        # RC-9(a), owner decision 2026-12-16: youth is <= 19 inclusive.
        youth = age <= YOUTH_AGE
        if (
            youth
            and config is not None
            and config.transfer_ban_gamedays_youth is not None
        ):
            count = config.transfer_ban_gamedays_youth
        if person.sex == Person.MALE and not youth:
            count = max(count, 3)
        return max(count, 1)

    def prior_eligible(self, transfer, season, reference) -> bool:
        player_id = transfer.current_team.player_id
        if any(
            player == player_id and row_season == season and day <= reference
            for player, row_season, day in self.participations
        ):
            return True
        return any(
            player == player_id
            and row_season == season
            and joined <= reference
            and pk != transfer.current_team_id
            for player, row_season, pk, joined in self.other_rows
        )

    # -- the quote ---------------------------------------------------------

    def quote(self, transfer: PlayerlistTransfer) -> BanQuote:
        reference = _reference(transfer)
        season = _season_of(transfer)
        is_transfer, reason = self.classify(
            transfer.current_team.team_id,
            transfer.new_team_id,
            season,
            player_id=transfer.current_team.player_id,
        )
        if not is_transfer:
            return BanQuote(False, 0, None, None, "", reason, False)
        if not season:
            return BanQuote(
                True,
                0,
                None,
                None,
                RULE_REFERENCE,
                gettext("Keine Saison: keine Sperre."),
                False,
            )
        season_start = self.season_start.get(season)
        if season_start is None or season_start > reference:
            return BanQuote(
                True,
                0,
                None,
                None,
                RULE_REFERENCE,
                gettext("Saison noch nicht gestartet."),
                False,
            )
        if not self.prior_eligible(transfer, season, reference):
            return BanQuote(
                True,
                0,
                None,
                None,
                RULE_REFERENCE,
                gettext("Keine frühere Spielberechtigung in dieser Saison."),
                False,
            )
        count = self.ban_gamedays(transfer, reference)
        receiving = [
            day
            for day in self.receiving.get(transfer.new_team_id, [])
            if day >= reference
        ]
        ban_end = receiving[count - 1] if len(receiving) >= count else None
        first_eligible = receiving[count] if len(receiving) > count else None
        overridden = False
        ban = self.bans.get(transfer.pk)
        if ban is not None:
            if ban.lifted_at is not None:
                return BanQuote(
                    True,
                    0,
                    None,
                    None,
                    ban.rule_reference or RULE_REFERENCE,
                    gettext("Sperre aufgehoben."),
                    True,
                )
            if ban.end_date is not None:
                overridden = True
                ban_end = ban.end_date
                first_eligible = next((day for day in receiving if day > ban_end), None)
        return BanQuote(
            True, count, ban_end, first_eligible, RULE_REFERENCE, reason, overridden
        )


class TransferBanService:
    def __init__(self, transfer: PlayerlistTransfer):
        self.transfer = transfer

    def quote(self) -> BanQuote:
        return _QuoteContext([self.transfer]).quote(self.transfer)

    @classmethod
    def quotes(cls, transfers) -> dict[int, BanQuote]:
        transfers = list(transfers)
        context = _QuoteContext(transfers)
        return {transfer.pk: context.quote(transfer) for transfer in transfers}

    def create_ban(self, actor=None, playerlist=None):
        """The ``PlayerBan`` link row for a completed transfer, if §60a bans it.

        Called inside the completion transaction (Liga approval).
        The end stays derived (``end_date`` empty) so a schedule change still
        moves it; the row exists to carry the override and the lift.
        """
        if _season_of(self.transfer) is None:
            return None
        quote = self.quote()
        if not quote.is_transfer or quote.ban_gamedays <= 0:
            return None
        row = playerlist or self.transfer.current_team
        ban = PlayerBan.objects.create(
            player=self.transfer.current_team.player,
            ban_type="transfer",
            transfer=self.transfer,
            start_date=_reference(self.transfer),
            rule_reference=quote.rule_reference or RULE_REFERENCE,
            created_by=actor,
        )
        from roster.service.history_service import RosterHistoryService

        RosterHistoryService.record(
            actor=actor,
            action="ban_set",
            player=ban.player,
            playerlist=row,
            changes={
                "ban_type": "transfer",
                "rule": ban.rule_reference,
                "end": quote.ban_end.isoformat() if quote.ban_end else "",
            },
            note=quote.reason,
        )
        return ban


class BanQuery:
    """Active bans, per player, on one date."""

    @staticmethod
    def bans_for_players(player_ids, on_date) -> dict[int, BanInfo]:
        ids = list(player_ids)
        if not ids:
            return {}
        bans = list(
            PlayerBan.objects.filter(
                player_id__in=ids,
                start_date__lte=on_date,
                lifted_at__isnull=True,
            )
            .select_related(
                "transfer__current_team__player__person",
                "transfer__current_team__team",
                "transfer__new_team",
            )
            .order_by("pk")
        )
        transfer_bans = [
            ban for ban in bans if ban.ban_type == "transfer" and ban.transfer_id
        ]
        quotes = TransferBanService.quotes([ban.transfer for ban in transfer_bans])
        found: dict[int, BanInfo] = {}
        for ban in bans:
            if ban.ban_type == "transfer":
                if not ban.transfer_id:
                    # the transfer was deleted: no quote to derive an end from
                    continue
                quote = quotes[ban.transfer_id]
                end = ban.end_date or quote.ban_end
                if end is not None and end < on_date:
                    continue
                info = BanInfo(
                    pk=ban.pk,
                    player_id=ban.player_id,
                    rule=quote.rule_reference or ban.rule_reference,
                    reason=quote.reason,
                    end=end,
                    first_eligible_gameday=quote.first_eligible_gameday,
                    overridden=ban.end_date is not None or quote.overridden,
                )
            else:
                if ban.end_date is not None and ban.end_date < on_date:
                    continue
                info = BanInfo(
                    pk=ban.pk,
                    player_id=ban.player_id,
                    rule=ban.rule_reference,
                    reason=ban.note,
                    end=ban.end_date,
                    first_eligible_gameday=None,
                    overridden=bool(ban.note),
                    ban_type=ban.ban_type,
                )
            found[ban.player_id] = info
        return found

    @staticmethod
    def active_ban_infos(team, on_date, player_ids=None) -> dict[int, BanInfo]:
        """Like :meth:`active_bans`, with the structured info per player."""
        team_id = getattr(team, "pk", team)
        rows = Playerlist.objects.filter(
            team_id=team_id, joined_on__lte=on_date
        ).filter(Q(left_on__isnull=True) | Q(left_on__gt=on_date))
        if player_ids is not None:
            rows = rows.filter(player_id__in=player_ids)
        return BanQuery.bans_for_players(
            rows.values_list("player_id", flat=True), on_date
        )

    @staticmethod
    def active_bans(team, on_date, player_ids=None) -> dict[int, str]:
        """player id -> message.

        With ``player_ids`` the caller already read the team's roster rows on
        ``on_date`` (passcheck does, through the port), so only the bans are
        looked up: one query instead of the roster filter plus the bans.
        """
        if player_ids is not None:
            infos = BanQuery.bans_for_players(player_ids, on_date)
        else:
            infos = BanQuery.active_ban_infos(team, on_date)
        return {player_id: info.message for player_id, info in infos.items()}
