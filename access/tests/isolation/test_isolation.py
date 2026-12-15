"""The generative isolation suite (R5-4, R53/R57).

One case per tenancy-matrix row (``cases.CASES``), each seeded with one row in
league A and one in league B. Every probe runs in three rollout layouts:

- ``off``: no league has the area on -- the baseline, today's behaviour;
- ``A on``: only league A is on;
- ``B on``: only league B is on.

Invariants (X3: invisible is 404, visible-but-forbidden is 403):

1. **Tenant isolation, always**: an actor of one league never sees the other
   league's non-public row, whatever the switches say.
2. **The on league is served**: with its league on, an actor shows its own
   row (a list contains the marker; a detail does not answer 404).
3. **The off league is today**: for the actor of the league that is off, every
   probe answer (status and visibility) equals the all-off baseline -- no new
   denials, no new reads.

The suite is parametrised from the matrix, not from a hand-written model list:
a tenant-scoped row with a visibility rule must have a case, and a row without
one is reported as skipped by ``test_every_visibility_rule_is_covered``.
"""

from dataclasses import dataclass

import pytest
from django.test import Client

from access.service.rollout import set_rollout
from access.tests.isolation.cases import CASES
from access.tests.isolation.matrix import league_rows, skipped_rows
from access.tests.isolation.world import IsolationWorld
from core.authz import OFF, ON


@dataclass(frozen=True)
class Seen:
    """What one request showed: the status, and whether the row was visible."""

    status: int
    marker: bool


def observe(world, probe, actor, target) -> Seen:
    """Request ``target``'s row as ``actor``'s league admin."""
    client = Client()
    client.force_login(world.actor(actor).user)
    response = client.get(probe.url(world, target))
    text = probe.marker(world, target)
    if probe.detail:
        return Seen(response.status_code, response.status_code != 404)
    body = response.content.decode(errors="replace")
    return Seen(response.status_code, text in body)


def observed(world, probe) -> dict:
    """The 2x2 matrix: every actor requesting every league's row."""
    return {
        (actor, target): observe(world, probe, actor, target)
        for actor in "ab"
        for target in "ab"
    }


def reset(world, area="visibility") -> None:
    for league in (world.a, world.b):
        set_rollout(league=league, area=area, mode=OFF)


@pytest.mark.query_assertion_exempt(
    "route sweep: each probe's count belongs to the view, isolation is the property"
)
@pytest.mark.django_db
@pytest.mark.parametrize("label", sorted(CASES), ids=sorted(CASES))
def test_isolation(label):
    world = IsolationWorld()
    case = CASES[label]
    for probe in case.probes:
        reset(world, case.area)
        baseline = observed(world, probe)
        assert not baseline[("a", "b")].marker, (probe.name, "baseline", baseline)
        assert not baseline[("b", "a")].marker, (probe.name, "baseline", baseline)
        for side in "ab":
            reset(world, case.area)
            set_rollout(league=world.league(side), area=case.area, mode=ON)
            now = observed(world, probe)
            other = "b" if side == "a" else "a"
            # 1. tenant isolation, whatever the switches say
            assert not now[("a", "b")].marker, (probe.name, side, now)
            assert not now[("b", "a")].marker, (probe.name, side, now)
            # 2. the on league's own row is served
            assert now[(side, side)].marker, (probe.name, side, now)
            # 3. the off league behaves exactly as today
            for target in "ab":
                assert now[(other, target)] == baseline[(other, target)], (
                    probe.name,
                    side,
                    other,
                    target,
                )


@pytest.mark.query_assertion_exempt(
    "two rule evaluations, not a route: the switch's effect is the property"
)
@pytest.mark.django_db
def test_the_switch_is_not_dead():
    """Regression guard: a no-op rollout switch must fail here.

    The isolation assertions only mean something if turning a league on
    actually changes what its actor sees. This pins the one rule the suite
    exercises through the switch: with the area off, a league admin does not
    see their league's draft; with it on, they do (each lookup a fresh request
    cache, as in a real request).
    """
    from gamedays.models import Gameday

    world = IsolationWorld()
    reset(world)
    off = set(
        Gameday.objects.visible_to(world.fresh(world.la_a)).values_list("pk", flat=True)
    )
    set_rollout(league=world.a, area="visibility", mode=ON)
    on = set(
        Gameday.objects.visible_to(world.fresh(world.la_a)).values_list("pk", flat=True)
    )
    assert world.draft_a.pk not in off
    assert world.draft_a.pk in on


def test_every_visibility_rule_is_covered():
    """Every tenant-scoped matrix row is either probed or explained.

    This is what makes the suite generative: a model that gains a
    ``visible_to`` rule fails here until it is seeded and probed (or its
    concrete gap is written down in ``cases.SKIPS``), instead of silently
    leaving the suite green and blind. Rows with no rule yet get the generic
    reason from ``skip_reason``.
    """
    from access.tests.isolation.cases import skip_reason

    unexplained = [row.label for row in league_rows() if row.label not in CASES]
    missing = [label for label in unexplained if skip_reason(label) is None]
    assert not missing, missing


def test_skipped_rows_are_documented():
    """Every matrix row the suite does not parametrise names its reason."""
    from access.tests.isolation.cases import skip_reason

    skipped = skipped_rows()
    for row in league_rows():
        if row.label in CASES:
            continue
        assert skip_reason(row.label) or row.label in skipped, row.label
