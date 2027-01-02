"""Read-only association aggregates owned by gamedays."""

from django.db.models import Q
from django.utils import timezone

from gamedays.models import Association, Club, Gameday, League, Team
from gamedays.service.club_visibility import public_clubs, public_teams


def owned_leagues(association):
    return League.objects.filter(association=association).order_by("name", "pk")


def member_clubs(association):
    return public_clubs(Club.objects.filter(association=association)).order_by(
        "name", "pk"
    )


def child_associations(association):
    return Association.objects.filter(parent=association).order_by("name", "pk")


def representative_teams(association):
    clubs = Club.objects.filter(association=association, is_representative=True)
    return Team.objects.filter(club__in=clubs).order_by("description", "pk")


def _association_team_ids(association):
    return Team.objects.filter(
        Q(club__association=association) | Q(association=association)
    ).values("pk")


def association_gamedays(association, season=None):
    """Published gamedays of owned leagues or involving association teams."""
    team_ids = _association_team_ids(association)
    query = (
        Q(league__association=association)
        | Q(gameinfo__gameresult__team_id__in=team_ids)
        | Q(gameinfo__officials_id__in=team_ids)
    )
    gamedays = (
        Gameday.objects.filter(query).exclude(status=Gameday.STATUS_DRAFT).distinct()
    )
    if season is not None:
        gamedays = gamedays.filter(season=season)
    return gamedays.order_by("date", "start", "pk")


def upcoming_gamedays(association, limit=3):
    today = timezone.localdate()
    return association_gamedays(association).filter(date__gte=today)[:limit]


def last_completed_gameday(association):
    return (
        association_gamedays(association)
        .filter(status=Gameday.STATUS_COMPLETED)
        .order_by("-date", "-start", "-pk")
        .first()
    )
