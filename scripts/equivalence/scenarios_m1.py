"""Write scenarios for the M1 live fixes (R0-2, R0-3, R0-5).

Every step here observes one *declared diff* of the M1 PRs; the matching
``intended-m1.json`` declares exactly these steps and nothing else. A scenario
is only registered when the role accounts and ids it needs exist (see
``register``): without credentials its probes are skipped, never faked.
R0-7's signup add/cancel are declared on ``officials-signup`` (scenarios.py);
its window and licence rules are Moodle-session gated, which a Django login
cannot reach, so they are unit-tested only.

Each side of the stage creates its own run-id tagged gameday, like the other
write scenarios, so ref and cand never share state.
"""

from __future__ import annotations

import os

import scenarios
from scenarios import Step

# role -> context key -> environment variable (ids the harness cannot discover)
ENV_IDS = {
    "m1_member_team_id": "LS_AGENT_TEAM_MEMBER_TEAM_ID",
    "m1_manager_team_id": "LS_AGENT_TEAM_MANAGER_TEAM_ID",
    "m1_player_id": "LS_AGENT_M1_PLAYER_ID",
}


def _create(name, capture, date):
    return Step(
        name=name,
        method="POST",
        path="/api/gamedays/",
        json={
            "name": "Equivalence {run_id}",
            "season": "{season_id}",
            "league": "{league_id}",
            "date": date,
            "start": "10:00",
            "format": "6_2",
            "address": "equivalence run {run_id}",
        },
        capture=capture,
        capture_path="id",
    )


_ANY = (200, 201, 302, 403, 404)

# name -> (roles the scenario needs besides staff, context keys, steps)
M1_SCENARIOS = {
    # R0-2: a team member without a Teammanager row no longer gets the buttons.
    "m1-teamdetail-button": (
        ("team_member",),
        ("m1_member_team_id",),
        [
            Step(
                "teamdetail-non-manager",
                "GET",
                "/teammanager/team/{m1_member_team_id}",
                "team_member",
                expect=(200, 302),
            )
        ],
    ),
    # R0-3: drafts are hidden from everyone but staff and the author.
    "m1-draft-hidden": (
        (),
        (),
        [
            _create("create-gameday", "gameday_id", "2030-01-01"),
            Step(
                "draft-retrieve",
                "GET",
                "/api/gamedays/{gameday_id}/",
                "anonymous",
                expect=(200, 404),
            ),
            Step(
                "draft-games",
                "GET",
                "/api/gamedays/{gameday_id}/games/",
                "anonymous",
                expect=(200, 404),
            ),
            Step("draft-list", "GET", "/api/gamedays/", "anonymous", expect=200),
        ],
    ),
    # R0-3 (D15): creating a gameday needs staff or a previous authorship.
    # ref runs before cand on the shared stage database, so a body that *works*
    # would make this account an author on ref and the gate would then pass on
    # cand. An empty body never creates a gameday: ref answers 400 (validation),
    # cand 403 (permission is checked first), and the account stays a non-author.
    # The account must not have authored a gameday in an earlier run either.
    "m1-gameday-create-gate": (
        ("team_manager",),
        (),
        [
            Step(
                "create-as-non-author",
                "POST",
                "/api/gamedays/",
                "team_manager",
                json={},
                expect=(*_ANY, 400),  # ref's designed answer: validation first
            )
        ],
    ),
    # R0-5 (D28): the roster PUT needs staff, the author, or a team on the gameday.
    "m1-roster-gate": (
        ("team_manager",),
        ("m1_manager_team_id",),
        [
            _create("create-gameday", "gameday_id", "2030-01-01"),
            Step(
                "roster-put-outside-team",
                "PUT",
                "/api/passcheck/roster/{m1_manager_team_id}/gameday/{gameday_id}",
                "team_manager",
                json={"roster": [], "official_name": "Ref", "note": ""},
                expect=_ANY,
            ),
        ],
    ),
    # R0-5 (D26 interim): a team account may not approve a transfer. The view
    # answers 403 to a player of another team before the approval check, so the
    # precondition step fails loudly (HTTP 403/404 on both sides) when
    # LS_AGENT_M1_PLAYER_ID is not a player of the team manager's own team.
    "m1-transfer-approval": (
        ("team_manager",),
        ("m1_player_id",),
        [
            Step(
                "transfer-form-reachable",
                "GET",
                "/passcheck/player/{m1_player_id}/transfer/",
                "team_manager",
                expect=(200,),
            ),
            Step(
                "transfer-approve-as-team-account",
                "POST",
                "/passcheck/player/{m1_player_id}/transfer/",
                "team_manager",
                form={"action_type": "approved"},
                expect=_ANY,
                no_redirect=True,
            ),
        ],
    ),
}


def discover_m1_context(environ=None):
    """The ids the harness cannot discover come from the environment."""
    environ = os.environ if environ is None else environ
    context = {}
    for key, variable in ENV_IDS.items():
        raw = environ.get(variable, "").strip()
        if raw.isdigit():
            context[key] = int(raw)
    return context


def register(context, sessions):
    """Register the scenarios whose role accounts and ids exist; return names."""
    context.update(discover_m1_context())
    added = []
    for name, (roles, keys, steps) in M1_SCENARIOS.items():
        if "staff" not in sessions:
            break
        if any(role not in sessions for role in roles):
            continue
        if any(key not in context for key in keys):
            continue
        scenarios.SCENARIOS[name] = steps
        added.append(name)
    return added
