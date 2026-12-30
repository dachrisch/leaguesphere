"""Team leave-club + rename workflow service (#3266).

The workflow keeps the ``Team`` primary key and every historical result/stat
attribution: approval updates the existing row in place, stores the old name in
``TeamNameHistory`` and audits the club change in the append-only
``ClubHistoryEntry`` trail through ``ClubHistoryService.record``.

Players belong to the team, so they move with it: this is deliberately not a
player transfer and creates no ``PlayerlistTransfer``/``PlayerBan`` rows.
"""

import logging
from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from gamedays.models import (
    Club,
    SeasonLeagueTeam,
    Team,
    TeamLeaveRenameRequest,
    TeamNameHistory,
)
from core.authz import holders_of
from gamedays.service.club_history_service import ClubHistoryService
from gamedays.service.fan_display import normalize_display_name
from gamedays.service.season import current_season
from notifications.service import notify, resolve
from gamedays.service.team_name_history import (
    validate_effective_date,
    validate_name_history,
)

logger = logging.getLogger(__name__)

CLUB_FIELDS = (
    "name",
    "display_name",
    "homepage",
    "street",
    "postal_code",
    "city",
    "country",
    "venue_name",
    "venue_street",
    "venue_postal_code",
    "venue_city",
    "venue_country",
    "association",
)


class TeamLeaveRenameError(ValidationError):
    """A workflow request the service refuses."""


class TeamLeaveRenameNotPending(TeamLeaveRenameError):
    """The request was already decided in the meantime."""


@dataclass(frozen=True)
class TeamLeaveRenameOutcome:
    request: TeamLeaveRenameRequest
    team: Team
    destination_club: Club | None
    club_created: bool
    renamed: bool
    club_changed: bool
    moodle_results: list


def _request_subject(pk: int) -> str:
    return f"teamleaverenamerequest:{pk}"


def _active_staff():
    return get_user_model().objects.filter(is_active=True, is_staff=True)


def _team_label(team) -> str:
    return team.description or team.name


def _notify_requested(request_obj, actor) -> None:
    notify(
        "team.leave_rename_requested",
        users=holders_of("team.manage", request_obj.team, legacy=_active_staff),
        params={"team": _team_label(request_obj.team)},
        url=reverse("team-leave-rename-detail", kwargs={"pk": request_obj.pk}),
        subject=_request_subject(request_obj.pk),
        actor=actor,
    )


def _notify_decided(request_obj, actor, approved: bool) -> None:
    resolve(_request_subject(request_obj.pk))
    notify(
        "team.leave_rename_approved" if approved else "team.leave_rename_rejected",
        users=[request_obj.requested_by] if request_obj.requested_by_id else [],
        params={"team": _team_label(request_obj.team)},
        url=reverse("team-leave-rename-detail", kwargs={"pk": request_obj.pk}),
        actor=actor,
    )


def _require_reason(reason):
    cleaned = (reason or "").strip()
    if not cleaned:
        raise TeamLeaveRenameError(_("gamedays.team_leave_rename.reason_required"))
    return cleaned


def _clean_new_club_data(data):
    """Validate a new-club payload and return a normalized dict (unsaved)."""
    if not isinstance(data, dict):
        raise TeamLeaveRenameError(_("gamedays.team_leave_rename.invalid_new_club"))
    cleaned = {field: data.get(field, "") for field in CLUB_FIELDS}
    for field in CLUB_FIELDS:
        if field == "association":
            continue
        cleaned[field] = (cleaned[field] or "").strip()
    if not cleaned["name"]:
        raise TeamLeaveRenameError(
            _("gamedays.team_leave_rename.new_club_name_required")
        )
    association = data.get("association")
    if association in ("", None):
        cleaned["association"] = None
    else:
        try:
            association_id = (
                association.pk if hasattr(association, "pk") else int(association)
            )
        except (TypeError, ValueError) as error:
            raise TeamLeaveRenameError(
                _("gamedays.team_leave_rename.invalid_new_club")
            ) from error
        from gamedays.models import Association

        if not Association.objects.filter(pk=association_id).exists():
            raise TeamLeaveRenameError(_("gamedays.team_leave_rename.invalid_new_club"))
        cleaned["association"] = Association.objects.get(pk=association_id)
    club = Club(**cleaned)
    try:
        club.full_clean()
    except ValidationError as error:
        raise TeamLeaveRenameError(error.messages) from error
    return cleaned


