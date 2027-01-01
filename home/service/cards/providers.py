"""Role providers for the personal home page.

One provider per role, in the historical precedence order:

    team -> club -> official (Moodle session) -> staff -> guest

``resolve_provider`` returns the first provider whose ``matches`` is true (the
guest provider matches everyone, so it is the fallback). ``home_service`` keeps
the presentation shell (greeting, name, avatar, sections) around the provider's
context.

The model/query code moved here verbatim from ``home_service.py``: the provider
is the only layer that queries, and the builders in ``builders`` stay pure.
"""

from datetime import timedelta
from urllib.parse import urlencode

from django.db.models import Count, Max, Q
from django.urls import reverse
from django.utils.translation import gettext as _

from core.authz import OFF, ON, mode_for, scopes_for, shadow_compare
from core.years import parse_year
from gamedays.constants import LEAGUE_GAMEDAY_CREATE
from gamedays.permissions import user_actor
from gamedays.models import (
    Club,
    Gameday,
    Gameresult,
    Gameinfo,
    GameOfficial,
    League,
    Season,
    SeasonLeagueTeam,
    TeamLog,
)
from gamedays.service import liveticker_hooks
from gamedays.service.gamelog import SCORING_EVENTS
from gameday_designer.models import ScheduleTemplate
from league_table.models import LeagueSeasonConfig
from league_table.service.league_table_service import LeagueTableService
from officials.models import Official, OfficialGamedaySignup
from officials.service.official_service import (
    LICENSE_LEVELS,
    bulk_history_by_official,
)
from officials.service.officials_compliance_service import (
    best_valid_rank,
    compute_gameday_officials_compliance,
)
from passcheck.models import EligibilityRule
from roster.models import Playerlist, PlayerlistTransfer

from .builders import (
    info_card,
    last_gameday_summary_card,
    next_gameday_card,
    officials_ready_card,
    official_licence_card,
    official_next_signup_card,
    official_open_results_card,
    pending_transfers_card,
    roster_checks_card,
    staff_gameday_nudge_card,
    staff_readiness_card,
    staff_review_card,
    table_delta_card,
)

DESIGNER_URL_NAME = "gameday_designer_app:index"
ROSTER_URL_NAME = "roster-list"


def designer_url(*, season_id=None, league_id=None) -> str:
    """Designer URL carrying the season/league the gameday is meant for.

    The designer honours ``?season=<id>&league=<id>`` when creating a gameday;
    without them it falls back to the first entry of its own lists.
    """
    base = reverse(DESIGNER_URL_NAME)
    params = {}
    if season_id is not None:
        params["season"] = season_id
    if league_id is not None:
        params["league"] = league_id
    return f"{base}?{urlencode(params)}" if params else base


class CardProvider:
    """One role's context builder; the first matching provider wins."""

    role = ""

    def matches(
        self, *, user, team, official_id
    ) -> bool:  # pragma: no cover -- abstract
        raise NotImplementedError

    def build(
        self, *, user, team, official_id, today
    ) -> dict:  # pragma: no cover -- abstract
        raise NotImplementedError


# --------------------------------------------------------------------------- #
# team
# --------------------------------------------------------------------------- #
def _memberships(team):
    return list(
        SeasonLeagueTeam.objects.filter(teams=team)
        .select_related("league", "season")
        .order_by("season__name", "league__name")
        .values(
            "league_id",
            "season_id",
            "league__name",
            "league__slug",
            "season__name",
            "season__slug",
        )
    )


