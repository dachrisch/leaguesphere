"""CLI for vwsecrets."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import config, ops, resolve, vault as vault_mod


def _root(args):
    return getattr(args, "root", None) or "."


def _cfg(args, overrides=None):
    root = _root(args)
    merged = dict(overrides or {})
    if getattr(args, "cache", None):
        merged["cache"] = args.cache
    cfg = config.load_config(Path(root), merged)
    cfg["root"] = str(Path(root).resolve())
    return cfg


def _make_vault(cfg, args):
    if getattr(args, "vault", None):
        return vault_mod.JsonVault(Path(args.vault))
    return vault_mod.BwVault(cfg)


def _require_write(args) -> None:
    if not getattr(args, "allow_write", False):
        print("refusing to write without --allow-write", file=sys.stderr)
        raise SystemExit(2)


def cmd_resolve(args) -> int:
    cfg = _cfg(args, {"cache": args.out} if getattr(args, "out", None) else None)
    v = _make_vault(cfg, args)
    rendered, rows = resolve.resolve(cfg, v, allow_missing=getattr(args, "allow_missing", False))
    for r in rows:
        print(r)
    cache_path = resolve.write_cache(cfg, rendered)
    print(f"resolved {len(rendered)} item(s) -> {cache_path}")
    return 0


def cmd_status(args) -> int:
    cfg = _cfg(args)
    try:
        v = _make_vault(cfg, args)
    except Exception as exc:
        if not Path(cfg["cache"]).exists():
            print(f"vault unreachable and no cache: {exc.__class__.__name__}", file=sys.stderr)
            return 2
        print("UNKNOWN: vault unreachable; proceeding from cache")
        return 0
    return ops.status(cfg, v, strict=getattr(args, "strict", False))


def cmd_export(args) -> int:
    cfg = _cfg(args)
    return ops.export(cfg, _make_vault(cfg, args), args.dest)


def cmd_refresh(args) -> int:
    cfg = _cfg(args)
    return ops.refresh(cfg, _make_vault(cfg, args), force=getattr(args, "force", False))


def cmd_push(args) -> int:
    _require_write(args)
    cfg = _cfg(args)
    return ops.push(cfg, _make_vault(cfg, args))


def cmd_migrate(args) -> int:
    if not getattr(args, "dry_run", False):
        _require_write(args)
    cfg = _cfg(args)
    return ops.migrate(cfg, _make_vault(cfg, args), dry_run=getattr(args, "dry_run", False))


def cmd_rename(args) -> int:
    _require_write(args)
    cfg = _cfg(args)
    return ops.rename(cfg, _make_vault(cfg, args))


def cmd_set(args) -> int:
    _require_write(args)
    raw = sys.stdin.read() if args.stdin else os.environ.get("VWSECRET_VALUE", "")
    if not raw:
        print("no value: pipe it on stdin or set VWSECRET_VALUE", file=sys.stderr)
        return 2
    cfg = _cfg(args)
    return ops.set_value(cfg, _make_vault(cfg, args), args.path, raw)


def cmd_rm(args) -> int:
    _require_write(args)
    cfg = _cfg(args)
    return ops.remove(cfg, _make_vault(cfg, args), args.path)


def cmd_import(args) -> int:
    _require_write(args)
    cfg = _cfg(args)
    return ops.import_cache(cfg, _make_vault(cfg, args), args.root)


def cmd_refs(args) -> int:
    cfg = _cfg(args)
    return ops.refs(cfg, soft=getattr(args, "soft", False))


def cmd_lint(args) -> int:
    return ops.lint(_cfg(args))


def cmd_ledger(args) -> int:
    return ops.ledger(_cfg(args))


def _add_common(p):
    p.add_argument("--root", default=argparse.SUPPRESS)
    p.add_argument("--vault", default=argparse.SUPPRESS)
    p.add_argument("--cache", default=argparse.SUPPRESS)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="vwsecrets")
    p.add_argument("--root", default=".", help="repo root")
    p.add_argument("--vault", help="JSON vault path (tests/rehearsal)")
    p.add_argument("--cache", help="cache path (default: <root>/ansible/plays/vars/secrets.yml)")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("resolve")
    _add_common(r)
    r.add_argument("--out", help="override cache output path")
    r.add_argument("--allow-missing", action="store_true")
    r.set_defaults(fn=cmd_resolve)

    s = sub.add_parser("status")
    _add_common(s)
    s.add_argument("--strict", action="store_true")
    s.set_defaults(fn=cmd_status)

    e = sub.add_parser("export")
    _add_common(e)
    e.add_argument("--dest", required=True)
    e.set_defaults(fn=cmd_export)

    rf = sub.add_parser("refresh")
    _add_common(rf)
    rf.add_argument("--force", action="store_true")
    rf.set_defaults(fn=cmd_refresh)

    pu = sub.add_parser("push")
    _add_common(pu)
    pu.add_argument("--allow-write", action="store_true")
    pu.set_defaults(fn=cmd_push)

    mi = sub.add_parser("migrate")
    _add_common(mi)
    mi.add_argument("--dry-run", action="store_true")
    mi.add_argument("--allow-write", action="store_true")
    mi.set_defaults(fn=cmd_migrate)

    rn = sub.add_parser("rename")
    _add_common(rn)
    rn.add_argument("--allow-write", action="store_true")
    rn.set_defaults(fn=cmd_rename)

    st = sub.add_parser("set")
    _add_common(st)
    st.add_argument("path")
    st.add_argument("--stdin", action="store_true")
    st.add_argument("--allow-write", action="store_true")
    st.set_defaults(fn=cmd_set)

    rm = sub.add_parser("rm")
    _add_common(rm)
    rm.add_argument("path")
    rm.add_argument("--allow-write", action="store_true")
    rm.set_defaults(fn=cmd_rm)

    im = sub.add_parser("import")
    im.add_argument("--vault", default=None)
    im.add_argument("--root", required=True)
    im.add_argument("--allow-write", action="store_true")
    im.set_defaults(fn=cmd_import)

    rf2 = sub.add_parser("refs")
    _add_common(rf2)
    rf2.add_argument("--soft", action="store_true")
    rf2.set_defaults(fn=cmd_refs)

    ln = sub.add_parser("lint")
    _add_common(ln)
    ln.set_defaults(fn=cmd_lint)

    lg = sub.add_parser("ledger")
    _add_common(lg)
    lg.set_defaults(fn=cmd_ledger)

    args = p.parse_args(argv)
    try:
        return args.fn(args)
    except SystemExit:
        raise
    except Exception as exc:
        print(f"vwsecrets error: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
