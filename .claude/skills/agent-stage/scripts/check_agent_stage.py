#!/usr/bin/env python3
"""Check an agent-stage side's /health/version/ without printing credentials.

Usage:
  python3 check_agent_stage.py --secret <secret_agent_stage.yaml> \
      --side ref --expect-sha <phase-base-sha>

Prints only the HTTP status, the reported sha and PASS/FAIL. Never prints the
basic-auth user or password.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROUTES = {
    "ref": "https://4c674588450f112f.tqmkqsd5pajm.opentunnel.xyz",
    "cand": "https://12b40f208cf3024f.tqmkqsd5pajm.opentunnel.xyz",
}


def block_secret(text: str, key: str) -> str:
    """Read key inside the top-level agent_stage mapping."""
    match = re.search(rf"^agent_stage:\s*(?:\n|$)", text, re.M)
    if match is None:
        raise SystemExit("secret file has no agent_stage block")
    tail = text[match.end() :]
    nested = re.search(rf"^\s{{2}}{re.escape(key)}:\s*(.+?)\s*$", tail, re.M)
    if nested is None:
        raise SystemExit(f"agent_stage has no {key}")
    return nested.group(1).strip().strip('"').strip("'")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--secret", required=True, type=Path)
    parser.add_argument("--side", choices=sorted(ROUTES), default="ref")
    parser.add_argument("--url", default=None, help="override the known route URL")
    parser.add_argument("--expect-sha", default=None)
    args = parser.parse_args()

    secret = args.secret.read_text(encoding="utf-8")
    user = block_secret(secret, "basic_auth_user")
    password = block_secret(secret, "basic_auth_password")
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    url = (args.url or ROUTES[args.side]).rstrip("/") + "/health/version/"

    request = urllib.request.Request(
        url, headers={"Authorization": f"Basic {token}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status = response.status
            body = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        status = error.code
        body = error.read().decode("utf-8", "replace")

    print(f"HTTP {status}")
    try:
        sha = str(json.loads(body).get("sha", "<no sha key>"))
    except json.JSONDecodeError:
        print("body=" + body[:500])
        return 1
    print(f"sha={sha}")

    if args.expect_sha is None:
        return 0 if status == 200 else 1
    ok = status == 200 and sha == args.expect_sha
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
