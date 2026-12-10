"""Ledger/ops verbs ported from servyy-container scripts/vwsecret.

All functions take a resolved config dict (see config.load_config) and a vault
object. Values are never printed.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import yaml

from . import items
from .items import SEED_MARK, cast, leaves, render_cache, sha, sha_text, value_type


def _inventory(cfg: dict, mode: str) -> int:
    import subprocess
    script = Path(cfg["root"]) / cfg["inventory_script"]
    proc = subprocess.run([sys.executable, str(script), mode],
                          capture_output=True, text=True)
    if proc.stdout:
        sys.stdout.write(proc.stdout)
    if proc.returncode != 0 and proc.stderr:
        sys.stderr.write(proc.stderr)
    return proc.returncode


def lint(cfg: dict) -> int:
    rc = _inventory(cfg, "--check")
    if rc == 0:
        print("lint: ledger is current and valid")
    return rc


def ledger(cfg: dict) -> int:
    return _inventory(cfg, "--write")


def read_cache(cfg: dict) -> dict:
    path = Path(cfg["cache"])
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def ledger_rows(cfg: dict) -> List[dict]:
    path = Path(cfg["ledger"])
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| `"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 5:
            continue
        rows.append({
            "old": cells[0].strip("` "),
            "type": cells[1],
            "fate": cells[2],
            "target": cells[3].strip("` "),
            "authority": cells[4],
            "consumers": cells[5] if len(cells) > 5 else "—",
            "refs": cells[6] if len(cells) > 6 else "—",
        })
    return rows


def _state_read(cfg: dict) -> dict:
    path = Path(cfg["state"])
    return json.loads(path.read_text()) if path.exists() else {}


def _state_write(cfg: dict, data: dict) -> None:
    path = Path(cfg["state"])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True))
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def _seed_dir(cfg: dict) -> Path:
    return Path(cfg["root"]) / cfg["seed_dir"]


def _item_folder(cfg: dict, name: str) -> str:
    return f"{cfg['folder_prefix']}/{name.split('.')[0]}"


def _effective_rows(cfg: dict, item_map: dict) -> List[dict]:
    """Ledger rows when present; otherwise one row per vault item (no ledger)."""
    rows = ledger_rows(cfg)
    if rows:
        return rows
    out = []
    for name, item in item_map.items():
        if name.startswith("_") or " ::part " in name:
            continue
        out.append({"old": name, "type": item.get("type", "str"), "fate": "kept",
                    "target": "", "consumers": "—", "refs": "—"})
    return out


def _consumed(row: dict) -> bool:
    """True when some code reads this path (the ledger's consumer column).

    `orphan:<reason>` means the scan found NO consumer, so the path is not
    required to exist in the cache. Do not name a real secret path in this
    file: the inventory scan greps the repo and would count the comment as a
    consumer (measured 2026-12-09).
    """
    for key in ("consumers", "refs"):
        value = (row.get(key) or "").strip()
        if not value or value in ("—", "-", "–"):
            continue
        if value.startswith("orphan:"):
            continue
        return True
    return False


def cache_coverage(rows: List[dict], cache_leaves) -> List[str]:
    """Paths the code reads that the rendered cache does not contain.

    `status` compares the vault's items with each other, so a cache rendered
    before a rename wave passes it while every template reading a canonical
    name fails mid-play (2026-12-09: `moodle.db.password` and
    `monitoring.grafana.admin_password` were absent and the db-tier/monitor
    plays aborted 300 tasks in). The ledger is generated from the code's own
    references, so covering it is the cheap proxy for "the cache has the shape
    the playbooks expect". Pure local: no vault, no template scan.

    Only CONSUMED rows are required: a row nothing reads may legitimately be
    absent (right after `migrate`, the cache still carries the old flat names
    until the next `refresh`, and flagging those would make migrate+status
    unusable).
    """
    missing = []
    for row in rows:
        if row["fate"] in ("config", "bootstrap", "deleted") or not _consumed(row):
            continue
        need = [row["old"]]
        if row["fate"] in ("renamed", "dup-of") and row.get("target"):
            need.append(row["target"])
        for path in need:
            if path not in cache_leaves:
                missing.append(path)
    return missing


def status(cfg: dict, v, strict: bool = False) -> int:
    cache = read_cache(cfg) if Path(cfg["cache"]).exists() else {}
    flat = dict(leaves(cache))
    problems = 0
    hard = False
    # Coverage first: it is local, so it still guards a vault outage.
    for path in cache_coverage(ledger_rows(cfg), flat):
        print(f"CACHE-MISSING {path}")
        problems += 1
        hard = True
    try:
        item_map = {i["name"]: i for i in v.items()}
        vw_ok = True
    except Exception as exc:
        item_map = {}
        vw_ok = False
        if not cache:
            print(f"vault unreachable and no cache: {exc.__class__.__name__}", file=sys.stderr)
            return 2
        print("UNKNOWN: vault unreachable; proceeding from cache")
    rows = _effective_rows(cfg, item_map)
    for row in rows:
        path = row["old"]
        if row["fate"] in ("config", "bootstrap", "deleted", "dup-of"):
            continue
        item = item_map.get(path)
        if row["type"] == "seed-ref":
            seed = items.seed_file(path, flat.get(path, ""), cfg["root"], cfg["seed_dir"])
            item_name = f"_seeds/{seed}" if seed else None
            seed_item = item_map.get(item_name) if item_name else None
            local = _seed_dir(cfg) / (seed or "")
            if not vw_ok:
                continue
            if not seed_item or not local.exists():
                print(f"MISSING-SEED {path}")
                problems += 1
                hard = True
            elif sha_text(local.read_text()) != sha_text(seed_item["password"]):
                print(f"SEED_DIVERGED {path}")
                problems += 1
                hard = True
            continue
        if not vw_ok:
            continue
        if row["fate"] == "renamed":
            target = row["target"]
            new_item = item_map.get(target)
            if not item:
                print(f"MISSING {path} (deprecated)")
                problems += 1
                hard = True
            if not new_item:
                print(f"MISSING {target} (canonical)")
                problems += 1
                hard = True
            if item and new_item and sha_text(item["password"]) != sha_text(new_item["password"]):
                print(f"MISMATCH {path} vs {target}")
                problems += 1
                hard = True
        else:
            if not item:
                print(f"MISSING {path}")
                problems += 1
                hard = True
            elif sha_text(item["password"]) != sha_text(str(flat.get(path, ""))):
                print(f"MISMATCH {path}")
                problems += 1
    print(f"status: {len(rows)} rows, {problems} problem(s)")
    # `hard` includes the local cache-coverage finding, which does not depend on
    # the vault: a vault outage must not hide a cache the playbooks cannot use.
    if hard:
        return 2
    if not vw_ok:
        return 0
    if problems == 0:
        return 0
    return 2 if strict else 0


def export(cfg: dict, v, dest: str) -> int:
    dest = Path(dest).resolve()
    item_map = {i["name"]: i for i in v.items()}
    rows = _effective_rows(cfg, item_map)
    rendered: Dict[str, Any] = {}
    for meta in rows:
        if meta["fate"] in ("config", "bootstrap", "deleted", "dup-of"):
            continue
        path = meta["old"]
        if meta["type"] == "seed-ref":
            cache = read_cache(cfg) if Path(cfg["cache"]).exists() else {}
            candidate = cache.get(path)
            if isinstance(candidate, str) and SEED_MARK.search(candidate):
                rendered[path] = candidate
                # A seed-ref that was RENAMED keeps its old name for the
                # consumers still using it, and must also carry the canonical
                # name: both are the same seed lookup, so the value cannot
                # diverge. Without this the exported cache has only the
                # deprecated key and every template reading the canonical one
                # fails on a fresh controller (measured 2026-12-09: moodle.db
                # and monitoring.grafana were missing, breaking the db-tier and
                # monitor plays while `status` still reported 0 problems).
                if meta["fate"] in ("renamed", "dup-of") and meta["target"]:
                    rendered[meta["target"]] = candidate
            else:
                print(f"MISSING-EXPRESSION {path}", file=sys.stderr)
                return 1
        elif path in item_map:
            rendered[path] = cast(path, item_map[path]["password"], meta["type"])
        else:
            print(f"MISSING {path}", file=sys.stderr)
            return 1
    target = dest / "ansible/plays/vars/secrets.yml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_cache(rendered, {}))
    os.chmod(target, 0o600)
    files = 0
    for item in v.items():
        if item["name"].startswith("_seeds/"):
            seed_name = item["name"][len("_seeds/"):]
            out = dest / cfg["seed_dir"] / seed_name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(item["password"])
            os.chmod(out, 0o600)
        elif item["name"].startswith("_files/"):
            rel = item["name"][len("_files/"):]
            out = dest / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(item["password"])
            os.chmod(out, 0o600)
            files += 1
    print(f"exported {len(rendered)} leaves, {files} file(s) to {dest}")
    return 0


def refresh(cfg: dict, v, force: bool = False) -> int:
    cache_path = Path(cfg["cache"])
    try:
        item_map = {i["name"]: i for i in v.items()}
        vw_ok = True
    except Exception as exc:
        if not cache_path.exists():
            print(f"vault unreachable and no cache: {exc.__class__.__name__}", file=sys.stderr)
            return 2
        print("UNKNOWN: vault unreachable; cache left untouched")
        return 0
    current = dict(leaves(read_cache(cfg))) if cache_path.exists() else {}
    rendered: Dict[str, Any] = {}
    missing = []
    meta_item = item_map.get(cfg["meta_item"])
    meta_doc: dict = {}
    if meta_item:
        try:
            meta_doc = json.loads(meta_item["password"])
        except Exception:
            meta_doc = {}
    for meta in _effective_rows(cfg, item_map):
        if meta["fate"] in ("config", "bootstrap", "deleted"):
            continue
        path = meta["old"]
        if meta["type"] == "seed-ref":
            seed_name = None
            stored = (meta_doc.get("seed_expr") or {}).get(path)
            if isinstance(stored, str) and SEED_MARK.search(stored):
                expression = stored
                seed_name = SEED_MARK.search(expression).group(1)
            elif path in current and isinstance(current[path], str) and SEED_MARK.search(current[path]):
                expression = current[path]
                seed_name = SEED_MARK.search(expression).group(1)
            else:
                last = path.split(".")[-1]
                candidates = [last, last[6:] if last.startswith("vault_") else last]
                for cand in _seed_dir(cfg).glob(".*"):
                    if cand.name.lstrip(".") in candidates:
                        seed_name = cand.name
                        break
                if seed_name is None:
                    seed_name = "." + candidates[0]
                expression = "{{ lookup('password', 'vars/" + seed_name + "') }}"
            local_seed = _seed_dir(cfg) / seed_name
            item_name = f"_seeds/{seed_name}"
            if not local_seed.exists() and item_name in item_map:
                local_seed.write_text(item_map[item_name]["password"])
                os.chmod(local_seed, 0o600)
            if local_seed.exists() and item_name in item_map and \
                    sha_text(local_seed.read_text()) != sha_text(item_map[item_name]["password"]):
                print(f"SEED_DIVERGED {path}", file=sys.stderr)
                return 2
            rendered[path] = expression
            # See export(): a renamed seed-ref must render its canonical target
            # too, or the cache only has the deprecated name and the playbooks
            # that read the new one break (2026-12-09: moodle.db.password and
            # monitoring.grafana.admin_password were absent after a refresh).
            if meta["fate"] in ("renamed", "dup-of") and meta["target"]:
                rendered[meta["target"]] = expression
        elif path in item_map:
            rendered[path] = cast(path, item_map[path]["password"], meta["type"])
            if meta["fate"] in ("renamed", "dup-of"):
                target = meta["target"]
                rendered[target] = (cast(target, item_map[target]["password"], meta["type"])
                                    if target in item_map else rendered[path])
        elif meta["fate"] == "dup-of" and meta["target"] in item_map:
            # A deprecated alias that no longer has its own item: the canonical
            # item carries the same value, so keep rendering the old name for the
            # consumers that still reference it.
            rendered[path] = cast(path, item_map[meta["target"]]["password"], meta["type"])
        else:
            missing.append(path)
    if missing:
        for path in missing:
            print(f"MISSING {path}", file=sys.stderr)
        return 1
    overlay_path = Path(cfg["overlay"])
    overlay = yaml.safe_load(overlay_path.read_text()) if overlay_path.exists() else {}
    if isinstance(overlay, dict):
        for path, value in leaves(overlay):
            rendered[path] = value
    text = render_cache(rendered, {})
    previous = _state_read(cfg).get("render_sha")
    if previous and cache_path.exists() and sha_text(cache_path.read_text()) != previous and not force:
        print("LOCAL_EDIT: cache changed since the last render; use --force or push the edit", file=sys.stderr)
        return 2
    tmp = cache_path.with_suffix(".tmp")
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(text)
    os.chmod(tmp, 0o600)
    tmp.replace(cache_path)
    state = _state_read(cfg)
    state["render_sha"] = sha_text(text)
    state["schema"] = cfg["schema"]
    _state_write(cfg, state)
    print(f"refreshed {len(rendered)} leaves")
    return 0


def _seed_files(cfg: dict) -> List[Path]:
    """Dot-seed files in seed_dir, minus generated state/cache/config files.

    seed_dir is the directory that also holds the generated cache, the state
    file, the bootstrap file and the local overlay. A plain `.*` glob therefore
    picks up files that are not seeds (observed: `_seeds/.secrets.state.json`),
    so exclude the configured paths explicitly.
    """
    skip = {
        Path(cfg[key]).resolve()
        for key in ("cache", "state", "bootstrap", "overlay")
        if cfg.get(key)
    }
    return [
        seed for seed in sorted(_seed_dir(cfg).glob(".*"))
        if seed.is_file() and seed.resolve() not in skip
    ]


def push_seed_items(cfg: dict, v) -> int:
    count = 0
    for seed in _seed_files(cfg):
        v.put(f"_seeds/{seed.name}", f"{cfg['folder_prefix']}/_seeds", "_seeds",
              seed.read_text(), "seed-ref")
        count += 1
    return count


def push(cfg: dict, v) -> int:
    existing = {i["name"]: i for i in v.items()}
    rows = ledger_rows(cfg)
    cache = read_cache(cfg)
    created = updated = 0
    rows_by_old = {r["old"]: r for r in rows}
    for path, value in leaves(cache):
        type_ = value_type(path, value)
        if type_ == "seed-ref":
            continue
        payload = str(value)
        old = existing.get(path)
        if not (old and sha(old["password"]) == sha(value)):
            v.put(path, _item_folder(cfg, path), path.split(".")[0], payload, type_)
            created += 0 if old else 1
            updated += 1 if old else 0
        row = rows_by_old.get(path)
        if row and row["fate"] == "renamed":
            target = row["target"]
            target_item = existing.get(target)
            if not (target_item and sha(target_item["password"]) == sha(value)):
                v.put(target, _item_folder(cfg, target), target.split(".")[0], payload, type_)
                created += 1
    seeds = push_seed_items(cfg, v)
    print(f"push: {created} created, {updated} updated, {seeds} seed copie(s), 0 values printed")
    return 0


def migrate(cfg: dict, v, dry_run: bool = False) -> int:
    cache = read_cache(cfg)
    rows = ledger_rows(cfg)
    rows_by_old = {r["old"]: r for r in rows}
    skip = {r["old"] for r in rows if r["fate"] in ("config", "bootstrap", "deleted", "dup-of")}
    plan = [(path, value) for path, value in leaves(cache)
            if value_type(path, value) != "seed-ref" and path not in skip]
    seeds = [s for s in _seed_dir(cfg).glob(".*") if s.is_file()]
    print(f"migrate: {len(plan)} leaves, {len(seeds)} seed file(s), {len(rows)} ledger rows")
    if dry_run:
        return 0
    for path, value in plan:
        v.put(path, _item_folder(cfg, path), path.split(".")[0], str(value), value_type(path, value))
        row = rows_by_old.get(path)
        if row and row["fate"] == "renamed":
            target = row["target"]
            v.put(target, _item_folder(cfg, target), target.split(".")[0], str(value), value_type(path, value))
    written_seeds = push_seed_items(cfg, v)
    deprecated = sorted(r["old"] for r in rows if r["fate"] == "renamed")
    meta = {"schema": cfg["schema"], "deprecated": deprecated, "types": {}, "seed_expr": {}}
    for path, value in leaves(cache):
        if path in skip:
            continue
        meta["types"][path] = value_type(path, value)
        meta["types"].update({r["target"]: r["type"] for r in rows if r["fate"] == "renamed"})
        expr = items.seed_file(path, value, cfg["root"], cfg["seed_dir"])
        if expr:
            meta["seed_expr"][path] = value if isinstance(value, str) else None
    meta["seed_expr"] = {k: val for k, val in meta["seed_expr"].items() if val}
    v.put(cfg["meta_item"], f"{cfg['folder_prefix']}/_meta", "_meta",
          json.dumps(meta, sort_keys=True), "meta")
    print(f"migrate: wrote {len(plan)} + "
          f"{sum(1 for r in rows if r['fate'] == 'renamed')} deprecated-duplicate items, "
          f"{written_seeds} seed copie(s), and _meta")
    return 0


def rename(cfg: dict, v) -> int:
    item_map = {i["name"]: i for i in v.items()}
    moved = 0
    for row in ledger_rows(cfg):
        if row["fate"] != "renamed":
            continue
        item = item_map.get(row["old"])
        if not item:
            continue
        v.delete(row["old"])
        v.put(row["target"], _item_folder(cfg, row["target"]), row["target"].split(".")[0],
              item["password"], item["type"])
        moved += 1
    print(f"rename: {moved} item(s)")
    return 0


def set_value(cfg: dict, v, path: str, raw: str) -> int:
    type_ = "int" if raw.strip().isdigit() and not raw.startswith("0") else "str"
    v.put(path, _item_folder(cfg, path), path.split(".")[0], raw, type_)
    print(f"set {path} ({type_})")
    return 0


def remove(cfg: dict, v, path: str) -> int:
    v.delete(path)
    print(f"removed {path}")
    return 0


def import_cache(cfg: dict, v, root: str) -> int:
    cache = yaml.safe_load((Path(root) / "ansible/plays/vars/secrets.yml").read_text())
    count = 0
    for path, value in leaves(cache):
        if value_type(path, value) == "seed-ref":
            continue
        v.put(path, _item_folder(cfg, path), path.split(".")[0], str(value), value_type(path, value))
        count += 1
    print(f"imported {count} leaves")
    return 0


def refs(cfg: dict, soft: bool = False) -> int:
    rows = ledger_rows(cfg)
    orphans = [r for r in rows if r.get("consumers", "—") == "—"]
    print(f"{len(rows)} rows; {len(orphans)} without a consumer")
    for row in orphans:
        print(f"  {row['old']} -> {row['target']}")
    return 0 if not orphans or soft else 1