def _team_context(team, today) -> dict:
    memberships = _memberships(team)
    league_ids = {membership["league_id"] for membership in memberships}
    season_ids = {membership["season_id"] for membership in memberships}

    upcoming = None
    if league_ids:
        upcoming = (
            Gameday.objects.filter(
                date__gte=today,
                league_id__in=league_ids,
                season_id__in=season_ids,
            )
            .select_related("league", "season")
            .order_by("date", "start")
            .first()
        )

    calendar_link = {
        "label": _("home.cards.next_gameday.calendar_link"),
        "url": liveticker_hooks.team_calendar_url(team.pk),
        "primary": False,
    }
    cards = []
    if upcoming is not None:
        games = _games_for_team(upcoming, team)
        next_card = next_gameday_card(upcoming, games=games, today=today)
        next_card["links"].append(calendar_link)
        cards.append(next_card)
        cards.append(_roster_card(team, memberships))
        transfer_card = _pending_transfers_card(team)
        if transfer_card is not None:
            cards.append(transfer_card)
        cards.append(
            officials_ready_card(
                GameOfficial.objects.filter(gameinfo__gameday=upcoming).count()
            )
        )
    else:
        season_break = _season_break_card(team, memberships, today)
        season_break["links"].append(calendar_link)
        cards.append(season_break)

    last_result = (
        Gameresult.objects.filter(team=team, gameinfo__gameday__date__lt=today)
        .select_related("gameinfo", "gameinfo__gameday")
        .order_by("-gameinfo__gameday__date", "-pk")
        .first()
    )
    if last_result is not None:
        opponent = _opponent_for(last_result, team)
        cards.append(
            last_gameday_summary_card(
                gameday=last_result.gameinfo.gameday,
                own_score=_score_of(last_result),
                opponent_score=last_result.pa,
                opponent=opponent.description if opponent is not None else None,
                moments=_scoring_moments(last_result.gameinfo_id, team),
            )
        )
        delta = _table_delta(team, memberships, last_result.gameinfo.gameday.date)
        if delta is not None:
            cards.append(delta)

    league_name = memberships[0]["league__name"] if memberships else None
    season_name = memberships[0]["season__name"] if memberships else None
    context_parts = [part for part in (league_name, _season_text(season_name)) if part]

    return {
        "team": team,
        "role_text": _("home.providers.team_role") % {"team": team.description},
        "context_text": " · ".join(context_parts) or None,
        "cards": [card for card in cards if card is not None],
    }


def _season_text(season_name):
    return (
        _("home.providers.season_context") % {"season": season_name}
        if season_name
        else None
    )


def _games_for_team(gameday, team) -> list:
    games = list(
        Gameinfo.objects.filter(gameday=gameday, gameresult__team=team)
        .distinct()
        .order_by("scheduled", "field")
    )
    previous_scores = _previous_scores(team, gameday.date)

    rows = []
    for game in games:
        opponent = _opponent_for(game, team)
        rows.append(
            {
                "scheduled": game.scheduled,
                "field": game.field,
                "opponent": opponent.description if opponent is not None else "?",
                "previous_score": (
                    previous_scores.get(opponent.pk) if opponent else None
                ),
            }
        )
    return rows


def _opponent_for(result_or_game, team):
    if isinstance(result_or_game, Gameresult):
        gameinfo_id = result_or_game.gameinfo_id
    else:
        gameinfo_id = result_or_game.pk
    row = (
        Gameresult.objects.filter(gameinfo_id=gameinfo_id, team__isnull=False)
        .exclude(team=team)
        .select_related("team")
        .first()
    )
    return row.team if row is not None else None


def _score_of(result):
    if result.fh is None and result.sh is None:
        return None
    return (result.fh or 0) + (result.sh or 0)


def _previous_scores(team, before) -> dict:
    """Most recent result per opponent before ``before`` (two queries)."""
    rows = list(
        Gameresult.objects.filter(team=team, gameinfo__gameday__date__lt=before)
        .select_related("gameinfo")
        .order_by("-gameinfo__gameday__date", "-pk")
    )
    if not rows:
        return {}

    opponents = {
        row.gameinfo_id: row.team
        for row in Gameresult.objects.filter(
            gameinfo_id__in=[row.gameinfo_id for row in rows], team__isnull=False
        )
        .exclude(team=team)
        .select_related("team")
    }

    scores = {}
    for row in rows:
        opponent = opponents.get(row.gameinfo_id)
        if opponent is None or opponent.pk in scores:
            continue
        own = _score_of(row)
        if own is None or row.pa is None:
            continue
        scores[opponent.pk] = _("home.providers.previous_score") % {
            "own": own,
            "against": row.pa,
        }
    return scores


def _roster_url(team) -> str:
    from gamedays.service.team_urls import team_dashboard_url

    return team_dashboard_url(team)


def _roster_card(team, memberships):
    active = Playerlist.objects.filter(team=team, left_on__isnull=True)
    minimum = None
    if memberships:
        minimum = EligibilityRule.objects.filter(
            eligible_in__id__in=[membership["league_id"] for membership in memberships]
        ).aggregate(strictest=Max("minimum_player_strength"))["strictest"]

    return roster_checks_card(
        active_players=active.count(),
        players_without_jersey=active.filter(jersey_number__isnull=True).count(),
        minimum_player_strength=minimum,
        roster_url=_roster_url(team),
    )


