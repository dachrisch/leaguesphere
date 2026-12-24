"""The scorecard write path and the feed it feeds.

``POST /api/game/<id>/events``
    The app can move from ``POST /api/gamelog/<id>`` to this endpoint without a
    protocol change (the legacy body is accepted and translated), and a client
    that already speaks envelopes posts them directly. Either way one request
    is one submission: appended, projected into ``TeamLog`` and ``GameState``,
    and answered with the resulting state and cursor -- in one transaction.

``GET /api/game/<id>/feed?after=<seq>``
    ``{state, events, cursor}`` for a poller. ``ETag`` is the cursor for an
    event-sourced game (and a row-derived validator for a legacy one), so an
    unchanged feed round-trips to ``304``. A flagged projection answers
    ``409 {"detail", "needs_reconciliation": true}`` and never a score. The
    read contract lives in ``gameevents/service/feed.py``.

Write responses:

- ``201 {state, cursor}`` -- applied;
- ``200 {state, cursor}`` -- this ``client_id`` was already applied, nothing
  written (checked before the finished-game guard and the device lock: a
  replay must never be pinned);
- ``409 {"expected_next": N}`` -- the supplied ``seq`` values are not the
  store's next ones;
- ``409 {"detail": ...}`` -- the game is finished, or another device holds it,
  or the old app owns it (live v1 rows and no v2 event, see
  ``v1_owned_response``);
- ``400`` -- invalid/unknown envelope or legacy event name, nothing stored.

Scope note: this endpoint projects into ``TeamLog``, ``GameState`` **and**
``Gameresult``. The result table is not re-derived here -- the projected rows
are inserted through ``GameService.write_projected_gamelog``, i.e. the same
half-score diff the legacy writer applies -- so a canonical submission leaves
``Gameresult`` exactly where ``POST /api/gamelog`` would, and the liveticker's
live list, the league table and the finalisation keep working.

Write guards: the two refusals of the scorecard's write surface are **the
gamelog view's, delegated, never reimplemented here** --
``device_lock_response`` (``GameSetup.device_id`` + ``X-Scorecard-Device``)
and ``finished_game_response`` ("beendet") from ``gamedays.api.write_guards``. Both are called in the same order
as in ``POST /api/gamelog``: replay first, then finished, then lock. Keep them
delegated: one lock and one refusal message for both write paths, so a stale
tab is refused the same way whichever endpoint it hits.
"""

from gamedays.service.draft_visibility import hide_drafts
from dataclasses import replace
from http import HTTPStatus
import logging
import uuid

from django.db import transaction
from django.http import HttpResponseNotModified
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticatedOrReadOnly
from rest_framework.response import Response
from rest_framework.views import APIView

from core.authz.drf import CanPermission
from gamedays.api import write_guards
from gameevents.api.serializers import parse_event_request
from gameevents.models import GameEvent
from gameevents.service.append import (
    SequenceConflict,
    append_submission,
    project_game,
    side_for_team,
)
from gameevents.service.feed import (
    ProjectionUnavailable,
    etag_matches,
    get_feed,
    legacy_state,
    state_body,
)
from gameevents.service.legacy import from_legacy_entries
from gameevents.service.projector import (
    GameEventValue,
    GameStateValue,
    InvalidEnvelope,
    invalid_envelope_detail,
)
from gamedays.models import GameLogSubmission, Gameinfo, Team, TeamLog
from gamedays.service.game_service import GameService
from gamedays.service.gameday_settings import GAME_END, GAME_START, SECOND_HALF_START
from gamedays.service.jersey_validation import (
    JerseySelectionRefused,
    event_claims,
    refusal_detail,
    validate_jerseys,
)

logger = logging.getLogger(__name__)

# Lifecycle markers ``GameService`` writes for either app (game start, second
# half, end): not plays, so they never make a game the old app's.
_LIFECYCLE_MARKERS = (GAME_START, SECOND_HALF_START, GAME_END)


def offline_claim(values, claimed, user):
    """Record who a device says queued an entry, without trusting it.

    ``author`` stays ``request.user``: the sender is the one provable actor, so
    a client can never attribute a write to someone else. When the device's
    claim names a different user, it travels in the event payload as
    ``offline_recorded_by`` together with the verified sender, and a reader can
    show it as a claim ("erfasst von X, gesendet von Y"). A claim that matches
    the sender adds nothing, and any claim a client smuggled into the envelope
    payload is removed first.
    """

    sender = (
        user.get_username()
        if user is not None and getattr(user, "is_authenticated", False)
        else ""
    )
    cleaned = [
        replace(
            value,
            payload={
                key: entry
                for key, entry in (value.payload or {}).items()
                if key not in ("offline_recorded_by", "offline_sent_by")
            },
        )
        for value in values
    ]
    if not claimed or claimed == sender:
        return cleaned
    return [
        replace(
            value,
            payload={
                **(value.payload or {}),
                "offline_recorded_by": claimed,
                "offline_sent_by": sender,
            },
        )
        for value in cleaned
    ]


