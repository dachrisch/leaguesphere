"""Placeholder teams created by the gameday designer belong to the dummy club."""

from gamedays.models import Team
from gamedays.models.club import get_or_create_dummy_club


def get_or_create_placeholder_team(name, location=""):
    """Return the placeholder team, creating new ones under the dummy club.

    Existing teams are reused unchanged, matching ``get_or_create`` so a real
    team with the same name is never reparented.
    """
    existing = Team.objects.filter(name=name).first()
    if existing is not None:
        return existing, False
    return Team.objects.get_or_create(
        name=name,
        defaults={
            "description": name,
            "location": location,
            "club": get_or_create_dummy_club(),
        },
    )
