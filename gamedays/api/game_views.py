import json
import logging
from collections import OrderedDict
from http import HTTPStatus

from django.db import transaction
from django.db.models import Case, F, Value, When
from django.utils.functional import SimpleLazyObject
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.shortcuts import get_object_or_404

from gamedays.service.draft_visibility import (
    ActorDependentMixin,
    hide_drafts,
    raise_if_game_hidden,
    raise_if_gameday_hidden,
)
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.generics import RetrieveUpdateAPIView
from rest_framework.permissions import IsAuthenticated, IsAuthenticatedOrReadOnly
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from gameevents.models import GameEvent
from gameevents.service.legacy import from_legacy_entries
from gameevents.service.log_payload import (
    event_payloads_for_rows,
    event_seqs_for_rows,
)
from gameevents.service.projector import InvalidEnvelope, invalid_envelope_detail
from gameevents.service.result import NegativeResult
from gameevents.service.undo import record_legacy_undo
from core.authz import decide
from core.authz.drf import CanPermission
from gamedays.api.read_guards import AuthenticatedOrScorecardOfficial
from gamedays.api.write_guards import (
    GAME_FINISHED_DETAIL,
    GAME_WRITE_AUTHENTICATION,
    audited_game_write,
    authorize_game_write,
    device_conflict,
    device_lock_response,
    finished_game_response,
    game_object,
    record_game_write,
    recorder,
    requested_device,
    validate_gamelog_payload,
)
from gamedays.permissions import authz_actor
from gamedays.service.recorder import ActingOfficial
from gamedays.api.serializers import (
    GamedaySerializer,
    GameSetupSerializer,
    GameLogSerializer,
)
from gamedays.models import (
    Team,
    Gameinfo,
    GameSetup,
    Gameresult,
    TeamLog,
)
from gamedays.service.game_service import GameService
from gamedays.service.gamelog import gameday_ref_now, serialize_events
from gamedays.service.wrapper.gameinfo_wrapper import IllegalGameTransition
from gamedays.service.gameday_service import EmptyGamedayService, GamedayService
from gamedays.service.model_helper import GameresultHelper, TeamLogHelper
from gamedays.service.score_service import (
    GameFinished,
    ScoreInputError,
    set_cumulative_score,
)
from gamedays.service import passcheck_hooks, roster_hooks
from gamedays.service import jersey_validation
from gamedays.service.fan_display import resolve_fan_displays
from gamedays.service.fan_display_games import annotate_games_fan_display

logger = logging.getLogger(__name__)

# Phase 3 Layer 4: device-lock/finalize/config orchestration lives in its own
# module; re-exported so ``api/urls.py`` and internal callers stay unchanged.
from .game_device_views import (  # noqa: F401
    _client_id,
    _submission_already_applied,
    GameHalftimeAPIView,
    GameFinalizeUpdateView,
    GameDeviceLockAPIView,
    ConfigPenalties,
    ConfigRules,
)

# The row columns the gamelog JSON has always carried: ``official`` (R3-4) is
# stored, not published.
TEAMLOG_JSON_FIELDS = tuple(
    field.attname for field in TeamLog._meta.concrete_fields if field.name != "official"
)


