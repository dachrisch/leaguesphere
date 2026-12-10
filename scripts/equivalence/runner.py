#!/usr/bin/env python3
"""Equivalence runner (Phase 0c, dachrisch/leaguesphere#2536).

Compares two deployments that share one database:

- ``ref`` — the master image the phase started from,
- ``cand`` — the stack head / agent candidate.

Read probes run against both and are diffed structurally (JSON) or as
normalised text (HTML). Write scenarios create run-id-tagged entities on
each side and are diffed with their ids normalised. The resulting markdown
report is redacted and can be posted to the stack PRs with ``gh pr comment``.

Usage::

    python3 scripts/equivalence/runner.py \
        --ref https://ref.example --cand https://cand.example \
        --username "$LS_AGENT_BASIC_USER" --password "$LS_AGENT_BASIC_PASSWORD" \
        --report /tmp/equivalence.md --comment-pr 2600 2601

Role probes are skipped (and reported as skipped) when the harness role
credentials are not present in the environment; they are never faked.
"""

from __future__ import annotations

import argparse
import datetime
import fcntl
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import probes as probe_mod  # noqa: E402
import report as report_mod  # noqa: E402
import scenarios as scenario_mod  # noqa: E402
import scenarios_m1 as m1_scenarios  # noqa: E402
from diff import TYPE, VALUE, Diff, diff_json, diff_text  # noqa: E402
from transport import build_sessions  # noqa: E402


DEFAULT_LOCK = "/tmp/ls-equivalence.lock"


