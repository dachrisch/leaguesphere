"""Write guards shared by every endpoint that writes a game's log.

Public API of ``gamedays`` for its write surface: ``POST /api/gamelog`` and the
other scorecard writes in this package, and the canonical event endpoint in
``gameevents`` (``POST /api/game/<id>/events``). One lock, one finished-game
refusal and one payload check for both paths, so a stale tab is refused the
same way whichever endpoint it hits. Callers outside ``gamedays`` import from
here, never from the view modules (architecture scan 2026-11-28, B2).
"""

from http import HTTPStatus

from collections.abc import Mapping
from contextlib import contextmanager

from django.db import transaction
from django.utils.functional import SimpleLazyObject
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from knox.auth import TokenAuthentication
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from core.authz import audit_write, write_audit_applies
from core.authz.drf import CanPermission, OfficialAuthentication
from gameevents.constants import MAX_CHALLENGE_TEXT
from gameevents.service.vocabulary import CHALLENGE
from gamedays.models import Gameinfo
from gamedays.permissions import authz_actor
from gamedays.service.device_lock import stored_device
from gamedays.service.recorder import ActingOfficial

# Every game-write view: a Knox token, a Django session, or a Moodle-only
# referee's session (R3-4, D16; ``OfficialAuthentication`` enforces CSRF).
GAME_WRITE_AUTHENTICATION = (
    TokenAuthentication,
    SessionAuthentication,
    OfficialAuthentication,
)

DEVICE_LOCK_DETAIL = gettext_lazy("gamedays.api.device_lock")
GAME_FINISHED_DETAIL = gettext_lazy("gamedays.api.game_finished")


def finished_game_response(game) -> Response | None:
    """409 once a game is `beendet`, ``None`` while it is still open.

    A finished game is the final word: the old app navigates away from the
    scorecard after the result, and v2 must not append to (or undo) a log the
    result already covers. Clients replay their queue, so this is the guard
    that a stale tab or a late flush runs into — not a silent extra row.
    """
    if str(getattr(game, "status", "") or "").strip().lower() == "beendet":
        return Response(
            {"detail": GAME_FINISHED_DETAIL},
            status=HTTPStatus.CONFLICT,
        )
    return None


def device_conflict(stored: str, incoming: str):
    """409 when ``incoming`` may not write, ``None`` when it may.

    An empty ``incoming`` is the old app (it sends no device at all) and is
    always allowed; the first non-empty id wins and only staff can release it.
    """
    if incoming and stored and incoming != stored:
        return Response(
            {"detail": DEVICE_LOCK_DETAIL, "device_id": stored},
            status=HTTPStatus.CONFLICT,
        )
    return None


def require_json_object(data) -> None:
    """400 for a JSON list or scalar where the endpoint reads named fields."""
    if not isinstance(data, Mapping):
        raise ValidationError({"detail": _("gamedays.api.body_must_be_object")})


def require_playing_team(team, home, away) -> None:
    """400 unless ``team`` is the id or name of one side of the game.

    A side is ``None`` while a bracket game waits for its teams.
    """
    sides = [side for side in (home, away) if side is not None]
    valid = {value for side in sides for value in (str(side.pk), side.name)}
    if not isinstance(team, str) or team not in valid:
        names = [side.name if side is not None else "-" for side in (home, away)]
        raise ValidationError(
            {
                "team": _("gamedays.api.team_must_be_one_of")
                % {"home": names[0], "away": names[1]}
            }
        )


def require_sequence(value) -> int:
    """The log entry's sequence number, or a 400."""
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValidationError({"sequence": _("gamedays.api.sequence_integer")})


def requested_device(request: Request, data) -> str:
    """The device a write claims: the header first, then the body.

    The v2 client sends both (`X-Scorecard-Device` on every request and
    ``device_id`` in the setup payload); the old app sends neither.
    """
    device = request.headers.get("X-Scorecard-Device") or data.get("device_id")
    return str(device).strip() if device else ""


def device_lock_response(request: Request, game, data=None):
    """403 or 409 when the calling device may not write this game, else ``None``.

    Every write to a game goes through this: a stale second tab must not be
    able to undo, start the second half, set possession or finalize a game
    that another device holds. A missing device id is still allowed (old app).
    It first asks whether the actor may write the game at all
    (``authorize_game_write``, raising the view's 401/403), so every game
    write passes the view's one ``game.score`` decision here. ``game`` is a
    ``Gameinfo`` (with its gameday selected) or a game id.
    """
    authorize_game_write(request, game)
    require_json_object(request.data)
    return device_conflict(
        stored_device(getattr(game, "pk", game)),
        requested_device(request, request.data if data is None else data),
    )