@extend_schema(request=OpenApiTypes.OBJECT, responses=GameLogSerializer)
class GameLogAPIView(ActorDependentMixin, APIView):
    """A game's log: read by anyone, written and undone under ``game.score``."""

    authentication_classes = GAME_WRITE_AUTHENTICATION
    # reads stay public (the legacy class answers them); writes are decided on
    # the game by the object check in ``device_lock_response`` (R3-4)
    permission_classes = [
        CanPermission("game.score", per_object=True, legacy=IsAuthenticatedOrReadOnly)
    ]

    def get(self, request: Request, *args, **kwargs):
        game_id = kwargs.get("id")
        raise_if_game_hidden(authz_actor(request), game_id)
        if request.query_params.get("other") is not None:
            try:
                gamelog = GameService(game_id).get_gamelog()
                return Response(
                    json.loads(gamelog.as_json(), object_pairs_hook=OrderedDict)
                )
            except Gameinfo.DoesNotExist:
                raise NotFound(
                    detail=_("gamedays.api.game_not_found") % {"id": game_id}
                )
        gamelog = (
            Gameinfo.objects.filter(id=game_id)
            .annotate(
                home_id=GameresultHelper.get_gameresult_team_subquery(
                    is_home=True, team_column="id"
                ),
                home=GameresultHelper.get_gameresult_team_subquery(
                    is_home=True, team_column="name"
                ),
                away_id=GameresultHelper.get_gameresult_team_subquery(
                    is_home=False, team_column="id"
                ),
                away=GameresultHelper.get_gameresult_team_subquery(
                    is_home=False, team_column="name"
                ),
                score_home_overall=GameresultHelper.get_gameresult_score(
                    True, True, True
                ),
                score_home_fh=GameresultHelper.get_gameresult_score(True, is_fh=True),
                score_home_sh=GameresultHelper.get_gameresult_score(True, is_sh=True),
                score_away_overall=GameresultHelper.get_gameresult_score(
                    False, True, True
                ),
                score_away_fh=GameresultHelper.get_gameresult_score(False, is_fh=True),
                score_away_sh=GameresultHelper.get_gameresult_score(False, is_sh=True),
                gameday_date=F("gameday__date"),
                inPossession=F("in_possession"),
            )
            .values(
                *GameLogSerializer.ALL_FIELD_VALUES,
                "home_id",
                "away_id",
                GameLogSerializer.GAMEDAY_DATE,
            )
        )
        if not gamelog.exists():
            raise NotFound(detail=_("gamedays.api.game_not_found") % {"id": game_id})
        gamelog = list(gamelog)[0]
        if not gamelog.get(GameLogSerializer.IN_POSSESSION):
            # A blank stored value means "no possession", not "the empty team".
            gamelog[GameLogSerializer.IN_POSSESSION] = None
        rows = list(TeamLog.objects.filter(gameinfo_id=game_id))
        gamelog.update(
            {
                GameLogSerializer.EVENTS: serialize_events(
                    rows,
                    {
                        gamelog.get("home_id"): gamelog.get(
                            GameLogSerializer.HOME_TEAM
                        ),
                        gamelog.get("away_id"): gamelog.get(
                            GameLogSerializer.AWAY_TEAM
                        ),
                    },
                    gameday_ref_now(gamelog.get(GameLogSerializer.GAMEDAY_DATE)),
                    event_seqs_for_rows(rows, game_id),
                    payload_by_row=event_payloads_for_rows(rows, game_id),
                )
            }
        )
        gamelog.update(
            {
                GameLogSerializer.TEAMLOG_HOME: list(
                    TeamLog.objects.filter(gameinfo=game_id, team=gamelog["home_id"])
                    .exclude(event__in=TeamLogHelper.EXCLUDED_EVENTS)
                    .order_by("-sequence")
                    .values(*TEAMLOG_JSON_FIELDS)
                )
            }
        )
        gamelog.update(
            {
                GameLogSerializer.TEAMLOG_AWAY: list(
                    TeamLog.objects.filter(gameinfo=game_id, team=gamelog["away_id"])
                    .exclude(event__in=TeamLogHelper.EXCLUDED_EVENTS)
                    .order_by("-sequence")
                    .values(*TEAMLOG_JSON_FIELDS)
                )
            }
        )
        return Response(GameLogSerializer(instance=gamelog).data)

    def post(self, request, *args, **kwargs):
        try:
            data = request.data
            validate_gamelog_payload(data)
            client_id = _client_id(data.get("client_id"))
            with transaction.atomic():
                # Rows and events are one unit. Locking the game row before the
                # write serialises this endpoint with the canonical endpoint's
                # sequence allocation; GameLogCreator re-locks the same row
                # inside the write (a no-op in this transaction), so every
                # write here holds Gameinfo before Gameresult.
                game = Gameinfo.objects.select_for_update().get(pk=data.get("gameId"))
                game_service = GameService(game.pk)
                if _submission_already_applied(game, client_id):
                    # Already applied (and its rows committed -- the claim shares
                    # the write's transaction). Answer with the current log and
                    # write nothing. This has to be checked BEFORE the device
                    # lock: after a staff release plus a handover the replay comes
                    # from a device that no longer holds the lock, and a 409 would
                    # pin the op in the outbox forever, blocking the finalize.
                    return Response(
                        json.loads(
                            game_service.get_gamelog().as_json(),
                            object_pairs_hook=OrderedDict,
                        ),
                        status=HTTPStatus.OK,
                    )
                # Without the shadow, a v2-owned game's GameState would not
                # see a v1 play. Refuse it instead of silently diverging;
                # replays were answered above, so this only affects new writes.
                if GameEvent.objects.filter(
                    game=game, source=GameEvent.Source.V2
                ).exists():
                    return Response(
                        {"detail": _("gamedays.api.game_is_event_sourced")},
                        status=HTTPStatus.CONFLICT,
                    )
                finished = finished_game_response(game)
                if finished is not None:
                    return finished
                conflict = device_lock_response(request, game, data)
                if conflict is not None:
                    return conflict
                # #3199: the passcheck selection is authoritative for the
                # jerseys a submission names, on this path too (the old
                # scorecard has no roster picker; checked games are scored
                # with v2).
                jersey_validation.validate_jerseys(
                    game,
                    jersey_validation.claims_from_legacy(
                        data.get("event", []),
                        GameService._resolve_team(data.get("team")).pk,
                    ),
                )
                # The v1 name table is still a client contract: an unknown
                # name used to fail in the shadow's translation (400, no
                # rows). Reuse that table instead of copying it here so the
                # projector and this endpoint cannot drift apart.
                from_legacy_entries(
                    data.get("event", []),
                    side="home",
                    half=data.get("half") or 1,
                )
                # A repeated submission (same client id) writes nothing; the
                # legacy writer remains the only writer of TeamLog rows.
                gamelog, applied = game_service.create_gamelog_once(
                    data.get("team"),
                    data.get("event"),
                    recorder(request),
                    data.get("half"),
                    client_id=client_id,
                )
                if applied:  # pragma: no branch -- replays answered above
                    record_game_write(request)
            # Serialize the log after the write: ``GameLog`` builds its
            # ``events`` list lazily, so the answer a client gets for its own
            # write is complete. Do not move this call inside the block above.
            return Response(
                json.loads(gamelog.as_json(), object_pairs_hook=OrderedDict),
                # A repeated submission wrote nothing, so it is a 200.
                status=HTTPStatus.CREATED if applied else HTTPStatus.OK,
            )
        except Gameinfo.DoesNotExist:
            raise NotFound(
                detail=_("gamedays.api.create_team_logs_game_not_found")
                % {"id": request.data.get("gameId")}
            )
        except Team.DoesNotExist:
            raise NotFound(
                detail=_("gamedays.api.create_team_logs_team_not_found")
                % {"team": request.data.get("team")}
            )
        except jersey_validation.JerseySelectionRefused as error:
            return Response(
                {"detail": jersey_validation.refusal_detail(error)},
                status=HTTPStatus.BAD_REQUEST,
            )
        except InvalidEnvelope as error:
            return Response(
                {"detail": invalid_envelope_detail(error.reason)},
                status=HTTPStatus.BAD_REQUEST,
            )

    def delete(self, request: Request, *args, **kwargs):
        game_id = kwargs.get("id")
        sequence = request.data.get("sequence")
        team_log_id = request.data.get("team_log_id")
        has_sequence = sequence is not None
        has_team_log_id = team_log_id is not None
        if has_sequence == has_team_log_id:
            raise ValidationError(
                {"detail": _("gamedays.api.send_exactly_one_identifier")}
            )
        # One transaction: the legacy delete and the correction event that
        # records it are both or neither, and locking the game row serialises
        # this with both append paths' sequence allocation.
        with transaction.atomic():
            try:
                game = Gameinfo.objects.select_for_update().get(pk=game_id)
            except Gameinfo.DoesNotExist:
                raise NotFound(
                    detail=_("gamedays.api.delete_team_logs_game_not_found")
                    % {"id": game_id}
                )
            # A finished game cannot be undone: the result already covers the log.
            finished = finished_game_response(game)
            if finished is not None:
                return finished
            # Undo is a write like any other: a stale second tab must not delete
            # entries of a game another device holds.
            conflict = device_lock_response(request, game)
            if conflict is not None:
                return conflict
            game_service = GameService(game_id)
            who = recorder(request)
            if has_team_log_id:
                # The v2 log undoes one row at a time: a penalty (sequence 0) must
                # not take every timeout of the game with it.
                try:
                    team_log_id = int(team_log_id)
                except (TypeError, ValueError):
                    raise ValidationError(
                        {"team_log_id": _("gamedays.api.team_log_id_integer")}
                    )
                row = TeamLog.objects.filter(gameinfo=game, pk=team_log_id).first()
                if row is None:
                    raise NotFound(
                        detail=_("gamedays.api.delete_team_log_not_found")
                        % {"team_log_id": team_log_id, "game_id": game_id}
                    )
                if not self._can_delete_team_log(who, game, row):
                    raise PermissionDenied(
                        detail=_("gamedays.api.delete_game_log_entry_denied")
                    )
                gamelog = game_service.delete_gamelog_entry(row.pk)
                record_legacy_undo(game, team_log_id=row.pk, author=who)
                record_game_write(request)
            else:
                if not self._can_delete_log_entry(who, game, sequence):
                    raise PermissionDenied(
                        detail=_("gamedays.api.delete_game_log_entry_denied")
                    )
                gamelog = game_service.delete_gamelog(sequence)
                # The rows are deleted; the log must say so too, or GameState
                # keeps a score the rows no longer have.
                record_legacy_undo(game, sequence=sequence, author=who)
                record_game_write(request)
        return Response(
            json.loads(gamelog.as_json(), object_pairs_hook=OrderedDict),
            status=HTTPStatus.OK,
        )

    @staticmethod
    def _can_delete_log_entry(user, game: Gameinfo, sequence) -> bool:
        """Whether the user may delete a log entry.

        Allowed for staff, the gameday author, or the user who recorded the
        entry (so on-site scorecard officials can still undo their own
        mistakes while unrelated authenticated users cannot tamper with the
        log). Asked after the write's ``game.score`` decision (R3-4); a
        Moodle-only referee (``ActingOfficial``) may undo what they recorded.
        """
        if isinstance(user, ActingOfficial):
            return TeamLog.objects.filter(
                gameinfo=game,
                sequence=sequence,
                isDeleted=False,
                author__isnull=True,
                official_id=user.official_id,
            ).exists()
        if not user.is_authenticated:
            return False
        if user.is_staff:
            return True
        if game.gameday.author_id == user.pk:
            return True
        return TeamLog.objects.filter(
            gameinfo=game, sequence=sequence, isDeleted=False, author=user
        ).exists()

    @staticmethod
    def _can_delete_team_log(user, game: Gameinfo, row: TeamLog) -> bool:
        """The same permission rule as {@link _can_delete_log_entry}, per row."""
        if isinstance(user, ActingOfficial):
            return (
                not row.isDeleted
                and row.author_id is None
                and row.official_id == user.official_id
            )
        if not user.is_authenticated:
            return False
        if user.is_staff:
            return True
        if game.gameday.author_id == user.pk:
            return True
        return not row.isDeleted and row.author_id == user.pk


