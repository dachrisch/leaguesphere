"""What each matrix row is probed through (R5-4).

A :class:`Case` ties one matrix row to its rollout area and its read probes.
A :class:`Probe` is one route: ``url(world, target)`` addresses the seeded row
of league A or B, and ``marker(world, target)`` is what the response must
contain when that row is visible. A detail probe is visible when it does not
answer 404 (X3: an invisible object is a 404, a visible-but-forbidden one a
403); a list probe is visible when the marker is in the body.

Rows without a case live in ``SKIPS`` with the reason they cannot be probed
today; ``test_isolation`` fails when a tenant-scoped row has neither.
"""

from dataclasses import dataclass
from typing import Callable

from access.tests.isolation.world import VISIBILITY_MODELS, IsolationWorld


@dataclass(frozen=True)
class Probe:
    name: str
    url: Callable[[IsolationWorld, str], str]
    marker: Callable[[IsolationWorld, str], str]
    detail: bool = False


@dataclass(frozen=True)
class Case:
    label: str
    area: str
    probes: tuple[Probe, ...]


def _draft_name(world, side):
    return world.draft_row(side).name


def _draft_pk(world, side):
    return str(world.draft_row(side).pk)


def _template_name(world, side):
    return world.template_row(side).name


def _template_pk(world, side):
    return str(world.template_row(side).pk)


GAMEDAY = Case(
    label="gamedays.Gameday",
    area="visibility",
    probes=(
        Probe(
            "api list",
            lambda world, side: "/api/gamedays/",
            _draft_name,
        ),
        Probe(
            "api detail",
            lambda world, side: f"/api/gameday/{world.draft_row(side).pk}/",
            _draft_pk,
            detail=True,
        ),
        Probe(
            "api games",
            lambda world, side: f"/api/gamedays/{world.draft_row(side).pk}/games/",
            _draft_pk,
            detail=True,
        ),
        Probe(
            "html list",
            lambda world, side: "/gamedays/",
            _draft_name,
        ),
        Probe(
            "html detail",
            lambda world, side: f"/gamedays/gameday/{world.draft_row(side).pk}/",
            _draft_pk,
            detail=True,
        ),
    ),
)

TEMPLATE = Case(
    label="gameday_designer.ScheduleTemplate",
    area="visibility",
    probes=(
        Probe(
            "api list",
            lambda world, side: "/api/designer/templates/",
            _template_name,
        ),
        Probe(
            "api detail",
            lambda world, side: (
                f"/api/designer/templates/{world.template_row(side).pk}/"
            ),
            _template_pk,
            detail=True,
        ),
    ),
)

GAMEINFO = Case(
    label="gamedays.Gameinfo",
    area="visibility",
    probes=(
        Probe(
            "api detail",
            lambda world, side: f"/api/gameinfo/{world.draft_game(side).pk}/",
            lambda world, side: str(world.draft_game(side).pk),
            detail=True,
        ),
    ),
)

CASES = {case.label: case for case in (GAMEDAY, TEMPLATE, GAMEINFO)}

# Labels the suite proves: route cases plus the queryset-level models seeded in
# ``world``. Everything else in the matrix is explained by ``skip_reason``.
COVERED = frozenset(CASES) | frozenset(VISIBILITY_MODELS)

# Matrix rows the suite does not prove yet, with why. A reason must name the
# concrete gap, not restate the row. Rows whose queryset has no ``visible_to``
# need no entry: ``skip_reason`` explains them generically.
SKIPS: dict[str, str] = {}


def skip_reason(label: str) -> str | None:
    """Why ``label`` is not covered, or ``None`` when it must be.

    A model whose default manager exposes ``visible_to`` has an isolation rule
    to prove: it needs a route case or a seeded queryset case. Everything else
    has no rule to observe yet, and the generic reason says so.
    """
    from django.apps import apps

    if label in SKIPS:
        return SKIPS[label]
    if label in COVERED:
        return "covered"
    model = apps.get_model(label)
    if hasattr(model._default_manager, "visible_to"):
        return None
    return (
        "no visible_to rule on the model's queryset in this wave "
        "(R5-4 grows as R5-x wires visibility)"
    )
