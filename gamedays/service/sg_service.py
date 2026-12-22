"""Spielgemeinschaft (SG) domain validation and membership writes (#3243).

An SG is a ``Team`` with ``is_sg=True`` co-owned by 2-5 clubs through
``Team.sg_clubs``. Single-club teams keep ``Team.club``; an SG team has no
single club. Member clubs never merge into one Verein group for §59: the
grouping reads ``Team.club`` only and explicitly ignores SG membership.

Membership changes are club-scoped writes, so every added or removed member
club gets a ``ClubHistoryEntry`` through ``ClubHistoryService.record``.
``set_sg_clubs`` is the only supported membership write path: direct
``Team.sg_clubs`` M2M writes bypass the range check and the per-club audit.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _

from gamedays.models import Club, Team
from gamedays.service.club_history_service import ClubHistoryService

SG_MIN_CLUBS = 2
SG_MAX_CLUBS = 5


class SGError(ValidationError):
    """An invalid SG configuration or membership change."""


def validate_sg_clubs(clubs) -> list[Club]:
    """Return the distinct clubs, enforcing the 2-5 member range."""
    unique = {}
    for club in clubs or ():
        if club is None or getattr(club, "pk", None) is None:
            raise SGError(_("gamedays.sg.club_required"))
        unique.setdefault(club.pk, club)
    if not (SG_MIN_CLUBS <= len(unique) <= SG_MAX_CLUBS):
        raise SGError(
            _("gamedays.sg.club_count")
            % {
                "min": SG_MIN_CLUBS,
                "max": SG_MAX_CLUBS,
                "count": len(unique),
            }
        )
    return list(unique.values())


def validate_team_model(team: Team) -> None:
    """Model ``clean()`` validation for SG teams (delegated to the service)."""
    if not team.is_sg:
        return
    if team.club_id is not None:
        raise SGError({"club": _("gamedays.models.team_sg_has_no_single_club")})
    if team.pk is not None:
        count = team.sg_clubs.count()
        if not (SG_MIN_CLUBS <= count <= SG_MAX_CLUBS):
            raise SGError(
                {
                    "sg_clubs": _("gamedays.models.team_sg_club_count")
                    % {"min": SG_MIN_CLUBS, "max": SG_MAX_CLUBS, "count": count}
                }
            )


def team_belongs_to_club(team: Team, club) -> bool:
    """Does ``team`` belong to ``club``: its own club or an SG membership?"""
    if team is None or club is None:
        return False
    if team.club_id == club.pk:
        return True
    return bool(team.is_sg and team.sg_clubs.filter(pk=club.pk).exists())


def validate_sg_team(team: Team, clubs=None) -> list[Club]:
    """Validate an SG team's single-club exclusion and member clubs."""
    if not team.is_sg:
        if clubs or (team.pk is not None and team.sg_clubs.exists()):
            raise SGError(_("gamedays.sg.non_sg_members_forbidden"))
        return []
    if team.club_id is not None:
        raise SGError(_("gamedays.sg.sg_has_no_single_club"))
    selected = team.sg_clubs.all() if clubs is None else clubs
    return validate_sg_clubs(selected)


def _record_membership(actor, action, club, team) -> None:
    ClubHistoryService.record(
        actor=actor,
        action=action,
        club=club,
        changes={
            "team": {
                "id": team.pk,
                "name": team.description,
            }
        },
        note="",
    )


def set_sg_clubs(team: Team, clubs, actor=None) -> list[Club]:
    """Replace ``team``'s SG member clubs and audit each change per club.

    This is the only supported membership write path; direct ``Team.sg_clubs``
    M2M writes skip validation and audit. A non-SG team may only clear
    membership. An SG team must keep 2-5 distinct member clubs. Returns the
    resulting member clubs in input order.
    """
    if team.pk is None:
        raise SGError(_("gamedays.sg.team_must_be_saved"))
    if not team.is_sg:
        if clubs:
            raise SGError(_("gamedays.sg.non_sg_members_forbidden"))
        selected = []
    else:
        if team.club_id is not None:
            raise SGError(_("gamedays.sg.sg_has_no_single_club"))
        selected = validate_sg_clubs(clubs)
    by_id = {club.pk: club for club in selected}
    with transaction.atomic():
        before = {club.pk: club for club in team.sg_clubs.all()}
        after_ids = set(by_id)
        added = [by_id[pk] for pk in sorted(after_ids - set(before))]
        removed = [before[pk] for pk in sorted(set(before) - after_ids)]
        team.sg_clubs.set(selected)
        # Membership is an input to the public snapshot and progress-feed
        # ETags (both read Team.updated_at); set() does not save the team.
        team.save(update_fields=["updated_at"])
        for club in added:
            _record_membership(actor, "sg_member_added", club, team)
        for club in removed:
            _record_membership(actor, "sg_member_removed", club, team)
    return selected