class GameSetupCreateOrUpdateView(ActorDependentMixin, RetrieveUpdateAPIView):
    """A game's setup: read by anyone, written ("Spiel starten") under
    ``game.score``; ``can_release_lock`` answers ``game.release_lock``."""

    authentication_classes = GAME_WRITE_AUTHENTICATION
    permission_classes = [
        CanPermission("game.score", per_object=True, legacy=IsAuthenticatedOrReadOnly)
    ]
    serializer_class = GameSetupSerializer
    queryset = GameSetup.objects.all()

    def get(self, request, *args, **kwargs):
        game_id = kwargs.get("pk")
        raise_if_game_hidden(authz_actor(request), game_id)
        # ``order_by("pk").first()`` instead of ``get``: a historic duplicate
        # setup row must not 500 this read.
        game_setup = (
            GameSetup.objects.filter(gameinfo_id=game_id).order_by("pk").first()
        )
        if game_setup is None:
            return Response(data={}, status=HTTPStatus.OK)
        serializer = GameSetupSerializer(game_setup)
        data = dict(serializer.data)
        device = requested_device(request, {})
        if device:
            # A v2 device learns on open that another device holds the game,
            # not on its first write. The stored id stays write-only, and the
            # v1 client (no device header) keeps its body unchanged.
            data["locked_elsewhere"] = (
                device_conflict(game_setup.device_id, device) is not None
            )
            # Whether this user may lift the lock (``DELETE .../device``):
            # the screen only offers "Spiel übernehmen" then; the endpoint
            # keeps enforcing it. The league admin of the game (R3-4); staff
            # while ``scoring`` is off.
            data["can_release_lock"] = decide(
                authz_actor(request),
                "game.release_lock",
                game_object(game_id),
                legacy=lambda: bool(request.user.is_staff),
            )
        return Response(data, status=HTTPStatus.OK)

    def update(self, request, *args, **kwargs):
        pk = kwargs.get("pk")
        try:
            with transaction.atomic():
                # Serialize EVERY setup write for this game on the game row
                # itself. ``GameSetup.gameinfo`` has no unique constraint, so
                # two concurrent first-time PUTs could otherwise both see "no
                # row yet" and each create one (no migration is added for this,
                # because existing databases may already hold duplicates).
                # Locking the Gameinfo row keeps the device check, the
                # transition and the row creation one-after-another.
                game = Gameinfo.objects.select_for_update().get(pk=pk)
                authorize_game_write(request, game)
                game_setup = (
                    GameSetup.objects.filter(gameinfo_id=pk).order_by("pk").first()
                )
                serializer = GameSetupSerializer(instance=game_setup, data=request.data)
                # Validate before touching anything: a malformed payload must
                # not leave a setup row behind (it would make the game look
                # prepared).
                if not serializer.is_valid():
                    return Response(serializer.errors, status=HTTPStatus.BAD_REQUEST)

                incoming_device = requested_device(request, serializer.validated_data)
                conflict = device_conflict(
                    game_setup.device_id if game_setup is not None else "",
                    incoming_device,
                )
                if conflict is not None:
                    return conflict
                if incoming_device:
                    # Store the normalised id (stripped, header wins over the
                    # body) so later reads compare like with like.
                    serializer.validated_data["device_id"] = incoming_device
                elif "device_id" in serializer.validated_data:
                    # ``null``/blank is never a device: store the empty value
                    # instead of NULL, and never treat it as a release.
                    serializer.validated_data["device_id"] = ""
                if game_setup is None:
                    # Starting the game, writing its log entry and creating
                    # the setup row are one unit. A rejected transition (409)
                    # must roll back to the state before the request,
                    # otherwise the retry sees an existing row and silently
                    # skips `update_gamestart` -- returning 200 for a game
                    # that never started.
                    GameService(pk).update_gamestart(recorder(request))
                    serializer.save(gameinfo_id=pk)
                else:
                    if game_setup.device_id and not incoming_device:
                        # The first non-empty id wins: a blank field (or an
                        # absent one) must never release the lock.
                        serializer.validated_data.pop("device_id", None)
                    serializer.save()
                record_game_write(request)
        except Gameinfo.DoesNotExist:
            raise NotFound(detail=_("gamedays.api.game_not_found") % {"id": pk})
        except IllegalGameTransition as e:
            logger.warning("Rejected gamestart for game %s: %s", pk, e)
            return Response(
                {"detail": _("gamedays.api.game_start_not_allowed")},
                status=HTTPStatus.CONFLICT,
            )
        return Response(serializer.data, status=HTTPStatus.OK)