def device_lock_response(request, game_id, data=None):
    """The gamelog view's device lock, reused -- never a second lock.

    The lock (``GameSetup.device_id`` + ``X-Scorecard-Device``) belongs to the
    scorecard's write surface; this endpoint is its second caller. Resolved
    through the module at call time so both endpoints always share one lock.
    It also runs the view's one ``game.score`` decision (R3-4).
    """
    return write_guards.device_lock_response(request, game_id, data)


def finished_game_response(game):
    """The gamelog view's finished-game refusal, reused -- never a second one.

    A finished game ("beendet") is the final word on both write paths: the
    legacy view refuses the append, so the canonical endpoint must too, or the
    same client would get a 409 there and a silent extra row here.
    """
    return write_guards.finished_game_response(game)


def _response(state: GameStateValue, status: int) -> Response:
    return Response(
        {"state": state_body(state), "cursor": state.last_seq},
        status=status,
    )


@extend_schema(responses=OpenApiTypes.OBJECT)
class GameFeedAPIView(APIView):
    """``GET /api/game/<id>/feed?after=<seq>`` -- the poller's read model.

    Read-only and public like the other game read endpoints (the project's
    default ``IsAuthenticatedOrReadOnly``); writing the feed is the append
    endpoint's job.
    """

    def get(self, request, game_id):
        try:
            # R0-3 (D29): a draft gameday's games are not public.
            game = hide_drafts(Gameinfo.objects.all(), request.user, "gameday__").get(
                pk=game_id
            )
        except Gameinfo.DoesNotExist:
            raise NotFound(detail=_("gameevents.api.game_not_found") % {"id": game_id})

        after = self._after(request)
        if after is None:
            return Response(
                {"detail": _("gameevents.api.after_non_negative")},
                status=HTTPStatus.BAD_REQUEST,
            )

        try:
            feed = get_feed(game, after)
        except ProjectionUnavailable as error:
            # A flagged projection is not a game state. Say so explicitly:
            # a consumer must not show a score it cannot trust.
            return Response(
                {
                    "detail": str(error),
                    "needs_reconciliation": True,
                },
                status=HTTPStatus.CONFLICT,
            )

        if etag_matches(request.headers.get("If-None-Match"), feed.etag):
            not_modified = HttpResponseNotModified()
            not_modified["ETag"] = feed.etag
            return not_modified

        response = Response(
            {
                "state": state_body(feed.state),
                "events": feed.events,
                "cursor": feed.cursor,
            }
        )
        response["ETag"] = feed.etag
        # The body is cheap but always conditional: a proxy may store it, it
        # must revalidate with the ETag before serving it again.
        response["Cache-Control"] = "no-cache"
        return response

    @staticmethod
    def _after(request):
        """``after`` as a non-negative int, or ``None`` for a 400."""

        raw = request.query_params.get("after")
        if raw in (None, ""):
            return 0
        try:
            after = int(raw)
        except (TypeError, ValueError):
            return None
        return after if after >= 0 else None


def _v1_submission_applied(game, client_id) -> bool:
    """A v1 submission id claimed on this game, if the id is a UUID.

    ``GameLogSubmission.client_id`` is a UUID column while an envelope's
    ``client_id`` is freer text; a non-UUID cannot possibly match a v1 row
    and must not turn into a database error on the canonical path.
    """

    try:
        uuid.UUID(client_id)
    except (AttributeError, TypeError, ValueError):
        return False
    return GameLogSubmission.objects.filter(gameinfo=game, client_id=client_id).exists()


V1_OWNED_DETAIL = gettext_lazy("gameevents.api.v1_owned")