def _pending_transfers_card(team):
    transfers = list(
        PlayerlistTransfer.objects.filter(new_team=team, status="pending")
        .select_related("current_team__player__person")
        .order_by("created_at")
    )
    rows = []
    for transfer in transfers:
        person = transfer.current_team.player.person
        rows.append(
            {
                "player_name": f"{person.first_name[0]}. {person.last_name}".strip(),
                "since": transfer.created_at.date(),
            }
        )
    return pending_transfers_card(rows)


def _scoring_moments(gameinfo_id, team) -> list:
    return list(
        TeamLog.objects.filter(
            gameinfo_id=gameinfo_id,
            team=team,
            isDeleted=False,
            event__in=SCORING_EVENTS,
        )
        .values("event", "player")
        .annotate(count=Count("pk"))
        .order_by("-count", "event", "player")
    )


def _table_delta(team, memberships, last_gameday_date):
    if not memberships:
        return None

    membership = memberships[0]
    config = LeagueSeasonConfig.objects.filter(
        league_id=membership["league_id"], season_id=membership["season_id"]
    ).first()
    if config is None:
        return None

    service = LeagueTableService(config)
    current = _rank_of(service.get_standing(), team.pk)
    previous = _rank_of(
        service.get_standing(until_date=last_gameday_date - timedelta(days=1)),
        team.pk,
    )
    return table_delta_card(previous_rank=previous, current_rank=current)


def _rank_of(table, team_pk):
    if table is None or getattr(table, "empty", True):
        return None
    rows = table[table["team_id"] == team_pk]
    if rows.empty:
        return None
    try:
        return int(rows.iloc[0]["rank"])
    except (TypeError, ValueError):
        return None


def _season_break_card(team, memberships, today):
    season_name = memberships[0]["season__name"] if memberships else None
    reason = (
        _("home.providers.season_break_no_schedule") % {"season": season_name}
        if season_name
        else _("home.providers.season_break_no_league")
    )
    return info_card(
        "season_break",
        _("home.providers.season_break_title"),
        _("home.providers.season_break_summary") % {"reason": reason},
        links=[
            {
                "label": _("home.providers.roster_link"),
                "url": _roster_url(team),
                "primary": False,
            },
        ],
    )


class TeamProvider(CardProvider):
    role = "team"

    def matches(self, *, user, team, official_id) -> bool:
        return team is not None

    def build(self, *, user, team, official_id, today) -> dict:
        return _team_context(team, today)


# --------------------------------------------------------------------------- #
# club
# --------------------------------------------------------------------------- #
def _managed_club(user):
    """The club the user manages (``club.manage`` at club scope), if any.

    A club manager has no team of their own: the grant reaches its club's
    teams, but ``team_for_user`` only looks at team grants. Follows the home
    page's switch: while ``misc`` is not *on* the legacy answer has no club
    managers and no grant is read.
    """
    if not user.is_authenticated:
        return None
    actor = user_actor(user)
    if "home_club" in actor.cache:
        return actor.cache["home_club"]
    club = None
    if mode_for(actor, OVERVIEW) == ON:
        club_ids = scopes_for(actor, "club.manage").club_ids
        if club_ids:
            club = Club.objects.filter(pk=min(club_ids)).first()
    actor.cache["home_club"] = club
    return club


def _club_context(club) -> dict:
    return {
        "role_text": _("home.providers.club_role") % {"club": club.name},
        "context_text": None,
        "cards": [
            info_card(
                "club",
                _("home.providers.club_title"),
                _("home.providers.club_summary") % {"club": club.name},
                links=[
                    {
                        "label": _("home.providers.club_link"),
                        "url": reverse("club-detail", kwargs={"slug": club.slug}),
                    }
                ],
            )
        ],
    }


class ClubProvider(CardProvider):
    role = "club"

    def matches(self, *, user, team, official_id) -> bool:
        return _managed_club(user) is not None

    def build(self, *, user, team, official_id, today) -> dict:
        return _club_context(_managed_club(user))