@extend_schema(responses=OpenApiTypes.ANY)
class GamesToWhistleAPIView(ActorDependentMixin, APIView):
    """The open games of a gameday for the v1 game picker.

    ``team`` ``*`` lists every open game (the picker's "alle Spiele"). Any
    other value is the old app's own games: today the games whose officiating
    team's name contains it (the picker sends the team account's username).
    Once ``scoring`` is on, the kernel decides instead (R3-4): the actor may
    score every open game of the gameday or none of them, because the teams
    playing that gameday (D46), its signed-up referees (D30) and the league
    admin hold ``game.score`` on all its games alike. So the answer is one
    decision on one open game of the gameday, not one per game.

    Public read: the open games of a published gameday are public (the
    schedule and the liveticker show them to anyone), so the route answers
    everyone as before; the kernel only chooses which of them the picker
    offers first.
    """

    public_read = True

    def get(self, request, *args, **kwargs):
        raise_if_gameday_hidden(authz_actor(request), kwargs["pk"])
        gs = GamedayService.create(kwargs["pk"])
        games_to_whistle = self._games(request, gs, kwargs["pk"], kwargs.get("team"))
        games_to_whistle = games_to_whistle.to_json(orient="records")
        games_to_whistle = json.loads(games_to_whistle, object_pairs_hook=OrderedDict)
        annotate_games_fan_display(games_to_whistle)
        self._annotate_passcheck(games_to_whistle, kwargs["pk"])
        return Response(games_to_whistle)

    @staticmethod
    def _games(request, gs, gameday_id, team):
        """Today's filter while ``scoring`` is off; the kernel's once it is on."""
        if team == "*" or isinstance(gs, EmptyGamedayService):
            return gs.get_games_to_whistle(team)
        legacy = {}

        def legacy_games():
            legacy["games"] = gs.get_games_to_whistle(team)
            return not legacy["games"].empty

        allowed = decide(
            authz_actor(request),
            "game.score",
            SimpleLazyObject(lambda: _an_open_game(gameday_id)),
            legacy=legacy_games,
        )
        if "games" in legacy:  # off and shadow: the legacy list answers
            return legacy["games"]
        games = gs.get_games_to_whistle("")
        return games if allowed else games.iloc[0:0]

    @staticmethod
    def _annotate_passcheck(games_to_whistle, gameday_id):
        passcheck_hooks.annotate_passcheck(games_to_whistle, gameday_id)


