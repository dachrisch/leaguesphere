"""Shared read-time club metrics for the club page and journey dashboard.

The public club page (#3241) and the journey club metrics endpoint (#3244)
must agree on what belongs to a club: its own teams plus the SG teams it
co-owns, the free-text venue match, the category buckets and the completed
games of a season. The helpers here are pure query builders / aggregations
over ``gamedays`` models; roster and officials aggregates live in their own
apps because ``gamedays`` is the shared lower layer and must not import them.
"""

from collections import defaultdict
from typing import Dict, Optional

from django.db.models import Q

from gamedays.models import Gameday, Gameinfo, Gameresult, Team, TeamCategory
from gamedays.service.draft_visibility import hide_drafts

ADULTS = "adults"
WOMEN = "women"
YOUTH = "youth"
UNKNOWN = "unknown"

MAX_NUMERIC_PK_DIGITS = 18


def safe_numeric_pk(raw) -> Optional[int]:
    """Return the integer a filter value denotes, or ``None``.

    ``isdecimal`` rejects superscript digits (``'²'``) that ``int`` cannot
    parse, and the length cap keeps ``int`` clear of its string-digit limit,
    so a hostile query value can never raise ``ValueError`` here.
    """
    text = str(raw).strip()
    if not text.isdecimal() or len(text) > MAX_NUMERIC_PK_DIGITS:
        return None
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def select_club(clubs, raw):
    """Pick one club from ``clubs`` for a filter value (id or slug).

    A numeric value that names a club id wins over a club whose slug happens
    to be the same digits; otherwise the slug is matched. Both endpoints use
    this rule so they can never resolve the same value differently.
    """
    text = str(raw).strip() if raw is not None else ""
    if not text:
        return None
    numeric = safe_numeric_pk(text)
    if numeric is not None:
        for club in clubs:
            if club.pk == numeric:
                return club
    for club in clubs:
        if club.slug == text:
            return club
    return None


def resolve_club(raw):
    """Resolve a club filter value (id or slug) to a ``Club``, or ``None``."""
    from gamedays.models import Club

    text = str(raw).strip() if raw is not None else ""
    if not text:
        return None
    condition = Q(slug=text)
    numeric = safe_numeric_pk(text)
    if numeric is not None:
        condition |= Q(pk=numeric)
    return select_club(list(Club.objects.filter(condition)), raw)


def category_bucket(category: str) -> str:
    """The page/API bucket: adults / women / youth / unknown.

    ``Team.category`` is an exact class (U11 … U19); every youth class is
    grouped together, like the club page's "adults / women / youth" wording.
    """
    if category == TeamCategory.WOMEN:
        return WOMEN
    if category == TeamCategory.ADULTS:
        return ADULTS
    if category:
        return YOUTH
    return UNKNOWN


def club_team_queryset(club):
    """The club's own visible teams plus SG teams the club co-owns (distinct)."""
    from gamedays.service.club_visibility import public_teams

    return (
        public_teams(Team.objects.filter(Q(club=club) | Q(is_sg=True, sg_clubs=club)))
        .select_related("club")
        .distinct()
        .order_by("description")
    )


def venue_gameday_q(club) -> Optional[Q]:
    """Match gamedays at a club's venue: structured FK plus legacy text fallback.

    ``Gameday.venue`` is the structured match (#3245). Rows without a venue
    (legacy/draft data) still match when the free-text address contains the
    venue's street or name. A club without any venue text keeps returning
    ``None`` so pages without a venue pay no query.
    """
    terms = [term for term in (club.venue_street, club.venue_name) if term]
    if not terms:
        return None
    query = Q(venue=club)
    text_query = Q()
    for term in terms:
        text_query |= Q(address__icontains=term)
    return query | (Q(venue__isnull=True) & text_query)


def season_aggregates(
    team_ids,
    season,
    *,
    actor=None,
    legacy_public: bool = False,
    hide_draft_gamedays: bool = False,
) -> Dict[str, int]:
    """Games played, W/L/T and points of the club teams in ``season``.

    One query: all result rows of the completed games in which a club team
    took part (including the opponent rows, so the fallback when ``pa`` is
    missing can use the other side). ``games_played`` counts distinct games;
    W/L/T and points are per club-team result row, so an intra-club game is
    one game but one win and one loss for the club's two teams.

    The club page keeps its existing behaviour (drafts not filtered there);
    the journey endpoint passes ``hide_draft_gamedays=True`` so drafts stay
    hidden through the same visibility rule as its feed.
    """
    team_ids = list(team_ids)
    empty = {
        "games_played": 0,
        "wins": 0,
        "losses": 0,
        "ties": 0,
        "points_scored": 0,
        "points_conceded": 0,
    }
    if season is None or not team_ids:
        return empty

    club_games = Gameresult.objects.filter(
        team_id__in=team_ids,
        gameinfo__gameday__season_id=season.pk,
        gameinfo__status=Gameinfo.STATUS_COMPLETED,
    )
    if hide_draft_gamedays:
        visible_gamedays = hide_drafts(
            Gameday.objects.all(), actor, legacy_public=legacy_public
        )
        club_games = club_games.filter(gameinfo__gameday__in=visible_gamedays)

    rows = list(
        Gameresult.objects.filter(
            gameinfo_id__in=club_games.values("gameinfo_id")
        ).values("gameinfo_id", "team_id", "fh", "sh", "pa", "isHome")
    )
    if not rows:
        return empty

    team_id_set = set(team_ids)
    by_game = defaultdict(list)
    for row in rows:
        by_game[row["gameinfo_id"]].append(row)

    wins = losses = ties = 0
    scored = conceded = 0
    for results in by_game.values():
        for row in results:
            if row["team_id"] not in team_id_set:
                continue
            own = (row["fh"] or 0) + (row["sh"] or 0)
            opponent = next(
                (other for other in results if other["isHome"] != row["isHome"]),
                None,
            )
            against = row["pa"]
            if against is None and opponent is not None:
                against = (opponent["fh"] or 0) + (opponent["sh"] or 0)
            against = against or 0
            scored += own
            conceded += against
            if own > against:
                wins += 1
            elif own < against:
                losses += 1
            else:
                ties += 1

    return {
        "games_played": len(by_game),
        "wins": wins,
        "losses": losses,
        "ties": ties,
        "points_scored": scored,
        "points_conceded": conceded,
    }
