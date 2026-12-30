"""The explicit catalog of notification kinds (D1, D3).

Adding a notification means adding an entry here, its ``de``/``en`` texts in
``notifications/locale`` and a call to ``notifications.service.notify()``.
Unknown kinds are refused: game, score and liveticker messages stay Web Push.

Each kind declares:

- its category (the unit of the user's email switch, D4),
- the parameters its texts may use (ids and display names, never secrets),
- whether a user's email defaults to on (``email``); in-app is always on,
- its title and body as gettext keys. The title is also the email subject.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Tuple

from django.utils.translation import gettext_lazy as _

ACCESS = "access"
ROSTER = "roster"
DBACCESS = "dbaccess"
TEAM = "team"
GAMEDAY = "gameday"

CATEGORIES: Tuple[str, ...] = (ACCESS, ROSTER, DBACCESS, TEAM, GAMEDAY)

CATEGORY_LABELS = {
    ACCESS: _("notifications.category.access"),
    ROSTER: _("notifications.category.roster"),
    DBACCESS: _("notifications.category.dbaccess"),
    TEAM: _("notifications.category.team"),
    GAMEDAY: _("notifications.category.gameday"),
}


class UnknownKind(ValueError):
    """The kind is not in the catalog."""


class InvalidParams(ValueError):
    """A kind was called without one of its declared parameters, or with extras."""


@dataclass(frozen=True)
class Kind:
    name: str
    category: str
    params: Tuple[str, ...]
    email: bool
    title: Any
    body: Any


KINDS: Dict[str, Kind] = {}


def _entry(
    name,
    *,
    category,
    params,
    email,
    title,
    body,
):
    KINDS[name] = Kind(
        name=name,
        category=category,
        params=params,
        email=email,
        title=title,
        body=body,
    )


_entry(
    "access.request_created",
    category=ACCESS,
    params=("requester", "right", "scope"),
    email=True,
    title=_("notifications.kind.access_request_created.title"),
    body=_("notifications.kind.access_request_created.body"),
)
_entry(
    "access.request_approved",
    category=ACCESS,
    params=("right", "scope"),
    email=True,
    title=_("notifications.kind.access_request_approved.title"),
    body=_("notifications.kind.access_request_approved.body"),
)
_entry(
    "access.request_denied",
    category=ACCESS,
    params=("right", "scope"),
    email=True,
    title=_("notifications.kind.access_request_denied.title"),
    body=_("notifications.kind.access_request_denied.body"),
)
_entry(
    "roster.transfer_requested",
    category=ROSTER,
    params=("player", "current_team", "new_team"),
    email=False,
    title=_("notifications.kind.roster_transfer_requested.title"),
    body=_("notifications.kind.roster_transfer_requested.body"),
)
_entry(
    "roster.transfer_approved",
    category=ROSTER,
    params=("player", "current_team", "new_team"),
    email=True,
    title=_("notifications.kind.roster_transfer_approved.title"),
    body=_("notifications.kind.roster_transfer_approved.body"),
)
_entry(
    "roster.transfer_rejected",
    category=ROSTER,
    params=("player", "current_team", "new_team"),
    email=True,
    title=_("notifications.kind.roster_transfer_rejected.title"),
    body=_("notifications.kind.roster_transfer_rejected.body"),
)
_entry(
    "roster.change_requested",
    category=ROSTER,
    params=("player", "team"),
    email=False,
    title=_("notifications.kind.roster_change_requested.title"),
    body=_("notifications.kind.roster_change_requested.body"),
)
_entry(
    "roster.change_approved",
    category=ROSTER,
    params=("player", "team"),
    email=True,
    title=_("notifications.kind.roster_change_approved.title"),
    body=_("notifications.kind.roster_change_approved.body"),
)
_entry(
    "roster.change_rejected",
    category=ROSTER,
    params=("player", "team"),
    email=True,
    title=_("notifications.kind.roster_change_rejected.title"),
    body=_("notifications.kind.roster_change_rejected.body"),
)
_entry(
    "dbaccess.request_created",
    category=DBACCESS,
    params=("requester", "tables"),
    email=True,
    title=_("notifications.kind.dbaccess_request_created.title"),
    body=_("notifications.kind.dbaccess_request_created.body"),
)
_entry(
    "dbaccess.request_approved",
    category=DBACCESS,
    params=("tables",),
    email=True,
    title=_("notifications.kind.dbaccess_request_approved.title"),
    body=_("notifications.kind.dbaccess_request_approved.body"),
)
_entry(
    "dbaccess.request_rejected",
    category=DBACCESS,
    params=("tables",),
    email=True,
    title=_("notifications.kind.dbaccess_request_rejected.title"),
    body=_("notifications.kind.dbaccess_request_rejected.body"),
)
_entry(
    "team.leave_rename_requested",
    category=TEAM,
    params=("team",),
    email=True,
    title=_("notifications.kind.team_leave_rename_requested.title"),
    body=_("notifications.kind.team_leave_rename_requested.body"),
)
_entry(
    "team.leave_rename_approved",
    category=TEAM,
    params=("team",),
    email=True,
    title=_("notifications.kind.team_leave_rename_approved.title"),
    body=_("notifications.kind.team_leave_rename_approved.body"),
)
_entry(
    "team.leave_rename_rejected",
    category=TEAM,
    params=("team",),
    email=True,
    title=_("notifications.kind.team_leave_rename_rejected.title"),
    body=_("notifications.kind.team_leave_rename_rejected.body"),
)
_entry(
    "gameday.team_application_created",
    category=GAMEDAY,
    params=("team", "gameday"),
    email=False,
    title=_("notifications.kind.gameday_team_application_created.title"),
    body=_("notifications.kind.gameday_team_application_created.body"),
)


def get_kind(name: str) -> Kind:
    try:
        return KINDS[name]
    except KeyError:
        raise UnknownKind(f"unknown notification kind: {name}") from None


def validate_params(kind: Kind, params: Dict[str, Any]) -> Dict[str, Any]:
    """Reject missing or undeclared parameters (a programming error)."""
    supplied = set(params or {})
    declared = set(kind.params)
    missing = sorted(declared - supplied)
    extra = sorted(supplied - declared)
    if missing or extra:
        details = []
        if missing:
            details.append(f"missing {', '.join(missing)}")
        if extra:
            details.append(f"unexpected {', '.join(extra)}")
        raise InvalidParams(f"{kind.name}: {'; '.join(details)}")
    return dict(params)


def kinds_in_category(category: str) -> Tuple[Kind, ...]:
    return tuple(k for k in KINDS.values() if k.category == category)


def category_default(category: str):
    """The category's default email state: True/False, or None when mixed.

    A category switch overrides the single kind's default either way (D4); a
    mixed category is shown as "per occasion" until the user chooses.
    """
    defaults = {k.email for k in kinds_in_category(category)}
    if defaults == {True}:
        return True
    if defaults == {False}:
        return False
    return None
