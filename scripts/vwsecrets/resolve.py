"""Resolve secrets from Vaultwarden into a local cache and optional files."""
from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import items, vault as vault_mod

PART_NAME = re.compile(r"^(?P<base>.+) ::part (?P<num>\d+)$")


def _wanted_from_ledger(cfg: dict) -> List[str]:
    ledger = Path(cfg["ledger"])
    if not ledger.exists():
        return []
    out: List[str] = []
    for line in ledger.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| `"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 5:
            continue
        old = cells[0].strip("` ").strip()
        fate = cells[2]
        if fate in ("config", "bootstrap", "deleted", "dup-of"):
            continue
        if old:
            out.append(old)
    return out


def wanted_list(cfg: dict) -> List[str]:
    if cfg.get("wanted"):
        return list(cfg["wanted"])
    wl = _wanted_from_ledger(cfg)
    if wl:
        return wl
    return []


def _index(vault) -> Dict[str, dict]:
    idx = getattr(vault, "index_items", None)
    items_list = idx() if callable(idx) else None
    if items_list is None:
        items_list = {i["name"]: i for i in vault.items()}
    return items_list


def _decode_chunk(note: str) -> bytes:
    """Chunks are base64 in the legacy sync format; tolerate raw text too."""
    try:
        return base64.b64decode(note, validate=True)
    except Exception:
        return note.encode()


def fetch_item(vault, name: str) -> Optional[dict]:
    """Return the item, reassembling `<name> ::part NN` chunks when needed.

    The base item always wins when present. Otherwise parts are collected and
    concatenated in numeric order; a missing index makes the item unavailable
    rather than silently returning a partial value.
    """
    items_list = _index(vault)
    if name in items_list:
        return items_list[name]
    parts: Dict[int, str] = {}
    for item_name, item in items_list.items():
        match = PART_NAME.match(item_name)
        if match and match.group("base") == name:
            parts[int(match.group("num"))] = item.get("password", "")
    if not parts:
        return None
    expected = max(parts)
    if set(parts) != set(range(1, expected + 1)):
        return None
    value = b"".join(_decode_chunk(parts[i]) for i in range(1, expected + 1))
    return {"id": None, "name": name, "folder": "",
            "username": "", "password": value.decode("utf-8", "replace"),
            "type": "str"}


def resolve(cfg: dict, v, allow_missing: bool = False) -> Tuple[Dict[str, str], List[str]]:
    """Fetch wanted secrets. Returns (rendered leaves dict, status rows)."""
    optional = set(cfg.get("optional", []))
    wanted = wanted_list(cfg)
    rendered: Dict[str, str] = {}
    rows: List[str] = []
    for name in wanted:
        item = fetch_item(v, name)
        if not item:
            if name in optional or allow_missing:
                rows.append(f"MISSING (optional) {name}")
                continue
            raise RuntimeError(f"MISSING {name}")
        value = item.get("password", "")
        rendered[name] = value
        rows.append(f"OK {name}")
    # files mapping
    files_map = cfg.get("files") or {}
    for name, dest in files_map.items():
        item = fetch_item(v, name) or fetch_item(v, "_files/" + name)
        if not item:
            if name in optional or allow_missing:
                rows.append(f"MISSING (optional) {name}")
                continue
            raise RuntimeError(f"MISSING {name}")
        p = Path(dest)
        if not p.is_absolute():
            p = Path(cfg["root"]) / dest
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(item.get("password", "").encode())
        os.chmod(p, 0o600)
        rows.append(f"WROTE {dest}")
    return rendered, rows


def write_cache(cfg: dict, rendered: Dict[str, str]) -> Path:
    from . import items as it
    types = {k: "str" for k in rendered}
    content = it.render_cache(rendered, types)
    cache_path = Path(cfg["cache"])
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(content, encoding="utf-8")
    os.chmod(cache_path, 0o600)
    return cache_path
