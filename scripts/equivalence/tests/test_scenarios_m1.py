"""The M1 scenarios and ``intended-m1.json`` must declare the same steps."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import scenarios  # noqa: E402
import scenarios_m1  # noqa: E402
from diff import Diff  # noqa: E402
from report import split_intended  # noqa: E402

INTENDED = json.loads(
    (Path(__file__).resolve().parents[1] / "intended-m1.json").read_text()
)
SETUP = {"create-gameday", "transfer-form-reachable"}
ALL_ROLES = {
    "staff",
    "team_member",
    "team_manager",
    "official",
}
FULL_CONTEXT = {
    "season_id": 1,
    "league_id": 1,
    "m1_member_team_id": 2,
    "m1_manager_team_id": 3,
    "m1_player_id": 4,
}


def _observed_steps():
    """Every step whose response differs between ref and cand.

    The gameday-creating steps are setup, and the ``signup-add-*`` POSTs answer 302 on
    both sides: their effect is observed by the sign-up list read afterwards.
    """
    observed = set()
    for name, (_, _, steps) in scenarios_m1.M1_SCENARIOS.items():
        for step in steps:
            if step.name not in SETUP and not step.name.startswith("signup-add-"):
                observed.add(f"{name}:{step.name}")
    return observed


def test_intended_file_declares_exactly_the_m1_steps():
    declared = {key for key in INTENDED if key.startswith("m1-")}
    assert declared == _observed_steps()


def test_signup_diffs_are_declared_on_the_existing_signup_scenario():
    assert INTENDED["officials-signup:signup-add"] == ["status"]
    assert INTENDED["officials-signup:signup-add-get"] == ["status"]
    step_names = {step.name for step in scenarios.SCENARIOS["officials-signup"]}
    assert {"signup-add", "signup-add-get"} <= step_names


def test_nothing_but_m1_diffs_is_declared():
    list_probes = {"gameday-list-api", "gameday-list-page", "root"}  # R0-3 drafts
    assert all(
        key.startswith("m1-")
        or key.startswith("officials-signup:")
        or key in list_probes
        for key in INTENDED
    )


def test_every_scenario_needs_only_known_roles_and_ids():
    for roles, keys, _ in scenarios_m1.M1_SCENARIOS.values():
        assert set(roles) <= ALL_ROLES
        assert set(keys) <= set(scenarios_m1.ENV_IDS)


def test_register_adds_a_scenario_only_when_its_accounts_and_ids_exist(monkeypatch):
    monkeypatch.setattr(scenarios, "SCENARIOS", dict(scenarios.SCENARIOS))
    for variable in scenarios_m1.ENV_IDS.values():
        monkeypatch.delenv(variable, raising=False)
    sessions = {role: object() for role in ALL_ROLES}
    added = scenarios_m1.register({"season_id": 1, "league_id": 1}, sessions)
    # no ids in the environment: only the scenarios that need none
    assert set(added) == {"m1-draft-hidden", "m1-gameday-create-gate"}
    assert "m1-transfer-approval" not in scenarios.SCENARIOS


def test_register_with_every_account_and_id_adds_everything(monkeypatch):
    monkeypatch.setattr(scenarios, "SCENARIOS", dict(scenarios.SCENARIOS))
    for key, variable in scenarios_m1.ENV_IDS.items():
        monkeypatch.setenv(variable, str(FULL_CONTEXT[key]))
    sessions = {role: object() for role in ALL_ROLES}
    added = scenarios_m1.register(dict(FULL_CONTEXT), sessions)
    assert set(added) == set(scenarios_m1.M1_SCENARIOS)


def test_register_without_staff_adds_nothing():
    assert scenarios_m1.register({}, {"official": object()}) == []


def test_unset_or_non_numeric_ids_are_ignored():
    assert scenarios_m1.discover_m1_context({"LS_AGENT_M1_PLAYER_ID": "x"}) == {}
    assert scenarios_m1.discover_m1_context({"LS_AGENT_M1_PLAYER_ID": " 7 "}) == {
        "m1_player_id": 7
    }


def test_declared_prefix_matches_html_lines_and_list_rows_but_nothing_else():
    diffs = {
        "m1-draft-hidden:draft-list": [
            Diff("$.count", "value"),
            Diff("$.results[]", "length"),
            Diff("$.results[2].name", "value"),
            Diff("$.next", "value"),
        ],
        "m1-teamdetail-button:teamdetail-non-manager": [Diff("line 41", "line")],
    }
    intended, unexplained = split_intended(diffs, INTENDED)
    assert [d.path for d in intended["m1-draft-hidden:draft-list"]] == [
        "$.count",
        "$.results[]",
        "$.results[2].name",
    ]
    assert [d.path for d in unexplained["m1-draft-hidden:draft-list"]] == ["$.next"]
    assert "m1-teamdetail-button:teamdetail-non-manager" in intended
    assert "m1-teamdetail-button:teamdetail-non-manager" not in unexplained


def test_a_status_diff_on_an_undeclared_step_stays_unexplained():
    diffs = {"m1-draft-hidden:draft-list": [Diff("status", "value")]}
    _, unexplained = split_intended(diffs, INTENDED)
    assert unexplained


def test_the_moodle_gated_signup_rules_have_no_scenario_and_no_declaration():
    assert not any(
        "signup-window" in name or "signup-licence" in name
        for name in scenarios_m1.M1_SCENARIOS
    )
    assert not any(
        "signup-window" in key or "signup-licence" in key for key in INTENDED
    )


def test_signup_steps_do_not_follow_the_login_redirect():
    steps = {s.name: s for s in scenarios.SCENARIOS["officials-signup"]}
    assert steps["signup-add"].no_redirect
    assert steps["signup-add-get"].no_redirect


def test_a_step_that_expects_a_redirect_but_not_a_200_does_not_follow_it(monkeypatch):
    """A followed redirect lands on a 200 page: outside such an ``expect``,
    ``run_scenario`` raises and the runner drops the whole scenario."""
    monkeypatch.setattr(scenarios, "SCENARIOS", dict(scenarios.SCENARIOS))
    scenarios_m1.register(dict(FULL_CONTEXT), {role: object() for role in ALL_ROLES})
    for name, steps in scenarios.SCENARIOS.items():
        for step in steps:
            expected = step.expect if isinstance(step.expect, tuple) else (step.expect,)
            if any(code in (301, 302, 303, 307, 308) for code in expected):
                assert step.no_redirect or 200 in expected, f"{name}:{step.name}"


def test_an_empty_create_body_never_creates_a_gameday():
    steps = scenarios_m1.M1_SCENARIOS["m1-gameday-create-gate"][2]
    assert steps[0].json == {}


def test_the_status_following_body_diffs_are_declared_for_the_three_steps():
    for key in (
        "m1-draft-hidden:draft-retrieve",
        "m1-draft-hidden:draft-games",
        "m1-roster-gate:roster-put-outside-team",
    ):
        diffs = {
            key: [Diff("status", "value"), Diff("$", "type"), Diff("$.detail", "value")]
        }
        _, unexplained = split_intended(diffs, INTENDED)
        assert not unexplained


def test_register_skips_a_scenario_whose_role_account_is_missing(monkeypatch):
    monkeypatch.setattr(scenarios, "SCENARIOS", dict(scenarios.SCENARIOS))
    for key, variable in scenarios_m1.ENV_IDS.items():
        monkeypatch.setenv(variable, str(FULL_CONTEXT[key]))
    added = scenarios_m1.register(dict(FULL_CONTEXT), {"staff": object()})
    assert added == ["m1-draft-hidden"]


def test_the_create_gate_step_accepts_the_designed_400_on_ref():
    step = scenarios_m1.M1_SCENARIOS["m1-gameday-create-gate"][2][0]
    assert 400 in step.expect
    others = [
        s
        for name, (_, _, steps) in scenarios_m1.M1_SCENARIOS.items()
        for s in steps
        if s is not step and s.method in ("POST", "PUT")
    ]
    assert all(400 not in s.expect for s in others)


def test_the_transfer_approval_body_after_the_status_change_is_declared():
    key = "m1-transfer-approval:transfer-approve-as-team-account"
    diffs = {key: [Diff("status", "value"), Diff("line 354", "delete")]}
    _, unexplained = split_intended(diffs, INTENDED)
    assert not unexplained


def test_the_stage_report_c13_unexplained_paths_are_all_declared():
    """The exact paths of the C-13 report, through the final intended-m1.json."""
    transfer = "m1-transfer-approval:transfer-approve-as-team-account"
    create = "m1-gameday-create-gate:create-as-non-author"
    diffs = {
        transfer: [
            Diff("status", "value"),
            Diff("line 354", "delete"),
            Diff("line 383", "delete"),
            Diff("line 422", "delete"),
        ],
        create: [
            Diff("status", "value"),
            Diff("$.date", "missing"),
            Diff("$.league", "missing"),
            Diff("$.name", "missing"),
            Diff("$.season", "missing"),
            Diff("$.start", "missing"),
            Diff("$.detail", "extra"),
        ],
        # R0-3: 21 draft gamedays are missing from cand's anonymous list
        "gameday-list-api": [
            Diff("$.count", "value"),
            Diff("$.results[]", "length"),
            Diff("$.results[40].id", "value"),
        ],
        "gameday-list-page": [Diff("line 212", "delete"), Diff("line 250", "delete")],
        "root": [Diff("line 98", "delete")],
    }
    intended, unexplained = split_intended(diffs, INTENDED)
    assert unexplained == {}
    assert set(intended) == set(diffs)


def test_the_list_probes_are_declared_for_exactly_the_draft_effect():
    assert INTENDED["gameday-list-api"] == ["$.count", "$.results*"]
    assert INTENDED["gameday-list-page"] == ["line *"]
    assert INTENDED["root"] == ["line *"]
    # a status change on a list probe is not the draft effect
    _, unexplained = split_intended(
        {"gameday-list-api": [Diff("status", "value")]}, INTENDED
    )
    assert unexplained
