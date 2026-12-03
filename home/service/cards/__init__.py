"""Home page cards.

- ``builders`` holds the **pure** card builders (no ORM, no template logic).
- ``providers`` holds the role providers that query and assemble the context
  for one role (team -> official -> staff -> guest, first match wins).

``from home.service.cards import <card builder>`` keeps working: the names are
re-exported here.
"""

from .builders import (
    SEVERITY_DANGER,
    SEVERITY_INFO,
    SEVERITY_OK,
    SEVERITY_TEXT,
    SEVERITY_WARNING,
    info_card,
    last_gameday_summary_card,
    next_gameday_card,
    officials_ready_card,
    official_licence_card,
    official_next_signup_card,
    official_open_results_card,
    pending_transfers_card,
    roster_checks_card,
    staff_gameday_nudge_card,
    staff_readiness_card,
    staff_review_card,
    table_delta_card,
)

__all__ = [
    "SEVERITY_DANGER",
    "SEVERITY_INFO",
    "SEVERITY_OK",
    "SEVERITY_TEXT",
    "SEVERITY_WARNING",
    "info_card",
    "last_gameday_summary_card",
    "next_gameday_card",
    "officials_ready_card",
    "official_licence_card",
    "official_next_signup_card",
    "official_open_results_card",
    "pending_transfers_card",
    "roster_checks_card",
    "staff_gameday_nudge_card",
    "staff_readiness_card",
    "staff_review_card",
    "table_delta_card",
]