# --------------------------------------------------------------------------- #
# official
# --------------------------------------------------------------------------- #
def _official_context(official_id, today) -> dict:
    official = Official.objects.filter(pk=official_id).first()
    if official is None:
        return _guest_context()

    signups = OfficialGamedaySignup.objects.filter(official_id=official_id)
    next_signup = (
        signups.filter(gameday__date__gte=today)
        .select_related("gameday")
        .order_by("gameday__date")
        .first()
    )

    signup_data = None
    if next_signup is not None:
        signup_data = {
            "gameday": next_signup.gameday.name,
            "date": next_signup.gameday.date,
            "games": Gameinfo.objects.filter(gameday=next_signup.gameday).count(),
        }
    signup_card = official_next_signup_card(signup_data)

    open_games = list(
        Gameinfo.objects.filter(
            gameday_id__in=signups.values("gameday_id"),
            status=Gameinfo.STATUS_COMPLETED,
            gameresult__isnull=True,
        )
        .values("gameday__name", "field")
        .annotate(count=Count("pk"))
        .order_by("gameday__name")
    )
    open_results_card = official_open_results_card(
        [
            {
                "gameday": row["gameday__name"],
                "field": row["field"],
                "count": row["count"],
            }
            for row in open_games
        ]
    )

    history = bulk_history_by_official([official_id]).get(official_id, [])
    rank = best_valid_rank(history, today)
    licence_name = LICENSE_LEVELS[rank] if rank is not None else None

    cards = [
        card
        for card in (
            signup_card,
            official_licence_card(licence_name),
            open_results_card,
        )
        if card is not None
    ]

    return {
        "official": official,
        "role_text": _("home.providers.official_role"),
        "context_text": None,
        "cards": cards,
    }


class OfficialProvider(CardProvider):
    role = "official"

    def matches(self, *, user, team, official_id) -> bool:
        return official_id is not None

    def build(self, *, user, team, official_id, today) -> dict:
        return _official_context(official_id, today)


# --------------------------------------------------------------------------- #
# staff
# --------------------------------------------------------------------------- #
# The home page's switch and the action that shows the league overview (the
# "Liga-Verwaltung" context, the "Saisons" link): a league admin's, in the
# platform `misc` area (R3-9).
OVERVIEW = "league.overview"
EVERY_LEAGUE = None


class Overview:
    """Whether the user oversees leagues, and which (``EVERY_LEAGUE`` = all).

    *Off* answers with today's rule (staff, every league, drafts included);
    *shadow* the same, compared with the grants; *on* with the leagues where
    the actor holds ``league.overview`` (a platform grant: every league), and
    the overview then skips drafts.
    """

    def __init__(self, allowed: bool, league_ids=EVERY_LEAGUE, live=False):
        self.allowed, self.league_ids, self.live = allowed, league_ids, live


def league_overview(user) -> Overview:
    """The user's ``Overview``, decided once per request (cached on the actor)."""
    if not user.is_authenticated:
        return Overview(False)  # nobody oversees anything anonymously
    actor = user_actor(user)
    overview = actor.cache.get("home_overview")
    if overview is not None:
        return overview
    legacy = bool(user.is_staff)
    mode = mode_for(actor, OVERVIEW)
    overview = Overview(legacy)
    if mode != OFF:
        scopes = scopes_for(actor, OVERVIEW)
        new = scopes.platform or bool(scopes.league_ids)
        if mode == ON:
            leagues = EVERY_LEAGUE if scopes.platform else scopes.league_ids
            overview = Overview(new, leagues, live=True)
        else:
            # one comparison per overseen league, so the comparator can name
            # the league admin's grant (an intended widening, R43)
            leagues = [None] if scopes.platform or not new else scopes.league_ids
            for league in sorted(leagues, key=lambda pk: pk or 0):
                shadow_compare(actor, OVERVIEW, None, league, legacy, new)
    actor.cache["home_overview"] = overview
    return overview


def _staff_role_text(overview) -> str:
    """The staff headline: platform-wide oversight is a system admin's.

    ``league.overview`` at platform scope covers every league (a
    SYSTEM_ADMIN's grant); a league-scoped admin is the "Liga-Verwaltung".
    While the switch is off the legacy staff answer keeps the old label.
    """
    if overview is not None and overview.live and overview.league_ids is EVERY_LEAGUE:
        return _("home.providers.staff_role_system_admin")
    return _("home.providers.staff_role")