@extend_schema(responses=OpenApiTypes.OBJECT)
class GameSummaryAPIView(ActorDependentMixin, APIView):
    """One game with its gameday, for the scorecard's deep link.

    The field app is a single page and normally reaches a game through its
    gameday, so a link that names the game directly needs the game row (field,
    stage, teams, status, passcheck) and the gameday it belongs to.

    The row is built from the game itself, not from the games-to-whistle list:
    that list only holds games still to be played, and the organisation opens
    a deep link *after* the game more often than before it. A finished game must
    answer here, or the link would 404 exactly when it is needed.

    Authenticated on purpose: the link opens the scorecard, which is
    login-gated, and the row carries the crew. A Moodle-only referee reads it
    when they may score the game (R6-5, D30) — the scorecard needs it before
    the first write.
    """

    authentication_classes = GAME_WRITE_AUTHENTICATION
    permission_classes = [AuthenticatedOrScorecardOfficial]

    def get(self, request, pk):
        try:
            game = hide_drafts(
                Gameinfo.objects.select_related("gameday__league"),
                authz_actor(request),
                "gameday__",
            ).get(pk=pk)
        except Gameinfo.DoesNotExist:
            raise NotFound(detail=_("gamedays.api.game_not_found") % {"id": pk})

        self.check_object_permissions(request, game)
        row = self._row(game)
        GamesToWhistleAPIView._annotate_passcheck([row], game.gameday_id)
        return Response(
            {
                "game": row,
                "gameday": GamedaySerializer(game.gameday).data,
            }
        )

    @staticmethod
    def _row(game) -> dict:
        """The game in the shape the games list sends (``Game`` on the client)."""

        results = {
            result.isHome: result
            for result in game.gameresult_set.select_related("team", "team__club")
        }
        home = results.get(True)
        away = results.get(False)
        displays = resolve_fan_displays(
            [result.team for result in (home, away) if result and result.team]
        )

        def team_name(result):
            return result.team.description if result and result.team else None

        def team_display(result):
            if result is None or result.team is None:
                return None
            return displays[result.team_id].full_name

        def points(result):
            if result is None or (result.fh is None and result.sh is None):
                return None
            return (result.fh or 0) + (result.sh or 0)

        return {
            "id": game.pk,
            "scheduled": game.scheduled.strftime("%H:%M:%S"),
            "field": game.field,
            "officials": game.officials.name if game.officials else "",
            "officialsId": game.officials_id,
            "stage": game.stage,
            "standing": game.standing,
            "home": team_name(home),
            "away": team_name(away),
            "home_display": team_display(home),
            "away_display": team_display(away),
            "points_home": points(home),
            "points_away": points(away),
            "status": game.status,
            "id_home": str(home.pk) if home else "",
            "id_away": str(away.pk) if away else "",
        }


