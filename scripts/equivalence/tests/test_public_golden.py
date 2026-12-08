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
        ("GET", "/leaguetable/"): (200, "<html><body>table</body></html>"),
        ("GET", "/api/snapshot/"): (200, {"standings": [{"rank": rank}]}),
        ("GET", "/api/snapshot/?include=standings"): (200, {"standings": []}),
        ("GET", "/api/snapshot/?include=live"): (200, {"live": []}),
        ("GET", "/api/config/scorecard/penalties"): (200, {"penalties": []}),
        ("GET", "/api/config/scorecard/rules"): (200, {"rules": []}),
    }
    for gid in (1, 2):
        for path in (
            f"/gamedays/gameday/{gid}/",
            f"/liveticker/?gameday={gid}",
        ):
            routes[("GET", path)] = (200, "<html>page</html>")
        for path in (
            f"/api/gameday/{gid}/",
            f"/api/gamedays/{gid}/games/",
            f"/api/liveticker/?gameday={gid}",
        ):
            routes[("GET", path)] = (200, [{"id": 10 + gid}])
        routes[("GET", f"/api/game/{10 + gid}/feed")] = (200, {"events": []})
    routes[("GET", "/api/snapshot/?league=3&season=2&include=games,standings")] = (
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
    routes[("GET", "/api/snapshot/?include=live")] = (500, "x")
    with pytest.raises(RuntimeError):
        golden.record(_Tolerant(routes), tmp_path)
    assert (tmp_path / "index.json").read_text() == before


def test_record_refuses_missing_coverage(tmp_path):
    routes = _routes()
    routes[("GET", "/api/gamedays/")] = (200, {"results": []})
    with pytest.raises(RuntimeError):
        golden.record(_Tolerant(routes), tmp_path)
