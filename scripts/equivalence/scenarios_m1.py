"""Write scenarios for the M1 live fixes (R0-2, R0-3, R0-5, R0-7).

Every step here observes one *declared diff* of the M1 PRs; the matching
``intended-m1.json`` declares exactly these steps and nothing else. A scenario
is only registered when the role accounts and ids it needs exist (see
``register``): without credentials its probes are skipped, never faked.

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
_SIGNUP = "/officials/gameday/sign-up/{gameday_id}/add/"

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
    "m1-gameday-create-gate": (
        ("team_manager",),
        (),
        [
            Step(
                "create-as-non-author",
                "POST",
                "/api/gamedays/",
                "team_manager",
                json={
                    "name": "Equivalence {run_id}",
                    "season": "{season_id}",
                    "league": "{league_id}",
                    "date": "2030-01-01",
                    "start": "10:00",
                    "format": "6_2",
                    "address": "equivalence run {run_id}",
                },
                expect=_ANY,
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
    # R0-5 (D26 interim): a team account may not approve a transfer.
    "m1-transfer-approval": (
        ("team_manager",),
        ("m1_player_id",),
        [
            Step(
                "transfer-approve-as-team-account",
                "POST",
                "/passcheck/player/{m1_player_id}/transfer/",
                "team_manager",
                form={"action_type": "approved"},
                expect=_ANY,
                no_redirect=True,
            )
        ],
    ),
    # R0-7 (D43): the signup closes on the gameday's date.
    "m1-signup-window": (
        ("official",),
        (),
        [
            _create("create-past-gameday", "gameday_id", "2020-01-01"),
            Step(
                "signup-add-past",
                "POST",
                _SIGNUP,
                "official",
                expect=(302,),
                form={},
                no_redirect=True,
            ),
            Step(
                "signup-list-after-past",
                "GET",
                "/officials/gameday/sign-up/",
                "official",
                expect=(200, 302),
            ),
        ],
    ),
    # R0-7 (D47): the official needs a licence valid on the gameday's date.
    "m1-signup-licence": (
        ("official_unlicensed",),
        (),
        [
            _create("create-gameday", "gameday_id", "2030-01-01"),
            Step(
                "signup-add-unlicensed",
                "POST",
                _SIGNUP,
                "official_unlicensed",
                expect=(302,),
                form={},
                no_redirect=True,
            ),
            Step(
                "signup-list-after-unlicensed",
                "GET",
                "/officials/gameday/sign-up/",
                "official_unlicensed",
                expect=(200, 302),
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
