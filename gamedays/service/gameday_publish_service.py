"""Publication lifecycle of a gameday and its designer state.

The ViewSet actions and the legacy publish API view are thin adapters over the
functions here. They stay separate because the two endpoints differ in two
deliberate ways (see ``publish_gameday``): the ViewSet action refuses a
re-publish over entered results and mirrors the schedule onto the designer
canvas, the legacy endpoint does neither.
"""

from django.utils import timezone
from django.utils.translation import gettext as _

from gamedays.models import Gameday, GamedayDesignerState
from gamedays.service import designer_hooks


class PublishError(Exception):
    """A publish request the view turns into an error response."""

    def __init__(self, detail, *, issues=None):
        super().__init__(detail)
        self.detail = detail
        self.issues = issues


class PublishRejected(PublishError):
    """400: wrong state, or an invalid progression."""


class PublishConflict(PublishError):
    """409: a re-publish would destroy entered results."""


class DesignerStateLocked(Exception):
    """403: the canvas can only be edited while the gameday is in draft."""


class AlreadyMigrated(Exception):
    """400: the gameday already has a designer state row."""


def publish_gameday(gameday, *, sync_canvas, forbid_entered_results):
    """Publish ``gameday`` and return it.

    ``forbid_entered_results`` and ``sync_canvas`` encode the two endpoint
    differences: the ViewSet action passes both ``True``, the legacy
    ``GamedayPublishAPIView`` passes both ``False``.
    """
    if gameday.status != Gameday.STATUS_DRAFT:
        raise PublishRejected(_("gamedays.publish.already_published"))

    if forbid_entered_results and gameday.has_entered_results():
        raise PublishConflict(_("gamedays.publish.conflict_entered_results"))

    issues = designer_hooks.validate_canvas_progression(gameday)
    if issues:
        raise PublishRejected(
            _("gamedays.publish.invalid_progression"),
            issues=[
                {
                    "code": issue.code,
                    "message": issue.message,
                    "node_ids": issue.node_ids,
                }
                for issue in issues
            ],
        )

    gameday.status = Gameday.STATUS_PUBLISHED
    gameday.published_at = timezone.now()
    gameday.save()

    if sync_canvas:
        designer_hooks.publish_canvas(gameday)

    return gameday


def is_canvas(state_data) -> bool:
    """Whether ``state_data`` has the shape every reader of the canvas expects."""
    return isinstance(state_data, dict) and all(
        isinstance(state_data.get(key) or [], list)
        and all(isinstance(entry, dict) for entry in state_data.get(key) or [])
        for key in ("nodes", "edges")
    )


def has_canvas(gameday) -> bool:
    """Whether the gameday has a drawn designer canvas (an empty row is none)."""
    state = getattr(gameday, "designer_state", None)
    return state is not None and state.has_canvas


def designer_state_payload(gameday) -> dict:
    """The GET payload of the ``designer-state`` action."""
    if gameday.status == Gameday.STATUS_DRAFT:
        # a new draft is listed in the designer dashboard from its first opening
        state, _created = GamedayDesignerState.objects.get_or_create(gameday=gameday)
    else:
        # a published gameday is a public read: it must not write
        state = GamedayDesignerState.objects.filter(gameday=gameday).first()
    state_data = dict(state.state_data) if state and state.state_data else {}
    metadata = state_data.get("metadata")
    has_results = gameday.has_entered_results()
    if isinstance(metadata, dict):
        state_data["metadata"] = {
            **metadata,
            "status": gameday.status,
            "has_results": has_results,
        }
    else:
        state_data["metadata"] = {
            "name": gameday.name,
            "date": str(gameday.date) if gameday.date else "",
            "start": str(gameday.start) if gameday.start else "",
            "address": gameday.address or "",
            "season": gameday.season_id,
            "league": gameday.league_id,
            "status": gameday.status,
            "has_results": has_results,
        }
    return state_data


def save_designer_state(gameday, state_data, user) -> dict:
    """The PUT branch of the ``designer-state`` action, returning the state.

    Once a gameday leaves draft, its designer canvas is a projection of the
    published schedule and must not be overwritten wholesale by a stale
    client. The only post-publish writes are the server-side node sync on a
    game result and the one-time migration of a legacy gameday that has no
    canvas yet (see ``build_migration_plan``, which uses the same guard) -- so allow the PUT only while draft or when creating the very
    first state row.
    """
    if gameday.status != Gameday.STATUS_DRAFT and has_canvas(gameday):
        raise DesignerStateLocked(
            "Designer state can only be edited while the gameday " "is in draft status."
        )

    state, created = GamedayDesignerState.objects.get_or_create(gameday=gameday)
    state.state_data = state_data
    state.last_modified_by = user
    state.save()

    metadata = state.state_data.get("metadata", {})
    update_fields = []
    for field in ("name", "date", "start", "address"):
        value = metadata.get(field)
        if value is not None and value != "" and getattr(gameday, field) != value:
            setattr(gameday, field, value)
            update_fields.append(field)
    # league/season are FKs: read/write the *_id attname directly so we
    # compare and assign raw pks without loading the related objects.
    # 0 is the designer's not-yet-loaded placeholder, not a real pk --
    # skip it rather than pointing the gameday at a nonexistent row.
    for field, attname in (("season", "season_id"), ("league", "league_id")):
        value = metadata.get(field)
        if value and getattr(gameday, attname) != value:
            setattr(gameday, attname, value)
            update_fields.append(attname)
    if update_fields:
        gameday.save(update_fields=update_fields)

    return state.state_data


def build_migration_plan(gameday) -> dict:
    """The ``migration-plan`` payload for a not-yet-migrated gameday.

    ``has_canvas`` (not the designer-state GET branch) so merely checking does
    not ``get_or_create`` a blank ``GamedayDesignerState`` row.
    """
    if has_canvas(gameday):
        raise AlreadyMigrated(
            "This gameday already has a Designer state; it has already been "
            "migrated."
        )

    from gamedays.service.gameday_migration_service import GamedayMigrationService

    return GamedayMigrationService(gameday).build_plan()
