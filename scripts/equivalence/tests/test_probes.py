"""Tests for probe selection, execution and ref-vs-ref comparison."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import probes  # noqa: E402
from diff import Diff, VALUE  # noqa: E402
from transport import RecordedSession, Response  # noqa: E402

GAMEDAYS = [
    {
        "id": 11,
        "season": 3,
        "league": 7,
        "status": "PUBLISHED",
        "has_designer_state": True,
    },
    {
        "id": 12,
        "season": 3,
        "league": 7,
        "status": "PUBLISHED",
        "has_designer_state": False,
    },
    {
        "id": 13,
        "season": 3,
        "league": 7,
        "status": "COMPLETED",
        "has_designer_state": False,
    },
    {
        "id": 14,
        "season": 3,
        "league": 7,
        "status": "PUBLISHED",
        "has_designer_state": True,
    },
]

MANIFEST = {
    "roles": {"anonymous": {}},
    "discovery": {"path": "/api/gamedays/", "results_key": "results"},
    "categories": [
        {"name": "designer-template", "where": {"has_designer_state": True}},
        {
            "name": "canvas-published",
            "where": {"status": "PUBLISHED", "has_designer_state": False},
        },
    ],
    "sample_per_category": 1,
    "probes": [
        {"name": "root", "path": "/", "kind": "html", "role": "anonymous"},
        {
            "name": "gameday-page",
            "path": "/gamedays/gameday/{gameday_id}/",
            "kind": "html",
            "role": "anonymous",
            "categories": ["designer-template", "canvas-published"],
        },
        {
            "name": "gameday-api",
            "path": "/api/gameday/{gameday_id}/",
            "kind": "json",
            "role": "anonymous",
            "categories": ["designer-template"],
        },
        {"name": "staff-page", "path": "/staff/", "kind": "html", "role": "staff"},
    ],
}


def discovery_session(body=None):
    return RecordedSession(
        {
            ("GET", "/api/gamedays/"): (200, body or {"results": GAMEDAYS}),
            ("GET", "/"): (200, "<html>home</html>"),
            ("GET", "/gamedays/gameday/11/"): (200, "<html>designer</html>"),
            ("GET", "/gamedays/gameday/12/"): (200, "<html>legacy</html>"),
            ("GET", "/api/gameday/11/"): (200, {"id": 11, "name": "Cup"}),
        }
    )


def test_discover_games_only_enriches_the_sampled_gamedays():
    # The stage can hold hundreds of gamedays; querying every games endpoint
    # burns the anonymous throttle budget (120/min) before the probes start.
    session = RecordedSession(
        {
            ("GET", "/api/gamedays/11/games/"): (200, [{"id": 45}]),
            ("GET", "/api/gamedays/12/games/"): (200, [{"id": 46}]),
        }
    )
    enriched = probes.discover_games(session, MANIFEST, GAMEDAYS)
    assert [item["path"] for item in session.requests] == [
        "/api/gamedays/11/games/",
        "/api/gamedays/12/games/",
    ]
    assert enriched[0]["game_id"] == 45
    assert enriched[1]["game_id"] == 46
    assert "game_id" not in enriched[2]
    assert "game_id" not in enriched[3]


def test_discover_games_tolerates_empty_sample_and_empty_games():
    session = RecordedSession({("GET", "/api/gamedays/11/games/"): (200, [])})
    manifest = dict(MANIFEST, categories=[])
    enriched = probes.discover_games(session, manifest, GAMEDAYS)
    assert session.requests == []
    assert all("game_id" not in item for item in enriched)

    session = RecordedSession({("GET", "/api/gamedays/11/games/"): (200, [])})
    enriched = probes.discover_games(session, MANIFEST, GAMEDAYS[:1])
    assert enriched[0].get("game_id", "") == ""


def test_select_sample_respects_category_and_limit():
    sample = probes.select_sample(MANIFEST, GAMEDAYS)

    assert sample["designer-template"] == [GAMEDAYS[0]]
    assert sample["canvas-published"] == [GAMEDAYS[1]]


def test_expand_probes_resolves_placeholders_and_dedupes():
    expanded = probes.expand_probes(MANIFEST, GAMEDAYS)

    paths = [probe.path for probe in expanded]
    assert "/gamedays/gameday/11/" in paths
    assert "/gamedays/gameday/12/" in paths
    assert "/api/gameday/11/" in paths
    # The staff probe has no categories and is kept once.
    assert paths.count("/staff/") == 1


def test_expand_probes_dedupes_category_expanded_probes():
    manifest = {
        **MANIFEST,
        "probes": [
            {
                "name": "duplicate",
                "path": "/same/",
                "kind": "html",
                "role": "anonymous",
                "categories": ["designer-template", "canvas-published"],
            }
        ],
    }
    expanded = probes.expand_probes(manifest, GAMEDAYS)
    assert len(expanded) == 1


def test_dead_probes_flags_a_path_that_404s_on_both_sides():
    manifest = {
        **MANIFEST,
        "probes": [
            {"name": "gone", "path": "/gone/", "kind": "html", "role": "anonymous"}
        ],
    }
    expanded = probes.expand_probes(manifest, GAMEDAYS)
    both = {"gone": probes.ProbeResult(name="gone", status=404, kind="html", body="x")}

    assert probes.dead_probes(both, both, expanded) == ["gone"]


def test_dead_probes_accepts_a_declared_status():
    manifest = {
        **MANIFEST,
        "probes": [
            {
                "name": "gone",
                "path": "/gone/",
                "kind": "html",
                "role": "anonymous",
                "expected_status": 404,
            }
        ],
    }
    expanded = probes.expand_probes(manifest, GAMEDAYS)
    both = {"gone": probes.ProbeResult(name="gone", status=404, kind="html", body="x")}

    assert probes.dead_probes(both, both, expanded) == []


def test_dead_probes_ignores_a_one_sided_404():
    manifest = {
        **MANIFEST,
        "probes": [
            {"name": "gone", "path": "/gone/", "kind": "html", "role": "anonymous"}
        ],
    }
    expanded = probes.expand_probes(manifest, GAMEDAYS)
    left = {"gone": probes.ProbeResult(name="gone", status=404, kind="html", body="x")}
    right = {"gone": probes.ProbeResult(name="gone", status=200, kind="html", body="x")}

    assert probes.dead_probes(left, right, expanded) == []


def test_manifest_league_table_probe_targets_a_league_page():
    """`/leaguetable/` has no index page (404 everywhere); name a real league."""
    manifest = probes.load_manifest()
    probe = next(
        item for item in manifest["probes"] if item["name"] == "league-table-page"
    )

    assert probe["path"].startswith("/leaguetable/")
    assert probe["path"].strip("/").count("/") == 1


def test_run_probes_skips_roles_without_credentials():
    session = discovery_session()
    expanded = probes.expand_probes(MANIFEST, GAMEDAYS)

    results, skipped = probes.run_probes({"anonymous": session}, MANIFEST, expanded)

    assert skipped == ["staff-page"]
    assert "gameday-page#designer-template:11" in results


def test_ref_vs_ref_is_zero_diffs():
    manifest = MANIFEST
    first, _ = probes.run_probes(
        {"anonymous": discovery_session()},
        manifest,
        probes.expand_probes(manifest, GAMEDAYS),
    )
    second, _ = probes.run_probes(
        {"anonymous": discovery_session()},
        manifest,
        probes.expand_probes(manifest, GAMEDAYS),
    )

    assert probes.compare_probe_results(first, second) == {}


def test_planted_noise_is_normalised_away():
    manifest = MANIFEST
    quiet = discovery_session()
    quiet.responses[("GET", "/api/gameday/11/")] = (
        200,
        {"id": 11, "name": "Cup", "updated_at": "2026-11-25T11:00:00Z"},
    )
    first, _ = probes.run_probes(
        {"anonymous": quiet}, manifest, probes.expand_probes(manifest, GAMEDAYS)
    )
    noisy = discovery_session({"results": GAMEDAYS})
    noisy.responses[("GET", "/api/gameday/11/")] = (
        200,
        {"id": 11, "name": "Cup", "updated_at": "2026-11-25T12:00:00Z"},
    )
    second, _ = probes.run_probes(
        {"anonymous": noisy}, manifest, probes.expand_probes(manifest, GAMEDAYS)
    )

    assert probes.compare_probe_results(first, second) == {}


def test_run_probes_discovers_when_no_probe_list_is_given():
    manifest = MANIFEST
    results, skipped = probes.run_probes({"anonymous": discovery_session()}, manifest)

    assert "root" in results
    assert skipped == ["staff-page"]


def test_etag_probe_expands_and_revalidates():
    class EtagSession:
        def __init__(self):
            self.headers_seen = []

        def request(
            self,
            path,
            method="GET",
            json_body=None,
            form=None,
            headers=None,
            files=None,
        ):
            self.headers_seen.append(dict(headers or {}))
            if any(
                key.lower() == "if-none-match" and value
                for key, value in (headers or {}).items()
            ):
                return Response(304, {}, "", url=path, method=method)
            return Response(
                200, {"ETag": '"abc"'}, '{"ok": true}', url=path, method=method
            )

    manifest = {
        "roles": {"anonymous": {}},
        "probes": [
            {
                "name": "snapshot",
                "path": "/api/snapshot/",
                "kind": "json",
                "role": "anonymous",
            },
            {
                "name": "snapshot-304",
                "path": "/api/snapshot/",
                "kind": "json",
                "role": "anonymous",
                "headers": {"If-None-Match": "@etag:snapshot"},
            },
            {
                "name": "snapshot-literal-header",
                "path": "/api/snapshot/",
                "kind": "json",
                "role": "anonymous",
                "headers": {"X-Test": "literal"},
            },
            {
                "name": "snapshot-304-missing-source",
                "path": "/api/snapshot/",
                "kind": "json",
                "role": "anonymous",
                "headers": {"If-None-Match": "@etag:not-there"},
            },
        ],
    }
    session = EtagSession()

    results, skipped = probes.run_probes(
        {"anonymous": session}, manifest, probes.expand_probes(manifest, [])
    )

    assert skipped == []
    assert results["snapshot"].etag == '"abc"'
    assert results["snapshot-304"].status == 304
    assert results["snapshot-304-missing-source"].status == 200
    assert session.headers_seen[1] == {"If-None-Match": '"abc"'}
    assert session.headers_seen[2] == {"X-Test": "literal"}
    assert session.headers_seen[3] == {"If-None-Match": ""}
    assert probes.expand_probes(manifest, [])[1].headers == {
        "If-None-Match": "@etag:snapshot"
    }


def test_real_difference_is_reported():
    manifest = MANIFEST
    first, _ = probes.run_probes(
        {"anonymous": discovery_session()},
        manifest,
        probes.expand_probes(manifest, GAMEDAYS),
    )
    changed = discovery_session()
    changed.responses[("GET", "/api/gameday/11/")] = (200, {"id": 11, "name": "Cup 2"})
    second, _ = probes.run_probes(
        {"anonymous": changed}, manifest, probes.expand_probes(manifest, GAMEDAYS)
    )

    diffs = probes.compare_probe_results(first, second)
    assert diffs["gameday-api#designer-template:11"] == [Diff("$.name", VALUE)]
