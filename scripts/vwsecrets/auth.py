"""Hardened Vaultwarden/Bitwarden CLI authentication.

Extracted from servyy-container `scripts/vwsecret` BwVault._unlock and the
unlock.yml flow. Never echoes or logs a secret value; only lengths and class
names are reported.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Optional, Tuple


def api_credentials(root: str, bootstrap: str, cache: str) -> Tuple[str, str]:
    """Resolve API key from bootstrap -> cache -> env."""
    for source in (bootstrap, cache):
        p = Path(source)
        if not p.exists():
            continue
        try:
            import yaml
            doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except Exception:
            continue
        api = (doc or {}).get("vaultwarden_api") or {}
        if api.get("client_id") and api.get("client_secret"):
            return str(api["client_id"]), str(api["client_secret"])
    env_id = os.environ.get("BW_CLIENTID") or os.environ.get("VWSECRET_CLIENT_ID")
    env_secret = os.environ.get("BW_CLIENTSECRET") or os.environ.get("VWSECRET_CLIENT_SECRET")
    if env_id and env_secret:
        return env_id, env_secret
    raise RuntimeError(
        "no Vaultwarden API credentials: set vaultwarden_api in bootstrap/cache, "
        "or BW_CLIENTID/BW_CLIENTSECRET")


def master_password(master_password_file: Optional[str] = None) -> str:
    """Resolve master password from file or VWSECRET_MASTER env."""
    if master_password_file:
        p = Path(master_password_file).expanduser()
        if p.exists():
            return p.read_text().strip()
    key = Path.home() / ".ssh" / "vw.key"
    if key.exists():
        return key.read_text().strip()
    val = os.environ.get("VWSECRET_MASTER") or os.environ.get("VW_MASTER")
    if val:
        return val
    raise RuntimeError("no master password: create ~/.ssh/vw.key or set VWSECRET_MASTER")


def _classify_login(text: str) -> Optional[str]:
    t = text.lower()
    if "already logged in" in t:
        return None
    if "incorrect client_secret" in t or "invalid api key" in t or "invalid client_id" in t:
        return "api-key-rejected"
    if "too many" in t or "429" in t or "rate limit" in t:
        return "rate-limited"
    if ("fetcherror" in t or "econnrefused" in t or "enotfound" in t
            or "etimedout" in t or "unable to fetch serverconfig" in t
            or "socket hang up" in t):
        return "server-unreachable"
    return "unknown"


def _classify_unlock(text: str) -> str:
    t = text.lower()
    if "invalid master password" in t:
        return "wrong-password"
    if "too many" in t or "429" in t:
        return "rate-limited"
    if "fetcherror" in t or "econnrefused" in t or "enotfound" in t or "etimedout" in t:
        return "server-unreachable"
    if "not logged in" in t:
        return "not-logged-in"
    return "unknown"


def unlock(cfg: dict) -> str:
    """Authenticate + unlock, returning a BW_SESSION string. Never prints values."""
    server = cfg["server"]
    client_id, client_secret = api_credentials(cfg["root"], cfg["bootstrap"], cfg["cache"])
    mp = master_password(cfg.get("master_password_file"))
    device_id = hashlib.sha256(b"vwsecrets").hexdigest()[:32]
    env = dict(os.environ, BW_SERVER=server, BW_CLIENTID=client_id,
               BW_CLIENTSECRET=client_secret, BW_DEVICE_IDENTIFIER=device_id)

    # login (tolerate "already logged in")
    subprocess.run(["bw", "login", "--apikey"], capture_output=True, text=True,
                   env=env, timeout=120)

    # lock first so unlock always prints a session
    subprocess.run(["bw", "lock"], capture_output=True, text=True, env=env, timeout=120)

    session = ""
    for _ in range(2):
        proc = subprocess.run(
            ["bw", "unlock", "--raw", "--passwordenv", "VWSECRET_MASTER"],
            capture_output=True, text=True, timeout=120,
            env=dict(env, VWSECRET_MASTER=mp),
        )
        if proc.returncode != 0:
            raise RuntimeError("bw unlock failed (%s): %s"
                               % (_classify_unlock(proc.stderr or ""), (proc.stderr or "").strip()[:120]))
        session = (proc.stdout or "").strip()
        if session:
            break
    if not session:
        raise RuntimeError("bw unlock returned an empty session; check the master password")
    return session
