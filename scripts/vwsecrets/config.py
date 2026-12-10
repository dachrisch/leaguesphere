"""Configuration loading for vwsecrets.

Precedence (highest first): explicit CLI overrides -> environment variables ->
`.vwsecret.yml` at repo root -> built-in defaults. Nothing here reads or prints
secret values.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional

try:
    import yaml
except Exception:  # pragma: no cover - yaml is a hard dependency at runtime
    yaml = None


DEFAULTS: Dict[str, Any] = {
    "folder": None,  # resolved from repo name when None
    "server": "https://pass.lehel.xyz",
    "cache": "ansible/plays/vars/secrets.yml",
    "state": "ansible/plays/vars/.secrets.state.json",
    "bootstrap": "ansible/plays/vars/bootstrap.yml",
    "overlay": "ansible/plays/vars/secrets.local.yml",
    "ledger": "docs/secrets-fate-ledger.md",
    "inventory_script": "scripts/secrets-inventory.py",
    "master_password_file": None,  # None -> ~/.ssh/vw.key
    "optional": [],
    "folder_prefix": "ansible",
    "seed_dir": "ansible/plays/vars",
    "meta_item": "_meta",
    "schema": 1,
    "wanted": [],
    "files": {},
}


def _repo_name(root: Path) -> str:
    return root.name or "secrets"


def load_config(root: Path, overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Load and merge configuration. Returns an absolute-path-resolved dict."""
    root = Path(root).resolve()
    cfg: Dict[str, Any] = dict(DEFAULTS)
    cfg_path = root / ".vwsecret.yml"
    if cfg_path.is_file() and yaml is not None:
        try:
            doc = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
        except Exception:
            doc = {}
        if isinstance(doc, dict):
            for k, v in doc.items():
                if v is not None:
                    cfg[k] = v

    # Environment overrides
    env_map = {
        "VWSECRET_SERVER": "server",
        "VWSECRET_FOLDER": "folder",
        "VWSECRET_CACHE": "cache",
        "VWSECRET_STATE": "state",
        "VWSECRET_BOOTSTRAP": "bootstrap",
        "VWSECRET_OVERLAY": "overlay",
        "VWSECRET_LEDGER": "ledger",
        "VWSECRET_MASTER_PASSWORD_FILE": "master_password_file",
    }
    for env_key, cfg_key in env_map.items():
        val = os.environ.get(env_key)
        if val:
            cfg[cfg_key] = val

    if overrides:
        for k, v in overrides.items():
            if v is not None:
                cfg[k] = v

    if not cfg.get("folder"):
        cfg["folder"] = _repo_name(root)

    # Resolve relative paths against root
    for key in ("cache", "state", "bootstrap", "overlay", "ledger", "inventory_script",
                "master_password_file"):
        val = cfg.get(key)
        if isinstance(val, str) and val and not os.path.isabs(val) and key != "master_password_file":
            cfg[key] = str((root / val).resolve())
        elif key == "master_password_file" and isinstance(val, str) and val and not os.path.isabs(val):
            cfg[key] = str(Path(val).expanduser())

    cfg["root"] = str(root)
    cfg["optional"] = list(cfg.get("optional") or [])
    return cfg