@extend_schema(responses=OpenApiTypes.ANY)
class GameRosterAPIView(ActorDependentMixin, APIView):
    """Jersey plus surname for both teams of a game.

    The touchdown sheet picks players from this list, so it must never leak the
    pass number. ``IsAuthenticated`` is explicit: the DRF default is
    ``IsAuthenticatedOrReadOnly``, which would expose surnames and jerseys to
    anonymous visitors.

    Eligibility mirrors the passcheck (``get_roster_with_validation``): a
    player is active on the gameday date, not merely "currently on the team".
    The ``PlayerlistGameday`` snapshot pins the roster to this day. Duplicate
    jersey numbers are returned as they are — the passcheck validation flags
    that data problem, and hiding a duplicate here would mask it.

    A name is only served for a team whose passcheck was actually done
    (``PasscheckVerification`` for that team and gameday). Without it the rows
    keep the jersey but answer ``name: null``: the snapshot may hold a roster
    the passcheck never confirmed (a seeded gameday, a check-in cancelled
    later), and a number with the wrong surname — field feedback: every number
    of a team showed the same name — is worse than a number with none. The pad
    then shows plain numbers the official types against the paper sheet.

    ``IsAuthenticated``, or the acting official who may score the game (R6-5,
    D30): the scorecard picks players from this list before its first write.
    """

    authentication_classes = GAME_WRITE_AUTHENTICATION
    permission_classes = [AuthenticatedOrScorecardOfficial]

    def get(self, request, pk):
        try:
            game = hide_drafts(
                Gameinfo.objects.select_related("gameday"),
                authz_actor(request),
                "gameday__",
            ).get(pk=pk)
        except Gameinfo.DoesNotExist:
            raise NotFound(detail=_("gamedays.api.game_not_found") % {"id": pk})

        self.check_object_permissions(request, game)
        sides = {
            row["team_id"]: "home" if row["isHome"] else "away"
            for row in Gameresult.objects.filter(
                gameinfo=game, team__isnull=False
            ).values("team_id", "isHome")
        }
        if not sides:  # bracket placeholder: both teams are still unknown
            return Response([])

        # One query for both sides, so the roster stays flat however many
        # players it lists.
        verified = passcheck_hooks.verified_team_ids(game.gameday_id, sides)

        rows = roster_hooks.roster_rows(game.gameday_id, sides, game.gameday.date)
        return Response(
            [
                {
                    "side": sides[row.playerlist.team_id],
                    "jersey": row.gameday_jersey,
                    "name": (
                        self._display_name(row.playerlist.player.person)
                        if row.playerlist.team_id in verified
                        else None
                    ),
                }
                for row in sorted(
                    rows,
                    key=lambda row: (
                        sides[row.playerlist.team_id] != "home",
                        row.gameday_jersey,
                        row.playerlist_id,
                    ),
                )
            ]
        )

    @staticmethod
    def _display_name(person):
        return person.last_name or person.first_name or None


