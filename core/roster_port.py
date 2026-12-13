"""The roster port: lower layers ask for roster data without importing ``roster``.

``roster`` registers its reader in ``RosterConfig.ready()``. ``passcheck`` imports
only this module -- never ``roster`` -- so the two apps stay siblings in
``.importlinter`` while verification still reads the roster the management UI
writes.

The row shape is the *transitional* contract: it is the dict today's serializers
consume (``player__person__first_name``, ``gameday_jersey``, ...), so the
verification wire format did not change when ownership moved. The port itself
stays after the cutover: passcheck and roster are siblings in ``.importlinter``,
so this module is the boundary between them, not scaffolding. Phase C removed
only passcheck's frozen tables and its fallback, never the port.

An unregistered port raises ``RosterPortNotRegistered``: a missing
``INSTALLED_APPS`` entry or ``ready()`` wiring must fail loudly, never serve an
empty roster.
"""

from typing import Any, Callable, Dict, Iterable, List, Optional

RosterReaderFn = Callable[..., Any]

_reader: Optional[Any] = None


class RosterPortNotRegistered(RuntimeError):
    """No roster reader is registered (wiring is missing, not data)."""


def register_roster_reader(reader) -> None:
    """Install the reader. The last registration wins (``ready()`` may rerun)."""
    global _reader
    _reader = reader


def unregister_roster_reader() -> None:
    """Remove the reader (tests)."""
    global _reader
    _reader = None


def reader_registered() -> bool:
    return _reader is not None


def _registered() -> Any:
    if _reader is None:
        raise RosterPortNotRegistered(
            "no roster reader registered: add 'roster' to INSTALLED_APPS and "
            "make sure RosterConfig.ready() runs"
        )
    return _reader


def roster_for_gameday(
    team_id: int,
    gameday_id: int,
    count_league_ids: Iterable[int] = (),
    on_date=None,
) -> List[Dict[str, Any]]:
    """The team's players available on ``gameday_id``, with the verification inputs.

    Each row carries the player identity (name, pass number, sex, year of birth),
    the roster jersey and the gameday jersey, ``is_selected`` for this gameday,
    the join/leave dates, and -- for every league id in ``count_league_ids`` --
    that league's gameday count for the player as a string key, excluding
    ``gameday_id`` itself.
    """
    return _registered().roster_for_gameday(
        team_id,
        gameday_id,
        count_league_ids=tuple(count_league_ids),
        on_date=on_date,
    )


def player_gamedays(player_id: int) -> Dict[str, Any]:
    """Every gameday a roster entry played, grouped by league."""
    return _registered().player_gamedays(player_id)


def set_gameday_selection(
    team_ids: Iterable[int],
    gameday_id: int,
    selections: Iterable[Dict[str, Any]],
    actor=None,
) -> None:
    """Replace the participation rows of ``team_ids`` for ``gameday_id``.

    ``selections`` are ``{"id": playerlist id, "jersey_number": int}`` entries --
    the shape passcheck's verification PUT already receives. ``team_ids`` is the
    full set to clear: verification widens it to the team's related teams, and
    that relationship is passcheck's data, so the caller passes it in.
    """
    _registered().set_gameday_selection(
        tuple(team_ids), gameday_id, list(selections), actor=actor
    )