def _build_new_club(data) -> Club:
    cleaned = _clean_new_club_data(data)
    club = Club(**cleaned)
    club.save()
    return club


def _target_identity(
    team,
    new_name=None,
    new_description=None,
    new_display_name=None,
):
    name = team.name if new_name is None else (new_name or "").strip()
    description = (
        team.description if new_description is None else (new_description or "").strip()
    )
    if new_display_name is None:
        display_name = team.display_name or ""
    else:
        display_name = normalize_display_name(new_display_name)
    if not name:
        raise TeamLeaveRenameError(_("gamedays.team_leave_rename.name_required"))
    if not description:
        raise TeamLeaveRenameError(_("gamedays.team_leave_rename.description_required"))
    if len(name) > 100:
        raise TeamLeaveRenameError(_("gamedays.team_leave_rename.name_too_long"))
    if len(description) > 255:
        raise TeamLeaveRenameError(_("gamedays.team_leave_rename.description_too_long"))
    return name, description, display_name


def _validate_uniqueness(team, name, description):
    if Team.objects.filter(name=name).exclude(pk=team.pk).exists():
        raise TeamLeaveRenameError(_("gamedays.team_leave_rename.name_taken"))
    if Team.objects.filter(description=description).exclude(pk=team.pk).exists():
        raise TeamLeaveRenameError(_("gamedays.team_leave_rename.description_taken"))
    if (
        TeamNameHistory.objects.filter(description=description)
        .exclude(team_id=team.pk)
        .exists()
    ):
        raise TeamLeaveRenameError(
            _("gamedays.team_leave_rename.description_reserved_alias")
        )


def _validate_destination(team, destination_club, new_club_data):
    has_existing = destination_club is not None
    has_new = bool(new_club_data)
    if has_existing and has_new:
        raise TeamLeaveRenameError(
            _("gamedays.team_leave_rename.destination_or_new_club")
        )
    if team.is_sg and (has_existing or has_new):
        raise TeamLeaveRenameError(_("gamedays.team_leave_rename.sg_no_club_departure"))
    if has_new:
        _clean_new_club_data(new_club_data)
    if has_existing:
        if getattr(destination_club, "pk", None) is None:
            raise TeamLeaveRenameError(
                _("gamedays.team_leave_rename.invalid_destination")
            )
        if not Club.objects.filter(pk=destination_club.pk).exists():
            raise TeamLeaveRenameError(
                _("gamedays.team_leave_rename.invalid_destination")
            )
    return destination_club, new_club_data or {}


def validate_team_leave_rename(
    team,
    *,
    destination_club=None,
    new_club_data=None,
    new_name=None,
    new_description=None,
    new_display_name=None,
    reason,
    effective_date,
    today=None,
):
    """Validate one leave/rename proposal and return its normalized values."""
    if team is None or getattr(team, "pk", None) is None:
        raise TeamLeaveRenameError(_("gamedays.team_leave_rename.team_required"))
    reason = _require_reason(reason)
    validate_effective_date(team, effective_date, today=today)
    destination_club, new_club_data = _validate_destination(
        team, destination_club, new_club_data
    )
    name, description, display_name = _target_identity(
        team, new_name, new_description, new_display_name
    )
    if not team.is_sg and destination_club is not None:
        if destination_club.pk == team.club_id:
            destination_club = None
    _validate_uniqueness(team, name, description)
    renamed = (name, description, display_name) != (
        team.name,
        team.description,
        team.display_name or "",
    )
    club_changed = destination_club is not None and destination_club.pk != team.club_id
    if not renamed and not club_changed:
        raise TeamLeaveRenameError(_("gamedays.team_leave_rename.no_change"))
    return {
        "reason": reason,
        "effective_date": effective_date,
        "destination_club": destination_club,
        "new_club_data": new_club_data,
        "name": name,
        "description": description,
        "display_name": display_name,
        "renamed": renamed,
        "club_changed": club_changed,
    }


def create_team_leave_rename_request(
    team,
    actor,
    *,
    destination_club=None,
    new_club_data=None,
    new_name=None,
    new_description=None,
    new_display_name=None,
    reason,
    effective_date,
    today=None,
):
    values = validate_team_leave_rename(
        team,
        destination_club=destination_club,
        new_club_data=new_club_data,
        new_name=new_name,
        new_description=new_description,
        new_display_name=new_display_name,
        reason=reason,
        effective_date=effective_date,
        today=today,
    )
    with transaction.atomic():
        row = TeamLeaveRenameRequest.objects.create(
            team=team,
            source_club=team.club,
            destination_club=values["destination_club"],
            new_club_data=values["new_club_data"],
            new_name=values["name"],
            new_description=values["description"],
            new_display_name=values["display_name"],
            reason=values["reason"],
            effective_date=values["effective_date"],
            requested_by=actor,
        )
        _notify_requested(row, actor)
    return row


