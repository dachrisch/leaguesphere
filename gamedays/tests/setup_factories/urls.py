"""Canonical public team dashboard URLs for tests (#3370)."""

from django.urls import reverse


def team_page(team, season=None):
    if season is None:
        return reverse(
            "club-team-dashboard", kwargs={"slug": team.club.slug, "pk": team.pk}
        )
    return reverse(
        "club-team-dashboard-season",
        kwargs={"slug": team.club.slug, "pk": team.pk, "season_id": season.pk},
    )
