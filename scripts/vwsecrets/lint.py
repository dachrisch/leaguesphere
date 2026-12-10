"""P5 rename/collision lint helpers (ported from scripts/vwsecret)."""
from __future__ import annotations

import re
from typing import Dict, List

from .items import sha


def check_target_shape(path: str) -> List[str]:
    violations = []
    if not isinstance(path, str) or not path:
        return ["empty or non-string path"]
    parts = path.split(".")
    if not (2 <= len(parts) <= 4):
        violations.append(f"expected 2-4 segments, got {len(parts)}")
    if any(not re.fullmatch(r"[a-z][a-z0-9_-]*", p) for p in parts):
        violations.append("segment must match [a-z][a-z0-9_-]*")
    if any(part.startswith("vault_") for part in parts):
        violations.append("vault_ prefix is forbidden")
    return violations


def root_collisions(targets: dict, existing_roots: dict) -> List[str]:
    new_roots = {t.split(".")[0] for t in targets}
    return sorted(new_roots & set(existing_roots))


def check_renamed_items(rows: list, items: dict) -> List[str]:
    problems = []
    for row in rows:
        if row.get("fate") != "renamed":
            continue
        old, new = row["old"], row["target"]
        if old not in items:
            problems.append(f"missing old item: {old}")
            continue
        if new not in items:
            problems.append(f"missing new item: {new}")
            continue
        if sha(items[old]) != sha(items[new]):
            problems.append(f"value mismatch: {old} vs {new}")
    return problems


def check_dangling_targets(rows: list) -> List[str]:
    dangling = []
    for row in rows:
        if row.get("fate") != "renamed":
            continue
        consumers = row.get("consumers", "—")
        if consumers in ("—", "", "orphan:unverified"):
            dangling.append(f"{row['old']} -> {row['target']}")
    return dangling


def deprecated_allowlist(rows: list) -> set:
    return {path for row in rows if row.get("fate") == "renamed"
            for path in (row.get("old", ""), row.get("target", ""))}


def duplicate_value_warnings(values: dict, allowlist: set) -> List[str]:
    by_value: Dict[str, List[str]] = {}
    for path, value in values.items():
        by_value.setdefault(sha(value), []).append(path)
    out = []
    for paths in by_value.values():
        if len(paths) < 2 or all(path in allowlist for path in paths):
            continue
        out.extend(paths)
    return out