def _league_links(overview, today) -> list:
    """Every overseen league, linked to its current-season dashboard."""
    if overview is None or not overview.live:
        return []
    if overview.league_ids is EVERY_LEAGUE:
        leagues = list(League.objects.order_by("name", "pk"))
    else:
        leagues = list(
            League.objects.filter(pk__in=overview.league_ids).order_by("name", "pk")
        )
    if not leagues:
        return []
    league_ids = [league.pk for league in leagues]
    season_slugs = {}
    for league_id, slug in SeasonLeagueTeam.objects.filter(
        league_id__in=league_ids
    ).values_list("league_id", "season__slug"):
        season_slugs[league_id] = max(season_slugs.get(league_id, ""), slug)
    for league_id, slug in LeagueSeasonConfig.objects.filter(
        current_for_league__in=league_ids
    ).values_list("current_for_league", "season__slug"):
        season_slugs[league_id] = max(season_slugs.get(league_id, ""), slug)
    links = []
    for league in leagues:
        year = parse_year(season_slugs.get(league.pk, "")) or today.year
        links.append(
            {
                "name": league.name,
                "slug": league.slug,
                "dashboard_url": reverse(
                    "league-gameday-list-and-year-and-league",
                    kwargs={"season": year, "league": league.name},
                ),
            }
        )
    return links


def _staff_context(today, overview=None) -> dict:
    league_links = _league_links(overview, today)
    gamedays = Gameday.objects.select_related("league", "season")
    if overview is not None and overview.live:
        # the actor's leagues, published gamedays only (R3-9)
        gamedays = gamedays.exclude(status=Gameday.STATUS_DRAFT)
        if overview.league_ids is not EVERY_LEAGUE:
            gamedays = gamedays.filter(league_id__in=overview.league_ids)
    latest = gamedays.order_by("-date", "-pk").first()
    if latest is None:
        return {
            "role_text": _staff_role_text(overview),
            "context_text": None,
            "league_links": league_links,
            "cards": [
                info_card(
                    "staff_empty",
                    _("home.providers.staff_empty_title"),
                    _("home.providers.staff_empty_summary"),
                    links=[
                        {
                            "label": _("home.providers.staff_empty_action"),
                            "url": reverse("league-season-create"),
                            "primary": True,
                        }
                    ],
                )
            ],
        }

    league = latest.league
    upcoming = (
        gamedays.filter(league=league, date__gte=today)
        .order_by("date", "start")
        .first()
    )

    if upcoming is not None:
        cards = [
            _readiness_card(upcoming, league, today),
            _review_card(upcoming.season, today, overview),
        ]
    else:
        # The chain's first link asks "is there a season to plan in at all?".
        # Season carries no dates, so the newest season is the target; the old
        # "newer than the last gameday's season" rule wrongly reported a missing
        # season whenever the current season was already in use.
        next_season = Season.objects.order_by("-name", "-pk").first()
        cards = [
            staff_gameday_nudge_card(
                league=league.name,
                season=next_season,
                has_template=ScheduleTemplate.objects.exists(),
                has_upcoming_gameday=False,
                season_url=reverse("league-season-create"),
                designer_url=designer_url(
                    season_id=next_season.pk if next_season else None,
                    league_id=league.pk,
                ),
                gameday_create_url=reverse(LEAGUE_GAMEDAY_CREATE),
            ),
            _review_card(latest.season, today, overview),
        ]

    return {
        "role_text": _staff_role_text(overview),
        "context_text": (
            None
            if league_links
            else _("home.providers.staff_context")
            % {"league": league.name, "season": latest.season.name}
        ),
        "league_links": league_links,
        "cards": [card for card in cards if card is not None],
    }


