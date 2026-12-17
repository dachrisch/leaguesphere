"""Service functions behind the schedule-template custom actions.

The ViewSet actions stay thin adapters: they validate the request, call one of
these functions and format the response. The write logic lives here so it can
be tested without an HTTP request and reused by other callers later.
"""

from django.db import transaction
from django.shortcuts import get_object_or_404

from gamedays.models import Gameday
from gameday_designer.models import ScheduleTemplate, TemplateApplication, TemplateSlot
from gameday_designer.service.template_application_service import (
    TemplateApplicationService,
)
from gameday_designer.service.template_validation_service import (
    TemplateValidationService,
)

REQUIRED_SAVE_FIELDS = ("name", "num_teams", "num_fields", "num_groups", "slots")
SHARING_CHOICES = (
    ScheduleTemplate.SHARING_PRIVATE,
    ScheduleTemplate.SHARING_ASSOCIATION,
    ScheduleTemplate.SHARING_GLOBAL,
)


# Slot keys that reach an integer column, with the value a missing key gets.
SLOT_INT_FIELDS = {
    "field": 1,
    "slot_order": 1,
    "home_group": None,
    "away_group": None,
    "official_group": None,
    "home_team": None,
    "away_team": None,
    "official_team": None,
    "break_after": 0,
}


class TemplateActionError(Exception):
    """A request-shaped error the action turns into a 400.

    ``reason`` is a stable code the view maps to a fixed client-facing
    message, so the exception's own text never reaches the response
    (CodeQL py/stack-trace-exposure).
    """

    def __init__(self, message: str, *, reason: str = "invalid") -> None:
        super().__init__(message)
        self.reason = reason


def apply_template(
    template: ScheduleTemplate,
    *,
    gameday_id,
    team_mapping,
    applied_by,
    start_time,
    game_duration,
    break_duration,
    num_fields,
):
    """Apply a template to a gameday and return the application result.

    ``IntegrityError`` propagates: the action maps it (and
    ``ApplicationError``) to a 400 after logging, exactly as before.
    """
    gameday = get_object_or_404(Gameday, pk=gameday_id)
    service = TemplateApplicationService(
        template=template,
        gameday=gameday,
        team_mapping=team_mapping,
        applied_by=applied_by,
        start_time=start_time,
        game_duration=game_duration,
        break_duration=break_duration,
        num_fields=num_fields,
    )
    return service.apply()


def clone_template(template: ScheduleTemplate, *, new_name, user) -> ScheduleTemplate:
    """Clone a template with all its slots, update rules and team rules."""
    cloned_template = ScheduleTemplate.objects.create(
        name=new_name or f"Copy of {template.name}",
        description=template.description,
        num_teams=template.num_teams,
        num_fields=template.num_fields,
        num_groups=template.num_groups,
        game_duration=template.game_duration,
        sharing=ScheduleTemplate.SHARING_PRIVATE,
        association=None,
        created_by=user if user.is_authenticated else None,
        updated_by=user if user.is_authenticated else None,
    )

    for slot in template.slots.all():
        cloned_slot = slot
        cloned_slot.pk = None  # Create new instance
        cloned_slot.template = cloned_template
        cloned_slot.save()

    for update_rule in template.update_rules.all():
        # Need to map old slot to new slot
        original_slot = update_rule.slot
        new_slot = cloned_template.slots.get(
            field=original_slot.field, slot_order=original_slot.slot_order
        )

        cloned_rule = update_rule
        cloned_rule.pk = None
        cloned_rule.template = cloned_template
        cloned_rule.slot = new_slot
        cloned_rule.save()

        # Unreachable: ``cloned_rule`` aliases ``update_rule`` and was saved with
        # a new pk, so its related manager is already empty. Kept verbatim so
        # the extraction does not change behaviour.
        for (
            team_rule
        ) in (
            update_rule.team_rules.all()
        ):  # pragma: no branch -- aliased rule has no team rules left
            cloned_team_rule = team_rule
            cloned_team_rule.pk = None
            cloned_team_rule.update_rule = cloned_rule
            cloned_team_rule.save()

    return cloned_template


def validate_template(template: ScheduleTemplate) -> dict:
    """Validation payload for the ``validate`` action."""
    service = TemplateValidationService(template)
    is_valid, errors, warnings = service.validate()
    return {
        "is_valid": is_valid,
        "errors": [_rule_payload(err) for err in errors],
        "warnings": [_rule_payload(warn) for warn in warnings],
    }


def _rule_payload(rule) -> dict:
    return {
        "id": rule.id,
        "type": rule.type,
        "message": rule.message,
        "affected_slots": rule.affected_slots,
    }


def preview_slots(template: ScheduleTemplate):
    """The template's slots in preview order (field, then slot order)."""
    return template.slots.all().order_by("field", "slot_order")


def _staff_may_share(user):
    """The legacy sharing rule: staff only."""
    return lambda template: bool(user.is_staff)


