"""Read-only aggregation of officials self-service outcomes."""

from datetime import date, timedelta

from django.db.models import Count, IntegerField, Q, Sum, Value
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, Coalesce
from django.utils import timezone
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from core.authz.drf import CanPermission
from gamedays.models import GameOfficial
from core.years import parse_year
from journey.views import PERMISSION_DENIED_DETAIL
from officials.models import (
    Official,
    OfficialExternalGames,
    OfficialSelfServiceEvent,
)
from officials.selfservice.events import (
    ACTION_ADD_ASSIGNMENT,
    ACTION_CLAIM,
    ACTION_DFFL_CLEAR,
    ACTION_EXTERNAL_ADD,
    ACTION_EXTERNAL_DELETE,
    ACTION_EXTERNAL_EDIT,
    ACTION_LOGIN,
    ACTION_UNASSIGN,
    OUTCOME_BLOCKED,
    OUTCOME_SUCCESS,
    REASON_ALREADY_ASSIGNED,
    REASON_FUTURE_GAMEDAY,
    REASON_INVALID_CREDENTIALS,
    REASON_MOODLE_UNAVAILABLE,
    REASON_NAME_MISMATCH,
    REASON_NO_OFFICIAL,
    REASON_POSITION_TAKEN,
    REASON_ROW_CHANGED,
    ROLE_ON_BEHALF,
    ROLE_SELF,
)

ALLOWED_WINDOWS = (7, 30, 90)
ACTIONS = [
    ACTION_LOGIN,
    ACTION_CLAIM,
    ACTION_ADD_ASSIGNMENT,
    ACTION_UNASSIGN,
    ACTION_DFFL_CLEAR,
    ACTION_EXTERNAL_ADD,
    ACTION_EXTERNAL_EDIT,
    ACTION_EXTERNAL_DELETE,
]

REASONS_BY_ACTION = {
    ACTION_LOGIN: [
        REASON_INVALID_CREDENTIALS,
        REASON_NO_OFFICIAL,
        REASON_MOODLE_UNAVAILABLE,
    ],
    ACTION_CLAIM: [REASON_NAME_MISMATCH, REASON_ROW_CHANGED],
    ACTION_ADD_ASSIGNMENT: [
        REASON_FUTURE_GAMEDAY,
        REASON_ALREADY_ASSIGNED,
        REASON_POSITION_TAKEN,
    ],
    ACTION_UNASSIGN: [],
    ACTION_DFFL_CLEAR: [REASON_ROW_CHANGED],
    ACTION_EXTERNAL_ADD: [],
    ACTION_EXTERNAL_EDIT: [],
    ACTION_EXTERNAL_DELETE: [],
}


def _percentage(numerator, denominator):
    if not denominator:
        return 0.0
    return round(numerator / denominator * 100, 1)


def _parse_days(raw):
    if raw is None or raw == "":
        return list(ALLOWED_WINDOWS)
    try:
        parsed = [int(part.strip()) for part in str(raw).split(",") if part.strip()]
    except (TypeError, ValueError):
        raise ValueError("days") from None
    if not parsed or any(day not in ALLOWED_WINDOWS for day in parsed):
        raise ValueError("days")
    return list(dict.fromkeys(parsed))


def _parse_season(raw):
    if raw is None or raw == "":
        return date.today().year
    year = parse_year(raw)
    if year is None:
        raise ValueError("season")
    return year


def _eligible_officials(season):
    game_officials = (
        GameOfficial.objects.filter(
            gameinfo__gameday__date__year=season,
            official__isnull=False,
        )
        .exclude(position="Scorecard Judge")
        .values("official_id")
    )
    external_games = OfficialExternalGames.objects.filter(date__year=season).values(
        "official_id"
    )
    return Official.objects.filter(
        Q(pk__in=game_officials) | Q(pk__in=external_games)
    ).count()


def _open_unassigned_rows(season):
    return (
        GameOfficial.objects.filter(
            gameinfo__gameday__date__year=season,
            official__isnull=True,
        )
        .exclude(position="Scorecard Judge")
        .count()
    )


def _success(action, role=None, row_kind=None):
    condition = Q(action=action, outcome=OUTCOME_SUCCESS)
    if role is not None:
        condition &= Q(role=role)
    if row_kind is not None:
        condition &= Q(metadata__row_kind=row_kind)
    return condition