def acquire_lock(path=DEFAULT_LOCK):
    """Take the one-run-at-a-time lock, or return None when another run holds it.

    Two overlapping runs write Equivalence gamedays into the one shared stage
    database while the other run reads its probes, which surfaces as bogus
    list/count diffs. flock is advisory and kernel-held: a run that is killed
    (OOM, dropped SSH) releases it automatically. The holder's pid and start
    time are written into the file so a human can see who has it.
    """
    handle = open(path, "a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    handle.seek(0)
    handle.truncate()
    handle.write(
        f"{os.getpid()} {datetime.datetime.now().isoformat(timespec='seconds')}\n"
    )
    handle.flush()
    return handle


def lock_holder(path=DEFAULT_LOCK):
    """The pid and start time of the current holder, for the error message."""
    try:
        return Path(path).read_text(encoding="utf-8").strip() or "unknown"
    except OSError:
        return "unknown"


def scenario_context(gamedays):
    for gameday in gamedays:
        if gameday.get("season") and gameday.get("league"):
            return {
                "season_id": gameday["season"],
                "league_id": gameday["league"],
            }
    return {}


def compare_scenario_runs(left, right):
    diffs = {}
    left_results = left.as_results()
    right_results = right.as_results()
    for name in sorted(set(left_results) & set(right_results)):
        left_step = left_results[name]
        right_step = right_results[name]
        found = []
        if left_step.status != right_step.status:
            found.append(Diff("status", VALUE))
        left_body = left_step.body
        right_body = right_step.body
        if isinstance(left_body, (dict, list)) and isinstance(right_body, (dict, list)):
            found.extend(diff_json(left_body, right_body))
        elif isinstance(left_body, str) and isinstance(right_body, str):
            found.extend(diff_text(left_body, right_body))
        elif left_body != right_body:
            found.append(Diff("$", TYPE))
        if found:
            diffs[name] = found
    return diffs


def baked_sha(session):
    response = session.request("/health/version/")
    if response.status != 200:
        return "unknown"
    try:
        return response.json().get("sha", "unknown")
    except ValueError:
        return "unknown"


def run(args):
    lock = None
    if not args.no_lock:
        lock = acquire_lock(args.lock_file)
        if lock is None:
            print(
                f"another equivalence run holds {args.lock_file} "
                f"(pid, started: {lock_holder(args.lock_file)}) - refusing to overlap",
                file=sys.stderr,
            )
            return 2
    manifest = probe_mod.load_manifest(args.manifest)
    errors = []
    run_id = args.run_id or datetime.datetime.now().strftime("eq-%Y%m%d-%H%M%S")

    ref_sessions = build_sessions(
        args.ref, args.username, args.password, manifest, errors
    )
    cand_sessions = build_sessions(
        args.cand, args.username, args.password, manifest, errors
    )

    ref_sha = baked_sha(ref_sessions["anonymous"])
    cand_sha = baked_sha(cand_sessions["anonymous"])

    gamedays = probe_mod.discover(ref_sessions["anonymous"], manifest)
    gamedays = probe_mod.discover_games(ref_sessions["anonymous"], manifest, gamedays)
    probes = probe_mod.expand_probes(manifest, gamedays)
    ref_results, ref_skipped = probe_mod.run_probes(ref_sessions, manifest, probes)
    cand_results, cand_skipped = probe_mod.run_probes(cand_sessions, manifest, probes)
    skipped = sorted(set(ref_skipped) | set(cand_skipped))
    diffs = probe_mod.compare_probe_results(ref_results, cand_results)
    dead = probe_mod.dead_probes(ref_results, cand_results, probes)
    for name in probe_mod.only_left(ref_results, cand_results):
        diffs.setdefault(name, []).append(Diff("$", "missing"))

    etag_revalidation_misses = sorted(
        set(probe_mod.revalidation_misses(ref_results, probes))
        | set(probe_mod.revalidation_misses(cand_results, probes))
    )
    scenario_runs = {}
    scenario_diffs = {}
    context = scenario_context(gamedays)
    if not args.skip_scenarios and context:
        # Same stage database on both sides: discovering the template once is
        # deterministic and adds no probe noise. Unavailable data stays
        # unresolved and is reported as a harness error, never fabricated.
        team_ids = scenario_mod.discover_team_ids(ref_sessions)
        if team_ids:
            context["wizard_team_ids"] = team_ids
        context.update(scenario_mod.discover_template_context(ref_sessions))
        m1_scenarios.register(context, ref_sessions)  # M1: roles/ids that exist
        # The Phase 2 wizard scenario needs two real team ids.
        pair = scenario_mod.discover_pair_team_ids(ref_sessions["anonymous"])
        context["team_id"] = pair[0] if pair else None
        context["team_id_away"] = pair[1] if len(pair) > 1 else None
        for name in scenario_mod.SCENARIOS:
            if args.scenarios and name not in args.scenarios:
                continue
            try:
                ref_run = scenario_mod.run_scenario(
                    name, ref_sessions, context, f"{run_id}-ref"
                )
                cand_run = scenario_mod.run_scenario(
                    name, cand_sessions, context, f"{run_id}-cand"
                )
            except RuntimeError as error:
                errors.append(str(error).replace("\n", " "))
                continue
            scenario_runs[name] = sorted(set(ref_run.skipped) | set(cand_run.skipped))
            found = compare_scenario_runs(ref_run, cand_run)
            # Keep the ``<scenario>:<step>`` keys so ``--intended`` can declare
            # a single deliberate step diff (Phase 2, PROVISIONAL P4).
            scenario_diffs.update(found)

    verified_contracts = sorted(
        f"{name}:{step.name}"
        for name, steps in scenario_mod.SCENARIOS.items()
        if name in scenario_runs
        for step in steps
        if step.expect_body
    )
    text = report_mod.render_report(
        run_id=run_id,
        ref_sha=ref_sha,
        cand_sha=cand_sha,
        probe_count=len(ref_results),
        skipped_probes=skipped,
        intended=_load_intended(args.intended),
        diffs=diffs,
        scenario_runs=scenario_runs,
        scenario_diffs=scenario_diffs,
        errors=errors,
        verified_contracts=verified_contracts,
        etag_revalidation_misses=etag_revalidation_misses,
        dead_probes=dead,
    )

    if args.report:
        Path(args.report).write_text(text, encoding="utf-8")
    print(text)

    for pr in args.comment_pr or []:
        subprocess.run(
            ["gh", "pr", "comment", str(pr), "--body", text],
            check=False,
        )

    # Fail on unexplained probe OR scenario diffs, and on a probe that is 404 on
    # both sides (it proves nothing; declare `expected_status` when intended).
    # Declared scenario diffs are rendered in the Intended diffs section and do
    # not fail the run.
    return (
        1
        if dead
        or _has_unexplained(diffs, args.intended)
        or _has_unexplained(scenario_diffs, args.intended)
        else 0
    )


def _load_intended(path):
    if not path:
        return {}
    import json

    return json.loads(Path(path).read_text(encoding="utf-8"))


def _has_unexplained(diffs, intended_path):
    intended = _load_intended(intended_path)
    _, unexplained = report_mod.split_intended(diffs, intended)
    return bool(unexplained)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Phase 0c equivalence runner")
    parser.add_argument("--ref", required=True, help="reference deployment base URL")
    parser.add_argument("--cand", required=True, help="candidate deployment base URL")
    parser.add_argument("--username", default="", help="basic-auth user for the proxy")
    parser.add_argument("--password", default="", help="basic-auth password")
    parser.add_argument("--manifest", default=None, help="probe manifest (JSON)")
    parser.add_argument("--report", default=None, help="write the markdown report here")
    parser.add_argument("--run-id", default=None, help="run id used in scenario tags")
    parser.add_argument(
        "--comment-pr",
        nargs="*",
        type=int,
        default=[],
        help="PR numbers to post the report to with `gh pr comment`",
    )
    parser.add_argument(
        "--scenarios",
        nargs="*",
        default=[],
        help="scenario names to run (default: all)",
    )
    parser.add_argument(
        "--skip-scenarios",
        action="store_true",
        help="probes only (the 0b noise-floor / zero-diff check)",
    )
    parser.add_argument(
        "--intended",
        default=None,
        help="JSON file declaring intended diffs: {probe: [path, ...]}",
    )
    parser.add_argument(
        "--lock-file",
        default=DEFAULT_LOCK,
        help="one-run-at-a-time lock (default: %(default)s)",
    )
    parser.add_argument(
        "--no-lock",
        action="store_true",
        help="do not take the run lock (only for a deliberately isolated run)",
    )
    args = parser.parse_args(argv)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
