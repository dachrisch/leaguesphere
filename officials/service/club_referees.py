"""Club referee reassignment (#3242).

The single write path for moving an official to another team of the same club:
both ids are checked against the club server-side (never trusted from the
form), the local change and its ``ClubHistoryEntry`` commit together, and the
history entry is the only audit log.

SG seam (#3243): shared teams (Spielgemeinschaften) are not modeled yet. Until
they are, a destination must be one of the club's own teams. When SG
participation lands, extend ``team_is_allowed_destination`` and
``destination_teams_for_club`` together; no fake SG model is introduced here.
"""

from dataclasses import dataclass

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from gamedays.models import Team
from gamedays.service.club_history_service import ClubHistoryService
from officials.models import Official


class RefereeReassignmentRefused(PermissionDenied):
    """The posted official or destination team does not belong to the club."""


@dataclass(frozen=True)
class ReassignmentOutcome:
    changed: bool
    official: Official
    previous_team: Team
    new_team: Team


def destination_teams_for_club(club):
    """Teams an official of ``club`` may be assigned to (the SG seam, #3243)."""
    return Team.objects.filter(club=club).order_by("description")


def team_is_allowed_destination(team: Team, club) -> bool:
    """Only the club's own teams until SG participation is modeled (#3243)."""
    return team is not None and team.club_id == club.pk


def reassign_club_referee(
    *, club, official: Official, destination_team: Team, actor
) -> ReassignmentOutcome:
    """Move ``official`` to ``destination_team`` and record one history entry.

    Raises ``RefereeReassignmentRefused`` for an official of another club or a
    destination outside the club. A same-team save is a no-op: no history row.
    """
    previous_team = official.team
    if previous_team.club_id != club.pk:
        raise RefereeReassignmentRefused("official does not belong to this club")
    if not team_is_allowed_destination(destination_team, club):
        raise RefereeReassignmentRefused("team does not belong to this club")
    if previous_team.pk == destination_team.pk:
        return ReassignmentOutcome(False, official, previous_team, destination_team)
    full_name = f"{official.first_name} {official.last_name}".strip()
    with transaction.atomic():
        official.team = destination_team
        official.save(update_fields=["team"])
        ClubHistoryService.record(
            actor=actor,
            action="referee_reassigned",
            club=club,
            changes={
                "referee": {"old": "", "new": full_name},
                "team": {
                    "old": previous_team.description,
                    "new": destination_team.description,
                },
            },
            note=_("officials.club_referees.audit_note"),
        )
    return ReassignmentOutcome(True, official, previous_team, destination_team)
