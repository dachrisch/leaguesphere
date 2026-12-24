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

from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

RosterReaderFn = Callable[..., Any]

_reader: Optional[Any] = None
_club_reader: Optional[Any] = None


class RosterPortNotRegistered(RuntimeError):
    """No roster reader is registered (wiring is missing, not data)."""


class BannedPlayerSelected(RuntimeError):
    """A gameday selection includes a player banned on that gameday's date.

    Raised by the registered writer (roster) so passcheck can refuse the write
    and show the ban message without importing roster.

    ``entries`` is the structured, client-safe form of the same refusal --
    ``(player_name, ban_message)`` pairs -- while the exception text is for
    the server log only: an API response must never forward ``str(error)``
    (CodeQL py/stack-trace-exposure).
    """

    def __init__(self, message, *, entries=()):
        super().__init__(message)
        self.entries = tuple(entries)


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

    Each row carries the roster entry id (``id``), the player id
    (``player__id``), the player identity (name, pass number, sex, year of
    birth), the roster jersey and the gameday jersey, ``is_selected`` for this
    gameday, the join/leave dates, and -- for every league id in
    ``count_league_ids`` -- that league's gameday count for the player as a
    string key, excluding ``gameday_id`` itself.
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


def active_bans(
    team_id: int, on_date, player_ids: Optional[Iterable[int]] = None
) -> Dict[int, str]:
    """The players of ``team_id`` banned on ``on_date``: player id -> message.

    ``player_ids`` narrows it to those players. The message is display text
    ("Gesperrt bis … (§60a). Erster spielberechtigter Spieltag: …").
    """
    return _registered().active_bans(
        team_id, on_date, None if player_ids is None else tuple(player_ids)
    )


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


def set_sideline_presence(
    team_ids: Iterable[int],
    gameday_id: int,
    entries: Iterable[Dict[str, Any]],
) -> None:
    """Replace the sideline presence of ``team_ids`` for ``gameday_id``.

    ``entries`` are ``{"id": playerlist id, "present": bool}``. Called by
    passcheck's verification PUT, so the write inherits its gate; the roster
    side refuses a banned entry with ``BannedPlayerSelected``.
    """
    _registered().set_sideline_presence(tuple(team_ids), gameday_id, list(entries))


# -- club and eligibility direction ------------------------------------------
#
# ``TransferClassifier`` (roster, Phase 4) asks two questions: are two teams
# one Verein (``Team.club``, gamedays), and does an ``EligibilityRule``
# (passcheck) allow an upward move between two leagues? Passcheck registers
# the answers here (``PasscheckConfig.ready``), so roster reads them through
# the port instead of importing its sibling.


class ClubReaderNotRegistered(RuntimeError):
    """No club reader is registered (wiring is missing, not data)."""


def register_club_reader(reader) -> None:
    """Install the club/eligibility reader. The last registration wins."""
    global _club_reader
    _club_reader = reader


def unregister_club_reader() -> None:
    """Remove the club reader (tests)."""
    global _club_reader
    _club_reader = None


def club_reader_registered() -> bool:
    return _club_reader is not None


def _registered_club() -> Any:
    if _club_reader is None:
        raise ClubReaderNotRegistered(
            "no club reader registered: make sure 'passcheck' is in "
            "INSTALLED_APPS and PasscheckConfig.ready() runs"
        )
    return _club_reader


class ClubGroups(dict):
    """Verein groups plus the SG membership read in the same query.

    Behaves as the plain ``{team_id: group_id}`` mapping the port always
    returned; ``club_by_team`` and ``sg_clubs`` carry the facts the register
    classifier's explicit SG-loan rule needs without a second query.
    """

    def __init__(self, groups, club_by_team, sg_clubs):
        super().__init__(groups)
        self.club_by_team = club_by_team
        self.sg_clubs = sg_clubs


def club_groups(team_ids: Iterable[int]) -> Dict[int, int]:
    """Verein group per team id: the smallest team id of its club group.

    Club membership (``Team.club``) is the source of truth; a team without a
    club is its own group. Membership is transitive by design: the two ends of
    a club always answer one group, even where the old pairwise relationship
    edges could have split a chain. One query for all requested teams, so the
    transfer classifier stays flat.
    """
    return _registered_club().club_groups(tuple(team_ids))


def upward_pairs(
    from_league_ids: Iterable[int], to_league_ids: Iterable[int]
) -> Set[Tuple[int, int]]:
    """``(lower league, higher league)`` pairs an ``EligibilityRule`` allows.

    ``EligibilityRule(league=X, eligible_in=Y)`` means a player of league Y may
    move up into X, so the pair is ``(Y, X)``. One query for both sets.
    """
    return _registered_club().upward_pairs(tuple(from_league_ids), tuple(to_league_ids))