def v1_owned_response(game):
    """Refuse a canonical write to a game the old app owns.

    One owner per game (ADR-0026): the first write decides. Without the shadow
    a v1 play has no event, so a game started on the old app and continued
    here would get a ``GameState`` that replays the v2 events only and silently
    misses the old-app plays -- and ``check_game_projection`` cannot see it,
    because it compares the state with a replay of the same events. The
    reverse direction (a v1 write to a v2-owned game) is already a 409; this
    is its mirror. Such a game is finished on the old app, which keeps writing
    rows for it. Replays were answered before this check, so a retried v1
    submission is still a 200. Rows that are all deleted do not own a game:
    there is no play left for the state to miss, and neither do the
    lifecycle markers (``Spiel gestartet`` ...) that starting a game writes
    for the v2 app too.
    """

    if GameEvent.objects.filter(game=game, source=GameEvent.Source.V2).exists():
        return None
    plays = TeamLog.objects.filter(gameinfo=game, isDeleted=False).exclude(
        event__in=_LIFECYCLE_MARKERS
    )
    if not plays.exists():
        return None
    # scorecard_v2 shows a rejected op's detail to the scorer, in German.
    return Response(
        {"detail": V1_OWNED_DETAIL},
        status=HTTPStatus.CONFLICT,
    )


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
class GameEventsAPIView(APIView):
    """``POST /api/game/<id>/events``: written under ``game.score`` (R3-4).

    The decision runs on the game inside ``device_lock_response``, after the
    replay answers (a replay writes nothing) and the finished-game refusal,
    in the order the gamelog view uses. A Moodle-only referee's events store
    ``official`` instead of ``author``.
    """

    authentication_classes = write_guards.GAME_WRITE_AUTHENTICATION
    permission_classes = [
        CanPermission("game.score", per_object=True, legacy=IsAuthenticatedOrReadOnly)
    ]

    def post(self, request, game_id):
        try:
            game = Gameinfo.objects.get(pk=game_id)
        except Gameinfo.DoesNotExist:
            raise NotFound(detail=_("gameevents.api.game_not_found") % {"id": game_id})

        try:
            parsed = parse_event_request(request.data)
        except InvalidEnvelope as error:
            # The message is internal and stays in the log; the client gets a
            # fixed detail chosen by the stable reason (CodeQL
            # py/stack-trace-exposure).
            logger.warning(
                "Event submission for game %s could not be parsed: %s", game_id, error
            )
            return Response(
                {"detail": invalid_envelope_detail(error.reason)},
                status=HTTPStatus.BAD_REQUEST,
            )
        if parsed.game_id is not None and parsed.game_id != game.pk:
            return Response(
                {"detail": _("gameevents.api.game_id_mismatch")},
                status=HTTPStatus.BAD_REQUEST,
            )

        if GameEvent.objects.filter(game=game, client_id=parsed.client_id).exists():
            return _response(project_game(game).state, HTTPStatus.OK)
        # The v1 endpoint claims the same outbox id in GameLogSubmission.
        # After the shadow removal there is no event to find, so without this
        # check a retry that switches endpoints writes the play a second time.
        # Answer with the row-derived state the v1 log would show.
        if _v1_submission_applied(game, parsed.client_id):
            return _response(legacy_state(game), HTTPStatus.OK)
        owned = v1_owned_response(game)
        if owned is not None:
            return owned

        with transaction.atomic():
            # The game row lock first, as ``append_submission`` takes it: a
            # finalize that commits meanwhile is seen here, not after the write.
            locked = Gameinfo.objects.select_for_update().get(pk=game.pk)
            return self._write(request, game, locked, parsed)

    def _write(self, request, game, locked, parsed):
        """The write, under the game row lock the caller holds."""
        # The same two refusals as ``POST /api/gamelog/``, in the same order:
        # a finished game is the final word (replays are answered above), and
        # a device that does not hold the game may not write to it.
        finished = finished_game_response(locked)
        if finished is not None:
            return finished

        conflict = device_lock_response(request, game.pk, request.data)
        if conflict is not None:
            return conflict

        try:
            with write_guards.audited_game_write(request):
                values = self._values(game, parsed)
                values = offline_claim(values, parsed.offline_recorded_by, request.user)
                # #3199: a confirmed passcheck is authoritative for the
                # jerseys an event names (the client's check is a courtesy).
                validate_jerseys(game, event_claims(game, values))
                outcome = append_submission(
                    game,
                    values,
                    client_id=parsed.client_id,
                    source=GameEvent.Source.V2,
                    write_rows=True,
                    author=write_guards.recorder(request),
                )
                if outcome.applied:  # pragma: no branch -- replay answered above
                    write_guards.record_game_write(request)
        except SequenceConflict as error:
            return Response(
                {"expected_next": error.expected_next},
                status=HTTPStatus.CONFLICT,
            )
        except InvalidEnvelope as error:
            logger.exception("Append of game %s rejected", game.pk)
            return Response(
                {"detail": invalid_envelope_detail(error.reason)},
                status=HTTPStatus.BAD_REQUEST,
            )
        except JerseySelectionRefused as error:
            logger.exception("Jersey selection of game %s refused", game.pk)
            return Response(
                {"detail": refusal_detail(error)}, status=HTTPStatus.BAD_REQUEST
            )
        except Team.DoesNotExist:
            # "Team matching query does not exist: 4" names the ORM object
            # and the id; the client only needs to know the team is unknown
            # (CWE-209).
            raise NotFound(detail=_("gameevents.api.team_not_found"))

        return _response(
            outcome.state,
            HTTPStatus.CREATED if outcome.applied else HTTPStatus.OK,
        )

    @staticmethod
    def _values(game, parsed) -> list[GameEventValue]:
        if parsed.mode == "envelope":
            return [
                GameEventValue(
                    type=event["type"],
                    code=event.get("code") or "",
                    side=event.get("side") or None,
                    player=event.get("player"),
                    period=event.get("period", 1),
                    payload=event.get("payload") or {},
                    seq=event.get("seq"),
                    client_id=parsed.client_id,
                )
                for event in parsed.events
            ]

        team = GameService._resolve_team(parsed.team)
        return from_legacy_entries(
            parsed.entries,
            side=side_for_team(game, team),
            half=parsed.half,
            client_id=parsed.client_id,
        )
