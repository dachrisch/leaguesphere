"""Queryset-level isolation for every model with a ``visible_to`` rule (R5-4).

The route probes in ``test_isolation`` only cover models whose read routes are
already wired. The visibility rules themselves live on querysets (D12), so this
test parametrises over the models that have one, seeds a row in league A and one
in league B, and asserts the same invariants at the rule:

1. an actor of one league never sees the other league's row;
2. the on league's actor sees its own row;
3. the off league's actor sees exactly the all-off baseline;
4. an anonymous actor sees neither non-public row.

``gamedays.Gameday`` is the one rule here that reads the rollout switch, so
invariant 2 fails if the switch is dead. The other rules read grants only --
the switch gates their *views* -- so for them the ON/OFF loop asserts
invariance: turning an area on must not widen the set.
"""

import pytest
from django.apps import apps

from access.service.rollout import set_rollout
from access.tests.isolation.world import VISIBILITY_MODELS, IsolationWorld
from core.authz import Actor, OFF, ON


def reset(world) -> None:
    for league in (world.a, world.b):
        set_rollout(league=league, area="visibility", mode=OFF)


def visible_pks(world, model, side) -> set:
    """The model's visible set for a league admin, on a fresh request cache."""
    actor = world.fresh(world.actor(side))
    return set(model._default_manager.visible_to(actor).values_list("pk", flat=True))


@pytest.mark.query_assertion_exempt(
    "rule sweep: the count is per model and grant shape, the visible set is the property"
)
@pytest.mark.django_db
@pytest.mark.parametrize("label", VISIBILITY_MODELS)
def test_queryset_isolation(label):
    world = IsolationWorld()
    model = apps.get_model(label)
    row_a, row_b = world.rows[label]
    reset(world)
    baseline = {side: visible_pks(world, model, side) for side in "ab"}
    for side in "ab":
        reset(world)
        set_rollout(league=world.league(side), area="visibility", mode=ON)
        other = "b" if side == "a" else "a"
        mine, theirs = (row_a, row_b) if side == "a" else (row_b, row_a)
        own = visible_pks(world, model, side)
        cross = visible_pks(world, model, other)
        # 1 + 2: the on league's row is visible to it, the other's never is
        assert mine.pk in own, (label, side)
        assert theirs.pk not in own, (label, side)
        assert mine.pk not in cross, (label, side)
        # 3: the off league's answer is today's
        assert cross == baseline[other], (label, side)
    # 4: anonymous sees no non-public row
    anonymous = set(
        model._default_manager.visible_to(Actor()).values_list("pk", flat=True)
    )
    assert {row_a.pk, row_b.pk} & anonymous == set()
