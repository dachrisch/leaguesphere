"""Characterization of the frontend capture primitives (Phase 3 Layer 1)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
for part in ("scripts/equivalence", "scripts/equivalence/frontend"):
    sys.path.insert(0, str(ROOT / part))

import capture  # noqa: E402
from diff import Diff  # noqa: E402


class FakeLocator:
    def __init__(self, aria):
        self.aria = aria

    def aria_snapshot(self):
        return self.aria


class FakePage:
    def __init__(self, text="body text", aria="- generic: body"):
        self.text = text
        self.aria = aria

    def evaluate(self, script):
        return self.text

    def locator(self, selector):
        assert selector == "body"
        return FakeLocator(self.aria)


def test_body_shape_covers_every_json_type():
    assert capture.body_shape({"b": 1, "a": {"c": None}}) == {
        "a": {"c": "null"},
        "b": "number",
    }
    # Every array element and its length are part of the shape: dropping the
    # tail would hide a write that added an event to the captured body.
    assert capture.body_shape([{"x": True}, "ignored"]) == {
        "len": 2,
        "items": [{"x": "bool"}, "string"],
    }
    assert capture.body_shape([]) == {"len": 0, "items": []}
    assert capture.body_shape(1.5) == "number"
    assert capture.body_shape("text") == "string"
    assert capture.body_shape(None) == "null"
    assert capture.body_shape(object()) == "other"


def test_request_shape_empty_parsed_and_unparsed():
    assert capture.request_shape("") == "empty"
    assert capture.request_shape(None) == "empty"
    assert capture.request_shape('{"id": 12}') == {"id": "number"}
    assert capture.request_shape("not json") == "unparsed"


def test_normalise_path_sorts_query_and_scrubs_ids():
    tokens = {4711: "<entity-1>"}
    path = capture.normalise_path(
        "https://stage/api/gamedays/4711/?b=2&a=1&created_at=2026-11-26T10:00:00Z",
        tokens,
    )
    assert path == "/api/gamedays/<entity-1>/?a=1&b=2&created_at=<timestamp>"
    assert capture.normalise_path("/api/gamedays/") == "/api/gamedays/"


def test_normalise_request_uses_method_and_body_shape():
    assert capture.normalise_request({}) == {
        "method": "GET",
        "path": "",
        "body_shape": "empty",
    }
    assert capture.normalise_request(
        {
            "method": "post",
            "url": "/api/games/?z=1&a=2",
            "body": json.dumps({"x": "secret-value"}),
        }
    ) == {
        "method": "POST",
        "path": "/api/games/?a=2&z=1",
        "body_shape": {"x": "string"},
    }


def test_normalise_dom_filters_volatile_nodes_and_scrubs_values():
    text = "\n".join(
        [
            "Spielstand 12:7",
            "vor 3 s",
            "gerade eben",
            "- button: Spiel erfassen [focused]",
            "fade-in active",
            '<input name="csrfmiddlewaretoken" value="abc"> created_at=2026-11-26T10:00:00Z',
        ]
    )
    result = capture.normalise_dom(text, {4711: "<entity-1>"})
    assert "Spielstand 12:7" in result
    assert "vor 3 s" not in result
    assert "gerade eben" not in result
    assert "[focused]" not in result
    assert "fade-in" not in result
    # Only the volatile token is stripped: the rest of the ARIA line survives
    # so a button that disappears on one side is still a real diff.
    assert "- button: Spiel erfassen" in result
    assert result.count("<time>") == 2
    assert "<redacted>" in result and "<timestamp>" in result
    # An explicit empty allowlist proves the filter, not the normaliser, drops them.
    unfiltered = capture.normalise_dom(text, volatile=())
    assert "vor 3 s" in unfiltered
    assert "fade-in" in unfiltered


def test_step_capture_records_only_api_requests_except_sse():
    collector = capture.StepCapture()
    collector.record({"url": "/static/app.js", "method": "GET"})
    collector.record({"url": "/api/liveticker/stream/", "method": "GET"})
    collector.record({"url": "/api/gamedays/?b=2&a=1", "method": "GET"})
    collector.record({"url": "/api/games/12", "method": "POST", "body": '{"a":1}'})
    assert collector.as_list() == [
        {"method": "GET", "path": "/api/gamedays/?a=1&b=2", "body_shape": "empty"},
        {"method": "POST", "path": "/api/games/12", "body_shape": {"a": "number"}},
    ]
    snapshot = collector.as_list()
    snapshot.clear()
    assert len(collector.as_list()) == 2  # returned list is a copy

    tokenised = capture.StepCapture({12: "<entity-2>"})
    tokenised.record({"url": "/api/games/12", "method": "GET"})
    assert tokenised.as_list()[0]["path"] == "/api/games/<entity-2>"


def test_capture_step_with_and_without_an_existing_collector():
    page = FakePage()
    with_collector = capture.StepCapture({7: "<entity-1>"})
    with_collector.record({"url": "/api/games/7", "method": "GET"})
    result = capture.capture_step(page, capture=with_collector)
    assert result["requests"][0]["path"] == "/api/games/<entity-1>"
    assert result["dom"] == "body text"
    assert result["aria"] == "- generic: body"

    fresh = capture.capture_step(page, tokens={})
    assert fresh["requests"] == []


def test_compare_steps_covers_missing_extra_changed_and_equal():
    left = {
        "open": {"requests": [], "dom": "a", "aria": "a"},
        "changed": {"requests": [], "dom": "old", "aria": "a"},
        "extra": {"requests": [], "dom": "a", "aria": "a"},
    }
    right = {
        "open": {"requests": [], "dom": "a", "aria": "a"},
        "changed": {"requests": [], "dom": "new", "aria": "a"},
        "missing": {"requests": [], "dom": "a", "aria": "a"},
    }
    diffs = capture.compare_steps(left, right, "tracking")
    assert diffs["tracking:changed"] == [Diff("$.dom:line 1", "line")]
    assert diffs["tracking:extra"] == [Diff("$", "missing")]
    assert diffs["tracking:missing"] == [Diff("$", "extra")]
    assert "tracking:open" not in diffs


def test_compare_steps_reports_line_numbers_and_optional_state():
    left = {
        "step": {
            "requests": [{"method": "POST", "path": "/api/x", "body_shape": "empty"}],
            "dom": "one\ntwo\nthree",
            "aria": "- button: Spiel",
            "absent": [],
        }
    }
    right = {
        "step": {
            "requests": [{"method": "POST", "path": "/api/x", "body_shape": "empty"}],
            "dom": "one\nTWO\nthree",
            "aria": "- button: Spiel [focused]",
            "absent": ["optional-target"],
        }
    }
    diffs = capture.compare_steps(left, right, "tracking")
    assert Diff("$.dom:line 2", "line") in diffs["tracking:step"]
    assert Diff("$.aria:line 1", "line") in diffs["tracking:step"]
    assert Diff("$.absent[]", "length") in diffs["tracking:step"]
    # Requests are structural; only DOM/ARIA text is diffed by line.
    assert not any(
        item.path.startswith("$.requests") for item in diffs["tracking:step"]
    )


def test_normalise_dom_redacts_only_standalone_event_clock_lines():
    """Fixture event timestamps differ by the minutes a run takes.

    A line that is *only* ``HH:MM`` (or an ARIA ``time:`` line) is the server's
    wall clock for ``Spiel gestartet`` / ``Spiel beendet``. A real game time
    such as ``10:00 · Feld 1`` must stay untouched: it is behaviour, not noise.
    """
    text = (
        "Spiel gestartet\n10:48\nSpiel beendet\n10:49\n"
        "Anstoß\n10:00 · Feld 1\n"
        "- time: 10:49\n- button: 10:00 starten"
    )
    result = capture.normalise_dom(text)
    assert "10:48" not in result
    assert "10:49" not in result
    assert "<time>" in result
    assert "10:00 · Feld 1" in result
    assert "- button: 10:00 starten" in result


def test_normalise_dom_redacts_live_timer_values_but_keeps_labels():
    """A countdown advances between two runs of the same side."""
    text = '- timer "Restliche Pause": 01:55\n- timer "Spielzeit": 12:03'
    result = capture.normalise_dom(text)
    assert "01:55" not in result and "12:03" not in result
    assert '- timer "Restliche Pause": <time>' in result
    assert '- timer "Spielzeit": <time>' in result


def _steps(requests, dom="", aria=""):
    """One-step left/right fixture builder for compare_steps noise-floor tests."""
    return {"step": {"requests": requests, "dom": dom, "aria": aria}}


def test_ref_vs_ref_reordered_requests_are_not_a_diff():
    """The axios→fetch swap preserves requests but not their issue order.

    Two runs of the *same* side emitted the same multiset in a different order;
    position-by-position comparison reported phantom diffs. The multiset is
    still exact: duplicates and every method/path/body-shape change must show.
    """
    first = [
        {"method": "POST", "path": "/api/x", "body_shape": {"a": "number"}},
        {"method": "GET", "path": "/api/y", "body_shape": "empty"},
        {"method": "GET", "path": "/api/z", "body_shape": "empty"},
    ]
    reordered = [first[2], first[0], first[1]]
    assert capture.compare_steps(_steps(first), _steps(reordered), "journey") == {}

    changed_method = [first[2], dict(first[0], method="PUT"), first[1]]
    diffs = capture.compare_steps(_steps(first), _steps(changed_method), "journey")
    assert any(item.path.startswith("$.requests") for item in diffs["journey:step"])

    changed_shape = [
        first[2],
        dict(first[0], body_shape={"a": "string"}),
        first[1],
    ]
    diffs = capture.compare_steps(_steps(first), _steps(changed_shape), "journey")
    assert any(item.path.startswith("$.requests") for item in diffs["journey:step"])

    duplicate = first + [first[1]]
    diffs = capture.compare_steps(_steps(first), _steps(duplicate), "journey")
    assert Diff("$.requests[]", "length") in diffs["journey:step"]


def test_compare_steps_canonicalises_body_shape_key_order():
    """Key insertion order in a body shape is not behaviour."""
    left = [
        {
            "method": "POST",
            "path": "/api/x",
            "body_shape": {"b": "number", "a": {"y": "string", "x": "bool"}},
        },
        {"method": "GET", "path": "/api/g", "body_shape": "empty"},
    ]
    right = [
        {"method": "GET", "path": "/api/g", "body_shape": "empty"},
        {
            "method": "POST",
            "path": "/api/x",
            "body_shape": {"a": {"x": "bool", "y": "string"}, "b": "number"},
        },
    ]
    assert capture.compare_steps(_steps(left), _steps(right), "journey") == {}
    original = list(reversed(left))
    capture.compare_steps(_steps(original), _steps(right), "journey")
    assert original == list(reversed(left))  # sorting never mutates a capture


def test_normalise_dom_scrubs_agent_tunnel_origin_in_error_text():
    """A CSRF error quotes the side's tunnel origin; that is harness noise.

    The rule is narrow: only the hex-named ref/cand tunnels under the shared
    opentunnel zone are replaced. Other origins still diff.
    """
    ref = "Origin: https://4c674588450f112f.tqmkqsd5pajm.opentunnel.xyz is not allowed"
    cand = "Origin: https://12b40f208cf3024f.tqmkqsd5pajm.opentunnel.xyz is not allowed"
    assert capture.normalise_dom(ref) == capture.normalise_dom(cand)
    assert "<stage-tunnel>" in capture.normalise_dom(ref)
    assert "opentunnel.xyz" not in capture.normalise_dom(ref)
    assert capture.normalise_dom("Origin: https://stage.leaguesphere.app denied") == (
        "Origin: https://stage.leaguesphere.app denied"
    )
    unrelated = "https://deadbeefdeadbeef.other.opentunnel.xyz"
    assert capture.normalise_dom(unrelated) == unrelated


def test_normalise_dom_drops_only_exact_transient_toast_lines():
    """Debounced designer autosave emits a varying number of toast lines.

    Only a line whose whole text is a known toast is dropped. A control or
    message that merely mentions "Auto-save" is behaviour and must stay.
    """
    assert capture.normalise_dom(
        "Spiel\nAuto-save\nFailed to auto-save changes\nEnde"
    ) == ("Spiel\nEnde")
    assert capture.normalise_dom("  Auto-save  ") == ""
    kept = "Auto-save läuft\n- button: Auto-save\nFailed to auto-save changes!"
    assert capture.normalise_dom(kept) == kept
    left = _steps([], capture.normalise_dom("Spiel\nAuto-save\nEnde"))
    right = _steps([], capture.normalise_dom("Spiel\nEnde"))
    assert capture.compare_steps(left, right, "journey") == {}
