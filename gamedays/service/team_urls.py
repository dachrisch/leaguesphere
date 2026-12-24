"""Canonical URLs for the public team dashboard.

The dashboard lives under the club path (``/club/<slug>/team/<pk>/...``).
A team belongs to its own club, while a Spielgemeinschaft (SG) team has no
single club and is reachable through any of its member club slugs; links use
the first member club by name. Reversing by URL name keeps this module free
of imports from the consumer apps (``teammanager`` / ``roster``).
"""

from django.urls import reverse

TEAM_DASHBOARD_URL = "club-team-dashboard"
TEAM_DASHBOARD_SEASON_URL = "club-team-dashboard-season"


def canonical_club_for_team(team, sg_clubs=None):
    """The club that owns the team's canonical dashboard URL, or ``None``."""
    if getattr(team, "club_id", None):
        return team.club
    if getattr(team, "is_sg", False):
        clubs = list(sg_clubs) if sg_clubs is not None else list(team.sg_clubs.all())
        if clubs:
            return min(clubs, key=lambda club: (club.name.casefold(), club.pk))
    return None


def team_dashboard_url(team, season_id=None, club=None, sg_clubs=None) -> str:
    """The canonical dashboard URL for ``team`` (season form when given).

    ``club`` is a known member/own club the caller already holds, so a page
    listing SG teams does not pay a query per team. Otherwise the canonical
    club is resolved from the team itself. A team without any club has no
    dashboard URL and returns ``""``.
    """
    target_club = (
        getattr(team, "club", None) if getattr(team, "club_id", None) else None
    )
    if target_club is None:
        target_club = club or canonical_club_for_team(team, sg_clubs=sg_clubs)
    if target_club is None:
        return ""
    if season_id is not None:
        return reverse(
            TEAM_DASHBOARD_SEASON_URL,
            kwargs={
                "slug": target_club.slug,
                "pk": team.pk,
                "season_id": season_id,
            },
        )
    return reverse(
        TEAM_DASHBOARD_URL,
        kwargs={"slug": target_club.slug, "pk": team.pk},
    )