def create_team_for_club(
    actor,
    *,
    league,
    destination_club=None,
    new_club_data=None,
    new_name=None,
    new_description=None,
    new_display_name="",
    location="",
    category="",
):
    """Create and return a new team belonging to an existing or new club.

    The team enters the current season of ``league``. At least one club
    target is required because every team belongs to a club.
    """
    if league is None:
        raise TeamLeaveRenameError(_("gamedays.team_leave_rename.league_required"))
    season = current_season(league)
    if season is None:
        raise TeamLeaveRenameError(
            _("gamedays.team_leave_rename.league_without_season")
            % {"league": getattr(league, "name", league)}
        )
    has_existing = destination_club is not None
    has_new = bool(new_club_data)
    if has_existing and has_new:
        raise TeamLeaveRenameError(
            _("gamedays.team_leave_rename.destination_or_new_club")
        )
    if not has_existing and not has_new:
        raise TeamLeaveRenameError(_("gamedays.team_leave_rename.club_required"))
    if has_new:
        _clean_new_club_data(new_club_data)
    elif (
        getattr(destination_club, "pk", None) is None
        or not Club.objects.filter(pk=destination_club.pk).exists()
    ):
        raise TeamLeaveRenameError(_("gamedays.team_leave_rename.invalid_destination"))
    dummy = Team(
        name=new_name or "",
        description=new_description or "",
        display_name=new_display_name or "",
    )
    name, description, display_name = _target_identity(
        dummy, new_name, new_description, new_display_name
    )
    _validate_uniqueness(dummy, name, description)
    with transaction.atomic():
        club = destination_club
        if has_new:
            club = _build_new_club(new_club_data)
        team = Team(
            name=name,
            description=description,
            display_name=display_name,
            location=location or "",
            club=club,
            association_id=club.association_id,
            category=category or "",
        )
        team.save()
        ClubHistoryService.record(
            actor=actor,
            action="team_added",
            club=club,
            changes={"team": {"id": team.pk, "name": team.description}},
            note="",
        )
        row, _created = SeasonLeagueTeam.objects.get_or_create(
            season=season, league=league
        )
        row.teams.add(team)
    return team


def _club_history_payload(team, values):
    return {
        "team": {"id": team.pk, "name": values["description"]},
        "effective_date": values["effective_date"].isoformat(),
    }


def _rename_changes(old_values, values):
    old_name, old_description, old_display_name = old_values
    changes = {}
    if old_description != values["description"]:
        changes["description"] = {
            "old": old_description,
            "new": values["description"],
        }
    if old_name != values["name"]:
        changes["short_name"] = {"old": old_name, "new": values["name"]}
    if old_display_name != values["display_name"]:
        changes["display_name"] = {
            "old": old_display_name,
            "new": values["display_name"],
        }
    changes["effective_date"] = values["effective_date"].isoformat()
    return changes


def _rename_clubs(team, old_club, destination_club, club_changed):
    if team.is_sg:
        return list(team.sg_clubs.all())
    if club_changed:
        clubs = []
        for club in (old_club, destination_club):
            if club is not None and club not in clubs:
                clubs.append(club)
        return clubs
    return [team.club] if team.club is not None else []


def _record_club_history(
    actor,
    team,
    old_club,
    destination_club,
    values,
    club_changed,
    renamed,
    old_values,
):
    payload = _club_history_payload(team, values)
    if club_changed:
        if old_club is not None:
            ClubHistoryService.record(
                actor=actor,
                action="team_removed",
                club=old_club,
                changes=payload,
                note=values["reason"],
            )
        ClubHistoryService.record(
            actor=actor,
            action="team_added",
            club=destination_club,
            changes=payload,
            note=values["reason"],
        )
    if renamed:
        changes = _rename_changes(old_values, values)
        for club in _rename_clubs(team, old_club, destination_club, club_changed):
            ClubHistoryService.record(
                actor=actor,
                action="renamed",
                club=club,
                changes=changes,
                note=values["reason"],
            )