def _window_aggregates(cutoff):
    rows = Cast(
        Coalesce(KeyTextTransform("rows", "metadata"), Value("0")),
        IntegerField(),
    )
    events = OfficialSelfServiceEvent.objects.filter(created_at__gte=cutoff).annotate(
        _rows=rows
    )
    expressions = {
        "sign_in_count": Count("id", filter=_success(ACTION_LOGIN)),
        "sign_in_officials": Count(
            "official_id", distinct=True, filter=_success(ACTION_LOGIN)
        ),
        "reach_officials": Count(
            "official_id",
            distinct=True,
            filter=Q(outcome=OUTCOME_SUCCESS, official__isnull=False)
            & (Q(action=ACTION_LOGIN) | (Q(role=ROLE_SELF) & ~Q(action=ACTION_LOGIN))),
        ),
        "active_officials": Count(
            "official_id",
            distinct=True,
            filter=Q(
                outcome=OUTCOME_SUCCESS,
                role=ROLE_SELF,
                official__isnull=False,
            )
            & ~Q(action=ACTION_LOGIN),
        ),
    }
    for action in ACTIONS:
        expressions[f"blocked_{action}"] = Count(
            "id",
            filter=Q(action=action, outcome=OUTCOME_BLOCKED),
        )
    for action, reasons in REASONS_BY_ACTION.items():
        for reason in reasons:
            expressions[f"reason_{action}_{reason}"] = Count(
                "id",
                filter=Q(action=action, outcome=OUTCOME_BLOCKED, reason=reason),
            )
    for role in (ROLE_SELF, ROLE_ON_BEHALF):
        suffix = role
        expressions[f"claim_unassigned_{suffix}"] = Count(
            "id",
            filter=_success(ACTION_CLAIM, role, "unassigned"),
        )
        expressions[f"claim_mapped_{suffix}"] = Count(
            "id",
            filter=_success(ACTION_CLAIM, role, "mapped"),
        )
        expressions[f"assignments_added_{suffix}"] = Count(
            "id",
            filter=_success(ACTION_ADD_ASSIGNMENT, role),
        )
        expressions[f"unassign_{suffix}"] = Count(
            "id",
            filter=_success(ACTION_UNASSIGN, role),
        )
        expressions[f"dffl_cleared_{suffix}"] = Count(
            "id",
            filter=_success(ACTION_DFFL_CLEAR, role),
        )
        expressions[f"external_add_submissions_{suffix}"] = Count(
            "id",
            filter=_success(ACTION_EXTERNAL_ADD, role),
        )
        expressions[f"external_add_rows_{suffix}"] = Sum(
            "_rows",
            filter=_success(ACTION_EXTERNAL_ADD, role),
        )
        expressions[f"external_multi_add_{suffix}"] = Count(
            "id",
            filter=_success(ACTION_EXTERNAL_ADD, role) & Q(_rows__gt=1),
        )
        expressions[f"external_edited_{suffix}"] = Count(
            "id",
            filter=_success(ACTION_EXTERNAL_EDIT, role),
        )
        expressions[f"external_deleted_{suffix}"] = Count(
            "id",
            filter=_success(ACTION_EXTERNAL_DELETE, role),
        )
    return events.aggregate(**expressions)


def _zero_splits():
    return {ROLE_SELF: 0, ROLE_ON_BEHALF: 0}


