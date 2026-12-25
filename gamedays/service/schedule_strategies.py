"""Ordered schedule-resolution strategies (Phase 1, #2537).

Replaces the branching in ``signals.py`` with an explicit, ordered registry:
designer template (10) → canvas (20) → legacy (30). The first matching
strategy wins. A failing strategy is logged with its name and the gameinfo
id and finalisation still succeeds; there is deliberately no in-process
counter.
"""

from __future__ import annotations

import logging

from gamedays.management.schedule_update import ScheduleUpdate
from gamedays.models import GamedayDesignerState
from gamedays.service import designer_hooks

logger = logging.getLogger(__name__)

_STRATEGIES: dict[str, tuple] = {}


def register(order, name, applies, resolver):
    """Register (or replace) a strategy; lower `order` wins."""
    _STRATEGIES[name] = (order, applies, resolver)


def _has_canvas(instance) -> bool:
    """Whether the gameday was drawn in the designer.

    A state row alone does not say so: opening a wizard gameday in the
    designer used to leave an empty one, and its bracket then never moved on.
    """
    state = GamedayDesignerState.objects.filter(gameday=instance.gameday).first()
    return state is not None and state.has_canvas


def register_builtins():
    register(
        20,
        "canvas",
        _has_canvas,
        lambda instance: designer_hooks.canvas_progression(instance),
    )
    register(
        30,
        "legacy",
        lambda instance: True,
        lambda instance: ScheduleUpdate(
            instance.gameday_id, instance.gameday.format
        ).update(),
    )


def resolve(instance):
    """Run the first applicable strategy; return its name or ``None``.

    Both the predicate and the resolver run inside the failure guard: the old
    signal had its existence checks inside the broad ``except`` too, so a DB
    error or a raising predicate was logged while finalisation succeeded.
    """
    for name, (order, applies, resolver) in sorted(
        _STRATEGIES.items(), key=lambda item: item[1][0]
    ):
        try:
            matched = applies(instance)
        except Exception:
            logger.exception(
                "schedule resolution failed strategy=%s gameinfo=%s",
                name,
                instance.pk,
            )
            return None
        if not matched:
            continue
        try:
            resolver(instance)
        except Exception:
            logger.exception(
                "schedule resolution failed strategy=%s gameinfo=%s",
                name,
                instance.pk,
            )
        return name
    return None


register_builtins()