def save_template_from_designer(data, user, may_share=None) -> ScheduleTemplate:
    """Create a template from a designer ``GenericTemplate`` payload.

    ``may_share(template)`` decides an association or global ``sharing`` on the
    unsaved template (the view passes the kernel's decision, R3-8); without it
    the legacy rule applies: staff only. Raises ``TemplateActionError`` with the
    message the action returns as ``{"error": ...}``.
    """
    if may_share is None:
        may_share = _staff_may_share(user)
    for field in REQUIRED_SAVE_FIELDS:
        if field not in data:
            raise TemplateActionError(
                f"Missing required field: {field}", reason=f"missing:{field}"
            )

    num_teams = data["num_teams"]
    num_fields = data["num_fields"]
    game_duration = data.get("game_duration", 70)

    if isinstance(num_teams, bool) or not isinstance(num_teams, int) or num_teams < 1:
        raise TemplateActionError(
            "num_teams must be a positive integer", reason="num-teams"
        )
    if (
        isinstance(num_fields, bool)
        or not isinstance(num_fields, int)
        or num_fields < 1
    ):
        raise TemplateActionError(
            "num_fields must be a positive integer", reason="num-fields"
        )
    if (
        isinstance(game_duration, bool)
        or not isinstance(game_duration, int)
        or not (30 <= game_duration <= 120)
    ):
        raise TemplateActionError(
            "game_duration must be an integer between 30 and 120",
            reason="game-duration",
        )

    num_groups = data["num_groups"]
    if (
        isinstance(num_groups, bool)
        or not isinstance(num_groups, int)
        or num_groups < 1
    ):
        raise TemplateActionError(
            "num_groups must be a positive integer", reason="num-groups"
        )

    # Validate every slot before anything is written: a string id used to
    # raise deep in the insert and leave an orphan template behind (UI of the
    # designer; M2 rehearsal). A bad slot is a 400, not a 500.
    slots = _validated_slots(data)

    gameday = None
    gameday_id = data.get("gameday_id")
    if gameday_id is not None:
        if isinstance(gameday_id, bool) or not isinstance(gameday_id, int):
            raise TemplateActionError("gameday_id must be an integer", reason="gameday")
        gameday = Gameday.objects.filter(pk=gameday_id).first()
        if gameday is None:
            raise TemplateActionError("Unknown gameday", reason="gameday")

    sharing = data.get("sharing", ScheduleTemplate.SHARING_PRIVATE)
    if sharing not in SHARING_CHOICES:
        sharing = ScheduleTemplate.SHARING_PRIVATE

    if sharing != ScheduleTemplate.SHARING_PRIVATE and not may_share(
        ScheduleTemplate(
            sharing=sharing, league=gameday.league if gameday is not None else None
        )
    ):
        raise TemplateActionError(
            "Only staff can save templates as association or global.",
            reason="sharing-staff",
        )

    with transaction.atomic():
        template = ScheduleTemplate.objects.create(
            name=data["name"],
            description=data.get("description", ""),
            num_teams=num_teams,
            num_fields=num_fields,
            num_groups=num_groups,
            game_duration=game_duration,
            sharing=sharing,
            # R3-8: a template saved from a gameday belongs to its league, so
            # the league admin's template.share applies to it.
            league=gameday.league if gameday is not None else None,
            created_by=user if user.is_authenticated else None,
            updated_by=user if user.is_authenticated else None,
        )
        _create_slots(template, slots)

    return template


def _validated_slots(data) -> list:
    """The payload's slots, or ``TemplateActionError``: a list of objects whose
    integer columns really hold non-negative integers."""
    slots = data.get("slots", [])
    if not isinstance(slots, list):
        raise TemplateActionError("slots must be a list", reason="slot")
    for slot in slots:
        if not isinstance(slot, dict):
            raise TemplateActionError("A slot must be an object", reason="slot")
        for name, default in SLOT_INT_FIELDS.items():
            value = slot.get(name, default)
            if value is None and default is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise TemplateActionError(
                    f"Slot field {name} must be a non-negative integer",
                    reason="slot",
                )
    return slots


def _create_slots(template, slots):
    for slot_data in slots:
        TemplateSlot.objects.create(
            template=template,
            field=slot_data.get("field", 1),
            slot_order=slot_data.get("slot_order", 1),
            stage=slot_data.get("stage", ""),
            stage_type=slot_data.get("stage_type", "STANDARD"),
            standing=slot_data.get("standing", ""),
            home_group=slot_data.get("home_group"),
            home_team=slot_data.get("home_team"),
            home_reference=slot_data.get("home_reference", ""),
            away_group=slot_data.get("away_group"),
            away_team=slot_data.get("away_team"),
            away_reference=slot_data.get("away_reference", ""),
            official_group=slot_data.get("official_group"),
            official_team=slot_data.get("official_team"),
            official_reference=slot_data.get("official_reference", ""),
            break_after=slot_data.get("break_after", 0),
        )


def template_usage(template: ScheduleTemplate):
    """``(applications_count, recent_applications)`` for the usage action."""
    applications = TemplateApplication.objects.filter(template=template).select_related(
        "template", "gameday", "applied_by"
    )
    applications_count = applications.count()
    return applications_count, applications.order_by("-applied_at")[:10]


__all__ = [
    "TemplateActionError",
    "apply_template",
    "clone_template",
    "preview_slots",
    "save_template_from_designer",
    "template_usage",
    "validate_template",
]
