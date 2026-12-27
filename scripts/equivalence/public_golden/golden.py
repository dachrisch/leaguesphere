"""Golden recording of the public surface (RBAC R0-6; retired 2026-12-27).

The recorded bodies were deleted after the RBAC R0–R6 neutral-surface guard
was complete; the recorder and replayer remain in place for a future baseline.

``record`` runs the anonymous public probes of the equivalence harness
against one deployment and stores the *normalised* bodies under ``bodies/``
with an ``index.json``. ``replay`` re-runs the same probes (same paths, taken
from the index) and diffs them against the stored bodies, with the harness's
own ``diff.py``. Nothing here re-implements probing, normalising or diffing:
``probes.py``, ``normalise.py``, ``diff.py`` and ``transport.py`` do that.

Bodies are public data (anonymous reads) and are normalised, so no tokens,
timestamps or asset hashes are stored. The index never stores the host.

    python3 scripts/equivalence/public_golden/golden.py record \
        --url https://stage.example --username "$U" --password "$P"
    python3 scripts/equivalence/public_golden/golden.py replay \
        --url https://stage.example --username "$U" --password "$P"
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import normalise  # noqa: E402
import probes as probe_mod  # noqa: E402
from diff import Diff, diff_json, diff_text  # noqa: E402
from transport import Session  # noqa: E402

BODIES = HERE / "bodies"
INDEX = "index.json"
SURFACE = HERE / "surface.json"
SCHEMA_VERSION = 1


def load_surface(path=None):
    return json.loads(Path(path or SURFACE).read_text(encoding="utf-8"))


def golden_manifest(base_manifest, surface):
    """The shared manifest reduced to the public surface (anonymous only)."""
    wanted = set(surface["include"])
    manifest = dict(base_manifest)
    selected = [
        probe
        for probe in base_manifest["probes"]
        if probe["name"] in wanted and probe["role"] == "anonymous"
    ]
    missing = wanted - {probe["name"] for probe in selected}
    if missing:
        raise ValueError(f"surface names unknown to manifest.json: {sorted(missing)}")
    manifest["probes"] = selected + list(surface.get("extra_probes", []))
    manifest["roles"] = {"anonymous": {}}
    return manifest


def _filename(name, kind):
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")
    return f"{safe}.{'json' if kind == 'json' else 'html'}"


def _serialise(body):
    if isinstance(body, (dict, list)):
        return json.dumps(body, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    return body if body.endswith("\n") else body + "\n"


def _load_body(path, kind):
    text = path.read_text(encoding="utf-8")
    return json.loads(text) if kind == "json" else text.rstrip("\n")


def capture(session, base_manifest=None, surface=None):
    """Run the public probes; return ``(probes, results)``."""
    base_manifest = base_manifest or probe_mod.load_manifest()
    manifest = golden_manifest(base_manifest, surface or load_surface())
    gamedays = probe_mod.discover(session, manifest)
    gamedays = probe_mod.discover_games(session, manifest, gamedays)
    probes = probe_mod.expand_probes(manifest, gamedays)
    results, skipped = probe_mod.run_probes({"anonymous": session}, manifest, probes)
    if skipped:
        raise RuntimeError(f"unexpected skipped probes: {skipped}")
    return probes, results


def record(session, out_dir=BODIES, sha="unknown", base_manifest=None, surface=None):
    """Store the normalised bodies and the index. Returns the index."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    surface = surface or load_surface()
    probes, results = capture(session, base_manifest, surface)
    # Validate everything before touching the directory: a failed re-record
    # must not leave a half-overwritten baseline.
    bases = {probe.name.partition("#")[0] for probe in probes}
    expected = set(surface["include"]) | {
        p["name"] for p in surface.get("extra_probes", [])
    }
    uncovered = sorted(expected - bases)
    if uncovered:
        raise RuntimeError(f"no probe expanded for: {uncovered}")
    texts = {}
    for probe in probes:
        result = results[probe.name]
        # A recorded error page is not a baseline; refuse it loudly.
        if result.status != 200:
            raise RuntimeError(f"probe {probe.name} answered {result.status}")
        if probe.kind == "json" and not isinstance(result.body, (dict, list)):
            raise RuntimeError(f"probe {probe.name} is not a JSON object/array")
        texts[probe.name] = _serialise(result.body)
    for old in out_dir.glob("*.json"):
        old.unlink()
    for old in out_dir.glob("*.html"):
        old.unlink()
    entries = {}
    for probe in probes:
        filename = _filename(probe.name, probe.kind)
        text = texts[probe.name]
        (out_dir / filename).write_text(text, encoding="utf-8", newline="\n")
        entries[probe.name] = {
            "path": probe.path,
            "kind": probe.kind,
            "status": 200,
            "file": filename,
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        }
    index = {"schema_version": SCHEMA_VERSION, "baked_sha": sha, "probes": entries}
    (out_dir / INDEX).write_text(
        json.dumps(index, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return index


def has_recording(golden_dir=BODIES):
    return (Path(golden_dir) / INDEX).is_file()


def replay(session, golden_dir=BODIES):
    """Re-fetch every recorded path; return ``{probe: [Diff, ...]}``.

    Paths come from the index, not from re-discovery, so a changed gameday
    list shows up as a diff instead of silently re-sampling.
    """
    golden_dir = Path(golden_dir)
    index = json.loads((golden_dir / INDEX).read_text(encoding="utf-8"))
    diffs = {}
    for name, entry in sorted(index["probes"].items()):
        response = session.request(entry["path"])
        found = []
        if response.status != entry["status"]:
            found.append(Diff("status", "value"))
        body = normalise.normalise_body(entry["kind"], response.body)
        recorded = _load_body(golden_dir / entry["file"], entry["kind"])
        if isinstance(recorded, (dict, list)) and isinstance(body, (dict, list)):
            found.extend(diff_json(recorded, body))
        elif isinstance(recorded, str) and isinstance(body, str):
            found.extend(diff_text(recorded, body))
        else:
            found.append(Diff("$", "type"))
        if found:
            diffs[name] = found
    return diffs


def main(argv=None):
    parser = argparse.ArgumentParser(description="Public-surface golden bodies")
    parser.add_argument("command", choices=["record", "replay"])
    parser.add_argument("--url", required=True)
    parser.add_argument("--username", default="")
    parser.add_argument("--password", default="")
    parser.add_argument("--dir", default=str(BODIES))
    args = parser.parse_args(argv)

    session = Session(args.url, username=args.username, password=args.password)
    if args.command == "record":
        from runner import baked_sha

        index = record(session, args.dir, sha=baked_sha(session))
        print(f"recorded {len(index['probes'])} probes at {index['baked_sha']}")
        return 0
    diffs = replay(session, args.dir)
    for line in probe_mod.describe_diffs(diffs):
        print(line)
    print("golden replay:", "DIFFS" if diffs else "clean")
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main())
