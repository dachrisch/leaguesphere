"""Jersey entries are checked against the confirmed passcheck selection (#3199).

The client validates for the official's sake; this is the authoritative rule
the write paths run. A team whose passcheck was confirmed for the gameday may
only record jerseys from its ``PlayerlistGameday`` snapshot -- the jersey worn
on gameday, never the season roster number. A team without a confirmed
passcheck keeps free numeric entry (leagues that do not use the passcheck),
and an entry without a jersey is always allowed.

The snapshot is read through the existing ``roster`` hook and the confirmed
teams through the ``passcheck`` hook, so this module imports neither app --
``gamedays`` stays the hub both write paths already go through.
"""

from __future__ import annotations

from django.utils.translation import gettext as _

from gamedays.models import Gameresult
from gamedays.service import passcheck_hooks, roster_hooks

# The jersey is the only player identity an event carries. Two snapshot rows
# with one number would leave "which player?" unanswerable, so such a write is
# refused instead of guessing (the passcheck flags the duplicate as a data
# problem in the first place).


REFUSED_NOT_IN_SELECTION = "not-in-selection"
REFUSED_AMBIGUOUS = "ambiguous"


class JerseySelectionRefused(Exception):
    """A jersey outside (or ambiguous in) the confirmed passcheck selection.

    A client error, not a server failure: both write paths answer it with a
    ``400`` and the fixed translated detail from :func:`refusal_detail`, and
    nothing is written. ``reason``, ``jersey`` and ``team`` are the structured
    form; the message text is for the server log only (CodeQL
    py/stack-trace-exposure).
    """

    def __init__(self, message, *, reason, jersey, team):
        super().__init__(message)
        self.reason = reason
        self.jersey = jersey
        self.team = team


def refusal_detail(error: JerseySelectionRefused) -> str:
    """The fixed translated detail for a refusal (never the raw message)."""
    if error.reason == REFUSED_AMBIGUOUS:
        template = _("gamedays.api.jersey_ambiguous_in_passcheck_selection")
    else:
        template = _("gamedays.api.jersey_not_in_passcheck_selection")
    return template % {"jersey": error.jersey, "team": error.team}


def team_ids_by_side(game) -> dict[str, int]:
    """``{"home": team_id, "away": team_id}`` for the teams that play."""

    rows = Gameresult.objects.filter(gameinfo=game, team__isnull=False).values_list(
        "isHome", "team_id"
    )
    return {("home" if is_home else "away"): team_id for is_home, team_id in rows}


def _opposite(side: str) -> str:
    return "away" if side == "home" else "home"


def event_claims(game, values):
    """``(team_id, jersey)`` claims of event envelopes.

    The event's own jersey belongs to the side it names. The payload's
    ``qb`` is the passer of that same side; ``payload.defense.player`` is the
    defender, so the *other* team. Only integer jerseys are claims: an entry
    without a number ("Ohne Nummer", a whole-team score) stays allowed.

    The game's teams are read lazily, on the first event that names a side,
    so a period marker or another team-less event costs no query.
    """

    teams: dict[str, int] | None = None
    for value in values:
        side = value.side
        if side not in ("home", "away"):
            continue
        if teams is None:
            teams = team_ids_by_side(game)
        team_id = teams.get(side)
        if team_id is None:
            continue
        if isinstance(value.player, int) and not isinstance(value.player, bool):
            yield team_id, value.player
        payload = value.payload or {}
        qb = payload.get("qb")
        if isinstance(qb, int) and not isinstance(qb, bool):
            yield team_id, qb
        defense = payload.get("defense")
        if isinstance(defense, dict):
            defender = defense.get("player")
            other = teams.get(_opposite(side))
            if (
                other is not None
                and isinstance(defender, int)
                and not isinstance(defender, bool)
            ):
                yield other, defender


def claims_from_legacy(entries, team_id):
    """``(team_id, jersey)`` claims of a legacy ``event`` list.

    One legacy submission names one team, so every entry's number belongs to
    that team. The number is coerced exactly like the row the legacy writer
    stores (``GameLogCreator._coerce_player``), so a garbage text is no claim
    and can never be rejected for a number that is never written.
    """

    from gamedays.service.gamelog import GameLogCreator

    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        jersey = GameLogCreator._coerce_player(entry.get("player"))
        if jersey is not None:
            yield team_id, jersey


def validate_jerseys(game, claims) -> None:
    """Refuse a jersey outside the team's confirmed passcheck selection.

    ``claims`` is an iterable of ``(team_id, jersey)``. One query reads the
    confirmed teams and, when any of the named teams is confirmed, one more
    reads the gameday snapshot. A write without a jersey claim queries nothing.
    """

    claims = [
        (team_id, jersey)
        for team_id, jersey in claims
        if team_id is not None and jersey is not None
    ]
    if not claims:
        return
    named = {team_id for team_id, _jersey in claims}
    confirmed = passcheck_hooks.verified_team_ids(game.gameday_id, named)
    if not confirmed:
        return
    counts: dict[int, dict[int, int]] = {}
    for row in roster_hooks.roster_rows(game.gameday_id, confirmed, game.gameday.date):
        per_team = counts.setdefault(row.playerlist.team_id, {})
        per_team[row.gameday_jersey] = per_team.get(row.gameday_jersey, 0) + 1
    names = dict(
        Gameresult.objects.filter(gameinfo=game, team_id__in=confirmed)
        .values_list("team_id", "team__description")
        .order_by("pk")
    )
    for team_id, jersey in claims:
        if team_id not in confirmed:
            continue
        team_name = names.get(team_id, "")
        found = counts.get(team_id, {}).get(jersey, 0)
        if found == 0:
            raise JerseySelectionRefused(
                _("gamedays.api.jersey_not_in_passcheck_selection")
                % {"jersey": jersey, "team": team_name},
                reason=REFUSED_NOT_IN_SELECTION,
                jersey=jersey,
                team=team_name,
            )
        if found > 1:
            raise JerseySelectionRefused(
                _("gamedays.api.jersey_ambiguous_in_passcheck_selection")
                % {"jersey": jersey, "team": team_name},
                reason=REFUSED_AMBIGUOUS,
                jersey=jersey,
                team=team_name,
            )
