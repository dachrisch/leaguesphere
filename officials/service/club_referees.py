"""Club referee reassignment (#3242).

The single write path for moving an official to another team of the same club
(including an SG team the club co-owns): both ids are checked against the club
server-side (never trusted from the form), the local change and its
``ClubHistoryEntry`` commit together, and the history entry is the only audit
log. ``team_belongs_to_club`` is the shared ownership rule (#3243).
"""

from dataclasses import dataclass

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q

from gamedays.models import Team
from gamedays.service.club_history_service import ClubHistoryService
from gamedays.service.sg_service import team_belongs_to_club
from officials.models import Official
from officials.service.moodle.team_writeback import (
    NOOP,
    MoodleTeamSyncResult,
    sync_team_to_moodle,
)


class RefereeReassignmentRefused(PermissionDenied):
    """The posted official or destination team does not belong to the club."""


@dataclass(frozen=True)
class ReassignmentOutcome:
    changed: bool
    official: Official
    previous_team: Team
    new_team: Team
    moodle: MoodleTeamSyncResult


def club_referees_queryset(club):
    """Officials assigned to the club's own visible or co-owned SG teams."""
    from gamedays.service.club_visibility import dummy_team_q

    return (
        Official.objects.filter(
            Q(team__club=club) | Q(team__is_sg=True, team__sg_clubs=club)
        )
        .exclude(dummy_team_q("team__"))
        .distinct()
    )


def club_referee_count(club) -> int:
    """The club's referee count, one aggregate query."""
    return club_referees_queryset(club).count()


def team_is_allowed_destination(team: Team, club) -> bool:
    """A club's own teams and the SG teams the club co-owns are destinations."""
    return team_belongs_to_club(team, club)


def reassign_club_referee(
    *, club, official: Official, destination_team: Team, actor
) -> ReassignmentOutcome:
    """Move ``official`` to ``destination_team`` and record one history entry.

    Raises ``RefereeReassignmentRefused`` for an official of another club or a
    destination outside the club. A same-team save is a no-op: no history row.
    """
    previous_team = official.team
    if not team_belongs_to_club(previous_team, club):
        raise RefereeReassignmentRefused("official does not belong to this club")
    if not team_is_allowed_destination(destination_team, club):
        raise RefereeReassignmentRefused("team does not belong to this club")
    if previous_team.pk == destination_team.pk:
        return ReassignmentOutcome(
            False,
            official,
            previous_team,
            destination_team,
            MoodleTeamSyncResult(NOOP),
        )
    full_name = f"{official.first_name} {official.last_name}".strip()
    with transaction.atomic():
        official.team = destination_team
        official.save(update_fields=["team"])
        ClubHistoryService.record(
            actor=actor,
            action="referee_reassigned",
            club=club,
            changes={
                "referee": {"id": official.pk, "name": full_name},
                "team": {
                    "old": previous_team.description,
                    "new": destination_team.description,
                },
            },
            # A stable key, translated by the history page in the reader's
            # language instead of freezing the writer's active language.
            note="teammanager.club_referees.audit_note",
        )
    return ReassignmentOutcome(
        True,
        official,
        previous_team,
        destination_team,
        sync_team_to_moodle(official),
    )