def _window_report(raw, eligible_officials):
    def value(key):
        return raw.get(key) or 0

    claims = {
        "unassigned": _zero_splits(),
        "mapped": _zero_splits(),
    }
    assignments_added = _zero_splits()
    external_games = {
        "added_rows": _zero_splits(),
        "multi_add_submissions": _zero_splits(),
        "edited": _zero_splits(),
        "deleted": _zero_splits(),
    }
    dffl_cleared = _zero_splits()
    for role in (ROLE_SELF, ROLE_ON_BEHALF):
        claims["unassigned"][role] = value(f"claim_unassigned_{role}")
        claims["mapped"][role] = value(f"claim_mapped_{role}")
        assignments_added[role] = value(f"assignments_added_{role}")
        external_games["added_rows"][role] = value(f"external_add_rows_{role}")
        external_games["multi_add_submissions"][role] = value(
            f"external_multi_add_{role}"
        )
        external_games["edited"][role] = value(f"external_edited_{role}")
        external_games["deleted"][role] = value(f"external_deleted_{role}")
        dffl_cleared[role] = value(f"dffl_cleared_{role}")

    active = value("active_officials")
    reach = value("reach_officials")

    success_by_action = {
        ACTION_LOGIN: value("sign_in_count"),
        ACTION_CLAIM: sum(
            claims[kind][role]
            for kind in ("unassigned", "mapped")
            for role in (ROLE_SELF, ROLE_ON_BEHALF)
        ),
        ACTION_ADD_ASSIGNMENT: sum(assignments_added.values()),
        ACTION_UNASSIGN: value(f"unassign_{ROLE_SELF}")
        + value(f"unassign_{ROLE_ON_BEHALF}"),
        ACTION_DFFL_CLEAR: sum(dffl_cleared.values()),
        ACTION_EXTERNAL_ADD: value(f"external_add_submissions_{ROLE_SELF}")
        + value(f"external_add_submissions_{ROLE_ON_BEHALF}"),
        ACTION_EXTERNAL_EDIT: sum(external_games["edited"].values()),
        ACTION_EXTERNAL_DELETE: sum(external_games["deleted"].values()),
    }
    blocked = {}
    for action in ACTIONS:
        success = success_by_action[action]
        blocked_count = value(f"blocked_{action}")
        blocked[action] = {
            "success": success,
            "blocked": blocked_count,
            "rate": _percentage(blocked_count, success + blocked_count),
            "reasons": {
                reason: value(f"reason_{action}_{reason}")
                for reason in REASONS_BY_ACTION[action]
            },
        }

    on_behalf_actions = {
        ACTION_LOGIN: 0,
        ACTION_CLAIM: claims["unassigned"][ROLE_ON_BEHALF]
        + claims["mapped"][ROLE_ON_BEHALF],
        ACTION_ADD_ASSIGNMENT: assignments_added[ROLE_ON_BEHALF],
        ACTION_UNASSIGN: value(f"unassign_{ROLE_ON_BEHALF}"),
        ACTION_DFFL_CLEAR: dffl_cleared[ROLE_ON_BEHALF],
        ACTION_EXTERNAL_ADD: external_games["multi_add_submissions"][ROLE_ON_BEHALF],
        ACTION_EXTERNAL_EDIT: external_games["edited"][ROLE_ON_BEHALF],
        ACTION_EXTERNAL_DELETE: external_games["deleted"][ROLE_ON_BEHALF],
    }
    owner_writes = (
        claims["unassigned"][ROLE_SELF]
        + claims["mapped"][ROLE_SELF]
        + assignments_added[ROLE_SELF]
        + value(f"unassign_{ROLE_SELF}")
        + dffl_cleared[ROLE_SELF]
        + value(f"external_add_submissions_{ROLE_SELF}")
        + external_games["edited"][ROLE_SELF]
        + external_games["deleted"][ROLE_SELF]
    )
    on_behalf_writes = sum(on_behalf_actions.values())

    return {
        "sign_ins": {
            "count": value("sign_in_count"),
            "officials": value("sign_in_officials"),
        },
        "reach": reach,
        "active_self_service_officials": active,
        "activation_rate": _percentage(active, eligible_officials),
        "reach_to_write_conversion": _percentage(active, reach),
        "claims": claims,
        "assignments_added": assignments_added,
        "external_games": external_games,
        "dffl_cleared": dffl_cleared,
        "owner_handled_share": _percentage(
            owner_writes, owner_writes + on_behalf_writes
        ),
        "on_behalf_actions": on_behalf_actions,
        "blocked": blocked,
    }


def build_officials_selfservice_stats(days_list, season):
    now = timezone.now()
    eligible_officials = _eligible_officials(season)
    windows = {}
    for days in days_list:
        raw = _window_aggregates(now - timedelta(days=days))
        windows[str(days)] = _window_report(raw, eligible_officials)
    return {
        "season": season,
        "eligible_officials": eligible_officials,
        "open_unassigned_rows": _open_unassigned_rows(season),
        "windows": windows,
    }


@extend_schema(responses=OpenApiTypes.OBJECT)
class OfficialsSelfServiceStatsView(APIView):
    permission_classes = [CanPermission("analytics.read", legacy=IsAdminUser)]

    def permission_denied(self, request, message=None, code=None):
        raise PermissionDenied(PERMISSION_DENIED_DETAIL)

    def get(self, request):
        try:
            days_list = _parse_days(request.query_params.get("days"))
        except ValueError:
            return Response(
                {"days": [_("journey.stats.days_invalid")]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            season = _parse_season(request.query_params.get("season"))
        except ValueError:
            return Response(
                {"season": [_("journey.stats.season_invalid")]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(build_officials_selfservice_stats(days_list, season))