def _sync_moodle(team, description_changed):
    if not description_changed:
        return []
    from gamedays.service import officials_hooks

    try:
        return officials_hooks.sync_team_rename(team)
    except Exception:  # noqa: BLE001 - write-back must not roll back local state
        logger.exception("team rename Moodle sync hook failed for team=%s", team.pk)
        return [
            {
                "official_id": None,
                "name": "",
                "external_id": False,
                "status": "failed",
                "error": "sync_hook_failed",
            }
        ]


def approve_team_leave_rename_request(
    request_obj,
    actor,
    *,
    note="",
    today=None,
):
    """Approve and apply a pending request atomically, then sync Moodle."""
    with transaction.atomic():
        locked = (
            TeamLeaveRenameRequest.objects.select_for_update()
            .select_related("team", "destination_club", "source_club")
            .get(pk=request_obj.pk)
        )
        if locked.status != TeamLeaveRenameRequest.STATUS_PENDING:
            raise TeamLeaveRenameNotPending(_("gamedays.team_leave_rename.not_pending"))
        team = (
            Team.objects.select_for_update()
            .select_related("club")
            .get(pk=locked.team_id)
        )
        values = validate_team_leave_rename(
            team,
            destination_club=locked.destination_club,
            new_club_data=locked.new_club_data,
            new_name=locked.new_name,
            new_description=locked.new_description,
            new_display_name=locked.new_display_name,
            reason=locked.reason,
            effective_date=locked.effective_date,
            today=today,
        )
        old_club = team.club
        old_description = team.description
        old_name = team.name
        old_display_name = team.display_name or ""
        club_created = False
        destination_club = values["destination_club"]
        if values["new_club_data"]:
            destination_club = _build_new_club(values["new_club_data"])
            club_created = True
        club_changed = (
            destination_club is not None and destination_club.pk != team.club_id
        )
        renamed = (values["name"], values["description"], values["display_name"]) != (
            old_name,
            old_description,
            old_display_name,
        )
        if renamed:
            previous = list(
                TeamNameHistory.objects.filter(team=team).order_by("valid_until", "pk")
            )
            valid_from = previous[-1].valid_until if previous else None
            history = TeamNameHistory(
                team=team,
                description=old_description,
                name=old_name,
                display_name=old_display_name,
                valid_from=valid_from,
                valid_until=values["effective_date"],
                changed_by=actor,
                reason=values["reason"],
            )
            validate_name_history([*previous, history])
            history.save()
        team.name = values["name"]
        team.description = values["description"]
        team.display_name = values["display_name"]
        if club_changed:
            team.club = destination_club
            team.club_changed_on = values["effective_date"]
        team.save()
        _record_club_history(
            actor,
            team,
            old_club,
            destination_club,
            values,
            club_changed,
            renamed,
            (old_name, old_description, old_display_name),
        )
        locked.destination_club = destination_club
        locked.status = TeamLeaveRenameRequest.STATUS_APPROVED
        locked.decided_by = actor
        locked.decided_at = timezone.now()
        locked.decision_note = note or ""
        locked.save(
            update_fields=[
                "destination_club",
                "status",
                "decided_by",
                "decided_at",
                "decision_note",
            ]
        )
        _notify_decided(locked, actor, approved=True)
    moodle_results = _sync_moodle(team, values["description"] != old_description)
    if moodle_results:
        locked.moodle_sync_results = moodle_results
        locked.save(update_fields=["moodle_sync_results"])
    request_obj.status = locked.status
    request_obj.destination_club = locked.destination_club
    request_obj.decided_by = locked.decided_by
    request_obj.decided_at = locked.decided_at
    request_obj.decision_note = locked.decision_note
    request_obj.moodle_sync_results = locked.moodle_sync_results
    return locked


def reject_team_leave_rename_request(request_obj, actor, *, note=""):
    with transaction.atomic():
        locked = TeamLeaveRenameRequest.objects.select_for_update().get(
            pk=request_obj.pk
        )
        if locked.status != TeamLeaveRenameRequest.STATUS_PENDING:
            raise TeamLeaveRenameNotPending(_("gamedays.team_leave_rename.not_pending"))
        locked.status = TeamLeaveRenameRequest.STATUS_REJECTED
        locked.decided_by = actor
        locked.decided_at = timezone.now()
        locked.decision_note = note or ""
        locked.save(
            update_fields=["status", "decided_by", "decided_at", "decision_note"]
        )
        _notify_decided(locked, actor, approved=False)
    return locked