def _an_open_game(gameday_id) -> Gameinfo:
    """One game of the gameday to ask ``game.score`` on, an open one first.

    A finished game is the league admin's alone (D46), so it would answer for
    the gameday wrongly; it is used only when every game is finished, and then
    the picker lists nothing anyway.
    """
    return (
        Gameinfo.objects.select_related("gameday")
        .filter(gameday_id=gameday_id)
        .annotate(
            finished=Case(
                When(status__iexact=Gameinfo.STATUS_COMPLETED, then=Value(1)),
                default=Value(0),
            )
        )
        .order_by("finished", "pk")
        .first()
    )


# Fixed client-facing details per ScoreInputError.reason. The service's own
# message is internal validation text and stays in the server log.
_SCORE_INPUT_DETAILS = {
    "half": gettext_lazy("gamedays.api.score_half_invalid"),
    "non-negative": gettext_lazy("gamedays.api.score_non_negative"),
    "below-first": gettext_lazy("gamedays.api.score_below_first_half"),
}
_SCORE_INPUT_FALLBACK_DETAIL = gettext_lazy("gamedays.api.score_incomplete_result")


def _score_input_detail(reason: str) -> str:
    return _SCORE_INPUT_DETAILS.get(reason, _SCORE_INPUT_FALLBACK_DETAIL)


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
class GameScoreAPIView(APIView):
    """Set the exact cumulative score of the half the official is in.

    ``PUT /api/game/<id>/score`` with ``{"half": 1|2, "home": n, "away": n}``.
    Half 1 writes ``fh`` and keeps ``sh``; half 2 keeps ``fh`` and derives
    ``sh``. The game status is not changed -- finishing stays ``/finalize``.
    """

    authentication_classes = GAME_WRITE_AUTHENTICATION
    permission_classes = [
        CanPermission("game.score", per_object=True, legacy=IsAuthenticated)
    ]

    def put(self, request, pk):
        game = get_object_or_404(Gameinfo.objects.select_related("gameday"), pk=pk)
        finished = finished_game_response(game)
        if finished is not None:
            return finished
        conflict = device_lock_response(request, game)
        if conflict is not None:
            return conflict
        try:
            with audited_game_write(request):
                answer = set_cumulative_score(
                    game,
                    half=request.data.get("half"),
                    home=request.data.get("home"),
                    away=request.data.get("away"),
                    author=recorder(request),
                )
                record_game_write(request)
        except GameFinished:
            # finished between the check above and the row lock
            return Response(
                {"detail": GAME_FINISHED_DETAIL}, status=HTTPStatus.CONFLICT
            )
        except ScoreInputError as error:
            # The exception text is internal validation detail and must not
            # reach the client (CodeQL py/stack-trace-exposure). ``reason`` is
            # the stable, explicitly-set attribute the service already uses to
            # pick a fixed detail (see gamedays/api/views.py); it is also what
            # the server log records for the real cause.
            logger.exception("Score edit of game %s rejected: %s", game.pk, error)
            return Response(
                {"detail": _score_input_detail(error.reason)},
                status=400,
            )
        except NegativeResult:
            return Response(
                {"detail": _("gamedays.api.score_non_negative")},
                status=400,
            )
        except InvalidEnvelope:
            logger.exception(
                "Score edit of game %s could not be recorded in its event log",
                game.pk,
            )
            return Response(
                {"detail": _("gamedays.api.result_event_log_failed")},
                status=400,
            )
        return Response(answer)