def game_object(game):
    """``game`` as the object a game decision is asked on.

    A ``Gameinfo`` is used as it is (pass it with its gameday selected). A game
    id is loaded lazily, with its gameday: with ``scoring`` *off* everywhere the
    rollout lookup never reads the object, so *off* costs no query for it.
    """
    if isinstance(game, Gameinfo):
        return game
    pk = game
    return SimpleLazyObject(
        lambda: Gameinfo.objects.select_related("gameday").get(pk=pk)
    )


def authorize_game_write(request: Request, game) -> None:
    """Raise the view's refusal unless the actor may write this game (R3-4).

    The view is the one handling ``request`` (DRF puts it in the request's
    parser context); a request without one fails closed. The view declares ``CanPermission("game.score", per_object=True,
    legacy=...)``; this runs its object check, the one ``decide()`` of the
    write (R2-5's shadow counts it once). *Off* and *shadow* answer with the
    view's legacy class, which allows every signed-in user as today; *on* asks
    the kernel: the officiating team, the teams playing that gameday (D46),
    signed-up referees (D30) and the league admin, a finished game only the
    league admin (D46). The refusal is a 401 for the anonymous and the shared
    ``REFUSED_DETAIL`` 403 for everyone else (R1-1).
    """
    view = (getattr(request, "parser_context", None) or {}).get("view")
    if view is None:
        raise RuntimeError("a game write is authorized inside its view only")
    game = game_object(game)
    view.check_object_permissions(request, game)
    action = next(
        perm.action
        for perm in view.get_permissions()
        if isinstance(perm, CanPermission)
    )
    actor = authz_actor(request)
    try:
        auditable = write_audit_applies(actor, action, game)
    except Gameinfo.DoesNotExist:
        # a lazy game id with no game: ``decide()`` answered *off* for it, and
        # the view's own lookup answers 404; there is no write to audit
        return
    if auditable:
        request._game_write_audit = (actor, action, game)


@contextmanager
def audited_game_write(request: Request):
    """``with audited_game_write(request):`` around a game write that has no
    transaction of its own; inside, ``record_game_write(request)`` after the
    write succeeded (D5).

    The write and its audit row commit together. A transaction is opened only
    when ``authorize_game_write`` found the write auditable (a system admin
    writing in a league whose ``scoring`` is on), so while the area is off the
    write runs exactly as before.
    """
    if getattr(request, "_game_write_audit", None) is None:
        yield
        return
    with transaction.atomic():
        yield


def record_game_write(request: Request) -> None:
    """Hand an allowed, completed game write to the write audit (D5, R48).

    Call it inside the write's transaction, after the write. Nothing happens
    unless ``authorize_game_write`` found the write auditable.
    """
    pending = getattr(request, "_game_write_audit", None)
    if pending is not None:
        audit_write(*pending)


def recorder(request: Request):
    """Who a scoring write records as its author.

    The signed-in user, exactly as before; a Moodle-only referee (no Django
    user, D16) as an ``ActingOfficial``, which the writers store as
    ``official=<id>, author=None`` (``gamedays.service.recorder``).
    """
    if request.user is not None and request.user.is_authenticated:
        return request.user
    official_id = authz_actor(request).official_id
    if official_id is not None:
        return ActingOfficial(official_id)
    return request.user


def validate_gamelog_payload(data):
    """Reject malformed gamelog write payloads with a 400 instead of a 500.

    The scorecard posts ``event`` as a list of ``{name, player?, input?}``
    objects and ``half`` as ``1``/``2``. Anything else (e.g. a bare-string
    event that ``GameLogCreator`` would iterate char-by-char, or a half that
    cannot be stored) is client error, not server failure (#1980 F1).
    """
    require_json_object(data)
    event = data.get("event")
    half = data.get("half")
    if not isinstance(event, list) or not event:
        raise ValidationError({"event": _("gamedays.api.events_non_empty_list")})
    for entry in event:
        if not isinstance(entry, dict):
            raise ValidationError({"event": _("gamedays.api.event_entry_object")})
        name = entry.get("name")
        if not isinstance(name, str) or not name:
            raise ValidationError({"event": _("gamedays.api.event_entry_name")})
        if name == CHALLENGE:
            text = entry.get("input")
            if isinstance(text, str) and len(text) > MAX_CHALLENGE_TEXT:
                raise ValidationError(
                    {
                        "event": _("gamedays.api.challenge_text_max_length")
                        % {"max": MAX_CHALLENGE_TEXT}
                    }
                )
    if half not in (1, 2):
        raise ValidationError({"half": _("gamedays.api.half_invalid")})
