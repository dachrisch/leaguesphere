"""Golden test for the public surface (RBAC R0-6).

Offline tests prove the recorder/replayer with an in-memory session. The live
test replays the committed bodies against ``LS_GOLDEN_URL`` (the pre-R0 or
current stage); it is skipped, never faked, while no bodies are recorded or no
URL is given.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from public_golden import golden  # noqa: E402
from transport import RecordedSession, Session  # noqa: E402

GAMEDAYS = [
    {
        "id": 1,
        "season": 2,
        "league": 3,
        "status": "COMPLETED",
        "has_designer_state": False,
    },
    {
        "id": 2,
        "season": 2,
        "league": 3,
        "status": "PUBLISHED",
        "has_designer_state": True,
    },
]


def _routes(rank="1"):
    routes = {
        ("GET", "/api/gamedays/"): (200, {"results": GAMEDAYS}),
        ("GET", "/api/gameday/list/"): (200, [{"id": 1}]),
        ("GET", "/gamedays/"): (200, "<html><body>list</body></html>"),
        ("GET", "/leaguetable/dffl/"): (200, "<html><body>table</body></html>"),
        ("GET", "/api/snapshot/?league=26&season=5"): (
            200,
            {"standings": [{"rank": rank}]},
        ),
        ("GET", "/api/snapshot/?league=26&season=5&include=standings"): (
            200,
            {"standings": []},
        ),
        ("GET", "/api/snapshot/?league=26&season=5&include=live"): (200, {"live": []}),
        ("GET", "/api/config/scorecard/penalties"): (200, {"penalties": []}),
        ("GET", "/api/config/scorecard/rules"): (200, {"rules": []}),
    }
    for gid in (1, 2):
        for path in (
            f"/gamedays/gameday/{gid}/",
            f"/liveticker/v2/gameday/{gid}/",
        ):
            routes[("GET", path)] = (200, "<html>page</html>")
        for path in (
            f"/api/gameday/{gid}/",
            f"/api/gamedays/{gid}/games/",
            f"/api/liveticker/?gameday={gid}",
        ):
            routes[("GET", path)] = (200, [{"id": 10 + gid}])
        routes[("GET", f"/api/game/{10 + gid}/feed")] = (200, {"events": []})
    routes[("GET", "/api/snapshot/?league=26&season=5&include=games,standings")] = (
        200,
        {"games": []},
    )
    return routes


class _Tolerant(RecordedSession):
    """Answers a stub 200 for probes the fixture does not model."""

    def request(self, path, method="GET", **kwargs):
        if (method, path) not in self.responses:
            self.responses[(method, path)] = (200, [{"id": 1}])
        return super().request(path, method, **kwargs)


def test_surface_names_exist_in_shared_manifest():
    import probes

    manifest = golden.golden_manifest(probes.load_manifest(), golden.load_surface())
    names = {probe["name"] for probe in manifest["probes"]}
    for required in (
        "gameday-list-page",
        "gameday-list-api-v1",
        "league-table-page",
        "gameday-page",
        "gameday-games-api",
        "liveticker-api",
        "snapshot-api",
    ):
        assert required in names
    assert all(p["role"] == "anonymous" for p in manifest["probes"])


def test_unknown_surface_name_is_rejected():
    import probes

    with pytest.raises(ValueError):
        golden.golden_manifest(probes.load_manifest(), {"include": ["nope"]})


def test_record_then_replay_is_clean(tmp_path):
    index = golden.record(_Tolerant(_routes()), tmp_path, sha="abc")
    assert index["baked_sha"] == "abc"
    assert "gameday-list-api-v1" in index["probes"]
    assert all((tmp_path / e["file"]).is_file() for e in index["probes"].values())
    assert golden.replay(_Tolerant(_routes()), tmp_path) == {}


def test_replay_reports_drift_without_values(tmp_path):
    golden.record(_Tolerant(_routes("1")), tmp_path)
    diffs = golden.replay(_Tolerant(_routes("2")), tmp_path)
    assert list(diffs) == ["snapshot-api"]
    assert "2" not in diffs["snapshot-api"][0].render().replace("[0]", "")


def test_replay_reports_status_change(tmp_path):
    golden.record(_Tolerant(_routes()), tmp_path)
    routes = _routes()
    routes[("GET", "/gamedays/")] = (403, "<html>no</html>")
    diffs = golden.replay(_Tolerant(routes), tmp_path)
    assert "gameday-list-page" in diffs


def test_record_refuses_error_pages(tmp_path):
    routes = _routes()
    routes[("GET", "/gamedays/")] = (500, "boom")
    with pytest.raises(RuntimeError):
        golden.record(_Tolerant(routes), tmp_path)


@pytest.mark.skipif(
    not golden.has_recording() or not os.environ.get("LS_GOLDEN_URL"),
    reason="golden bodies not recorded yet (PENDING) or LS_GOLDEN_URL unset",
)
def test_public_surface_matches_golden_bodies():
    session = Session(
        os.environ["LS_GOLDEN_URL"],
        username=os.environ.get("LS_AGENT_BASIC_USER", ""),
        password=os.environ.get("LS_AGENT_BASIC_PASSWORD", ""),
    )
    diffs = golden.replay(session)
    assert diffs == {}, "\n".join(
        f"{k}: {[d.render() for d in v]}" for k, v in diffs.items()
    )


def test_record_refuses_json_probe_with_html_body(tmp_path):
    routes = _routes()
    routes[("GET", "/api/config/scorecard/rules")] = (200, "<html>login</html>")
    with pytest.raises(RuntimeError):
        golden.record(_Tolerant(routes), tmp_path)
    assert not (tmp_path / "index.json").exists()


def test_failed_rerecord_keeps_old_baseline(tmp_path):
    golden.record(_Tolerant(_routes()), tmp_path)
    before = (tmp_path / "index.json").read_text()
    routes = _routes()
    routes[("GET", "/api/snapshot/?league=26&season=5&include=live")] = (500, "x")
    with pytest.raises(RuntimeError):
        golden.record(_Tolerant(routes), tmp_path)
    assert (tmp_path / "index.json").read_text() == before


def test_record_refuses_missing_coverage(tmp_path):
    routes = _routes()
    routes[("GET", "/api/gamedays/")] = (200, {"results": []})
    with pytest.raises(RuntimeError):
        golden.record(_Tolerant(routes), tmp_path)


def test_capture_refuses_skipped_role_probes():
    """A surface probe whose role has no session is a hard error, not a pass."""
    surface = {
        "include": ["gameday-list-page"],
        "extra_probes": [
            {"name": "staff-only", "path": "/home/", "kind": "html", "role": "staff"}
        ],
    }
    with pytest.raises(RuntimeError):
        golden.capture(_Tolerant(_routes()), surface=surface)


def test_rerecord_replaces_stale_bodies(tmp_path):
    """A second record clears the previous bodies, JSON and HTML alike."""
    golden.record(_Tolerant(_routes()), tmp_path, sha="one")
    (tmp_path / "leftover.json").write_text("{}", encoding="utf-8")
    (tmp_path / "leftover.html").write_text("<html></html>", encoding="utf-8")

    index = golden.record(_Tolerant(_routes()), tmp_path, sha="two")

    assert index["baked_sha"] == "two"
    assert not (tmp_path / "leftover.json").exists()
    assert not (tmp_path / "leftover.html").exists()


def test_replay_reports_a_type_change(tmp_path):
    """A JSON probe that answers HTML replays as a type diff, not a crash."""
    golden.record(_Tolerant(_routes()), tmp_path)
    routes = _routes()
    routes[("GET", "/api/snapshot/?league=26&season=5")] = (
        200,
        "<html>not json</html>",
    )

    diffs = golden.replay(_Tolerant(routes), tmp_path)

    assert "snapshot-api" in diffs


def _patch_session(monkeypatch, routes):
    """Point the CLI at the in-memory session instead of a real deployment."""
    monkeypatch.setattr(
        golden, "Session", lambda url, username="", password="": _Tolerant(routes)
    )


def test_main_records_then_replays(monkeypatch, tmp_path, capsys):
    routes = _routes()
    routes[("GET", "/health/version/")] = (200, {"sha": "cafe1234"})
    _patch_session(monkeypatch, routes)

    record = golden.main(
        ["record", "--url", "http://stage.invalid", "--dir", str(tmp_path)]
    )
    replay = golden.main(
        ["replay", "--url", "http://stage.invalid", "--dir", str(tmp_path)]
    )

    assert (record, replay) == (0, 0)
    output = capsys.readouterr().out
    assert "recorded" in output and "cafe1234" in output
    assert "golden replay: clean" in output


def test_main_replay_exits_nonzero_on_diffs(monkeypatch, tmp_path, capsys):
    golden.record(_Tolerant(_routes("1")), tmp_path, sha="x")
    _patch_session(monkeypatch, _routes("2"))

    exit_code = golden.main(
        ["replay", "--url", "http://stage.invalid", "--dir", str(tmp_path)]
    )

    assert exit_code == 1
    assert "DIFFS" in capsys.readouterr().out