@extend_schema(request=OpenApiTypes.OBJECT, responses={204: None})
class GamePossessionAPIView(APIView):
    authentication_classes = GAME_WRITE_AUTHENTICATION
    permission_classes = [
        CanPermission("game.score", per_object=True, legacy=IsAuthenticatedOrReadOnly)
    ]

    def put(self, request, *args, **kwargs):
        pk = kwargs.get("pk")
        try:
            game_service = GameService(pk)
        except Gameinfo.DoesNotExist:
            raise NotFound(detail=_("gamedays.api.game_not_found") % {"id": pk})
        conflict = device_lock_response(request, pk)
        if conflict is not None:
            return conflict
        team = request.data.get("team")
        home = Gameresult.objects.get(
            gameinfo=game_service.gameinfo.gameinfo, isHome=True
        ).team
        away = Gameresult.objects.get(
            gameinfo=game_service.gameinfo.gameinfo, isHome=False
        ).team
        valid_teams = {str(home.pk), home.name, str(away.pk), away.name}
        if team not in valid_teams:
            raise ValidationError(
                {
                    "team": _("gamedays.api.team_must_be_one_of")
                    % {"home": home.name, "away": away.name}
                }
            )
        with audited_game_write(request):
            game_service.update_team_in_possesion(team)
            record_game_write(request)
        return Response()
