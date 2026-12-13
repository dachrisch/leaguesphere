"""Who may see a team's roster (D12, R36, R5-2).

``visible_team_ids`` is the one implementation of the roster visibility rule.
It lives in ``gamedays`` because the rule needs the league -> team expansion
(``gamedays.service.season.teams_currently_in``, R4-3) and both siblings that
filter on it — ``passcheck`` (pass checks by team) and ``roster`` (the roster
tables) — import ``gamedays`` downward. Keeping it in either sibling would force
the other to import across the ``passcheck | roster`` boundary or copy a
security rule.
"""

from core.authz import scopes_for
from gamedays.service.season import teams_currently_in


def visible_team_ids(actor):
    """The teams whose rosters/players ``actor`` may see (D12, R36, R5-2).

    ``None`` means every team (a platform grant). Otherwise the teams the actor
    holds ``roster.read`` on, plus, for each league it administers, the teams
    whose **current league** is that league (D10/D32, read once per league by
    ``gamedays.service.season.teams_currently_in``; R4-3 owns that rule).

    The set is ``roster.read`` only: a SCOREKEEPER or a signed-up referee holds
    ``passcheck.read`` on a *game*, not on a team, so they read pass checks
    through ``can()`` (D30/D35) and get the empty set here — this is the roster
    visibility, not the whole pass-check visibility.

    Cost: the grants (cached on the actor) and one query per grant league; it
    never grows with the number of teams or players. An actor without a grant
    gets the empty set.
    """
    scopes = scopes_for(actor, "roster.read")
    if scopes.platform:
        return None
    ids = set(scopes.team_ids)
    for league_id in scopes.league_ids:
        ids.update(teams_currently_in(league_id).values_list("pk", flat=True))
    return frozenset(ids)