def _review_card(season, today, overview=None):
    """One card for the past: the season and how its last gameday went.

    With the switch on (``overview.live``) it counts the actor's leagues'
    published gamedays only, like the rest of the overview (R3-9).
    """
    gamedays, memberships_of = Gameday.objects.all(), SeasonLeagueTeam.objects.all()
    if overview is not None and overview.live:
        gamedays = gamedays.exclude(status=Gameday.STATUS_DRAFT)
        if overview.league_ids is not EVERY_LEAGUE:
            gamedays = gamedays.filter(league_id__in=overview.league_ids)
            memberships_of = memberships_of.filter(league_id__in=overview.league_ids)
    season_stats = gamedays.filter(season=season).aggregate(
        total=Count("pk"),
        upcoming=Count("pk", filter=Q(date__gte=today)),
    )
    memberships = memberships_of.filter(season=season).aggregate(
        leagues=Count("league_id", distinct=True),
        teams=Count("teams", distinct=True),
    )

    last_gameday = (
        gamedays.filter(season=season, date__lt=today).order_by("-date", "-pk").first()
    )
    games = {"total": 0, "with_results": 0}
    if last_gameday is not None:
        games = Gameinfo.objects.filter(gameday=last_gameday).aggregate(
            total=Count("pk", distinct=True),
            with_results=Count("pk", filter=Q(gameresult__isnull=False), distinct=True),
        )

    return staff_review_card(
        season_name=season.name,
        gameday_count=season_stats["total"],
        is_finished=season_stats["upcoming"] == 0,
        team_count=memberships["teams"],
        league_count=memberships["leagues"],
        last_gameday_name=last_gameday.name if last_gameday else None,
        last_gameday_date=last_gameday.date if last_gameday else None,
        today=today,
        games_total=games["total"],
        games_with_results=games["with_results"],
    )


def _readiness_card(gameday, league, today):
    status = compute_gameday_officials_compliance([gameday.pk])[gameday.pk]
    draft_gamedays = list(
        Gameday.objects.filter(
            league=league,
            date__gte=today,
            status=Gameday.STATUS_DRAFT,
        ).values_list("name", flat=True)
    )
    return staff_readiness_card(
        gameday=gameday,
        game_count=Gameinfo.objects.filter(gameday=gameday).count(),
        officials_assigned=GameOfficial.objects.filter(
            gameinfo__gameday=gameday
        ).count(),
        understaffed_games=status.violation_count if status.is_checked else 0,
        draft_gamedays=draft_gamedays,
        expiring_licences=_expiring_licences(gameday, today),
    )


def _expiring_licences(gameday, today) -> int:
    official_ids = list(
        GameOfficial.objects.filter(
            gameinfo__gameday=gameday, official__isnull=False
        ).values_list("official_id", flat=True)
    )
    history = bulk_history_by_official(official_ids)
    expiring = 0
    for entries in history.values():
        valid_now = best_valid_rank(entries, today)
        valid_on_gameday = best_valid_rank(entries, gameday.date)
        if valid_now is not None and valid_on_gameday is None:
            expiring += 1
    return expiring


class StaffProvider(CardProvider):
    role = "staff"

    def matches(self, *, user, team, official_id) -> bool:
        return league_overview(user).allowed

    def build(self, *, user, team, official_id, today) -> dict:
        return _staff_context(today, league_overview(user))


# --------------------------------------------------------------------------- #
# guest
# --------------------------------------------------------------------------- #
def _guest_context() -> dict:
    return {
        "role_text": _("home.providers.guest_role"),
        "context_text": None,
        "cards": [
            info_card(
                "guest",
                _("home.providers.guest_title"),
                _("home.providers.guest_summary"),
                links=[
                    {
                        "label": _("home.providers.guest_link_gamedays"),
                        "url": reverse("league-gameday-list"),
                    },
                    {
                        "label": _("home.providers.guest_link_officials"),
                        "url": reverse("view-officials-list-for-all-teams"),
                    },
                ],
            )
        ],
    }


class GuestProvider(CardProvider):
    role = "guest"

    def matches(self, *, user, team, official_id) -> bool:
        return True

    def build(self, *, user, team, official_id, today) -> dict:
        return _guest_context()


# Order matters: the first matching provider wins. Pinned by
# ``TestCardOrder`` / the context-shape tests.
PROVIDERS: tuple[CardProvider, ...] = (
    TeamProvider(),
    ClubProvider(),
    OfficialProvider(),
    StaffProvider(),
    GuestProvider(),
)


def resolve_provider(*, user, team, official_id) -> CardProvider:
    """The first provider whose role applies; the guest provider always does."""
    # GuestProvider.matches is unconditional, so the loop always returns.
    for provider in PROVIDERS:  # pragma: no branch -- the guest provider always matches
        if provider.matches(user=user, team=team, official_id=official_id):
            return provider
    raise AssertionError("the guest provider must match every request")
