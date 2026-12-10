"""Vault backends: in-memory JSON (tests/rehearsal) and the `bw` CLI."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol


class Vault(Protocol):
    def items(self) -> List[Dict[str, Any]]: ...
    def put(self, name: str, folder: str, username: str, password: str, type_: str) -> None: ...
    def delete(self, name: str) -> None: ...


class JsonVault:
    """Deterministic file backend for tests and rehearsal. No credentials."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {"folders": [], "items": []}

    def _save(self) -> None:
        self.path.write_text(json.dumps(self.data, indent=1, sort_keys=True))
        os.chmod(self.path, 0o600)

    def items(self) -> List[Dict[str, Any]]:
        return list(self.data["items"])

    def put(self, name: str, folder: str, username: str, password: str, type_: str) -> None:
        for item in self.data["items"]:
            if item["name"] == name:
                item.update(folder=folder, username=username, password=password, type=type_)
                self._save()
                return
        self.data["items"].append({
            "id": hashlib.sha256(name.encode()).hexdigest()[:16],
            "name": name, "folder": folder, "username": username,
            "password": password, "type": type_,
        })
        if folder not in self.data["folders"]:
            self.data["folders"].append(folder)
        self._save()

    def delete(self, name: str) -> None:
        self.data["items"] = [i for i in self.data["items"] if i["name"] != name]
        self._save()


class BwVault:
    """Bitwarden CLI backend. Never echoes a value."""

    def __init__(self, cfg: dict):
        from . import auth
        self.cfg = cfg
        self.folder_name = cfg["folder"]
        self.session = auth.unlock(cfg)
        self._folder_id_cache: Optional[str] = None
        self._item_index: Optional[Dict[str, Dict[str, Any]]] = None

    def _bw(self, *args, stdin: Optional[dict] = None) -> str:
        env = dict(os.environ, BW_SESSION=self.session, BW_SERVER=self.cfg["server"])
        encoded = base64.b64encode(json.dumps(stdin).encode()).decode() if stdin is not None else None
        proc = subprocess.run(
            ["bw", *args], input=encoded, capture_output=True, text=True,
            env=env, timeout=120,
        )
        if proc.returncode != 0:
            if proc.returncode == 1 and not (proc.stdout or "").strip() and stdin is None:
                return ""
            raise RuntimeError("bw %s failed (rc=%d): %s"
                               % (" ".join(args[:2]), proc.returncode,
                                  (proc.stderr or "").strip().splitlines()[-1][:160]
                                  if (proc.stderr or "").strip() else ""))
        return proc.stdout or ""

    def _folder_id(self) -> str:
        if self._folder_id_cache:
            return self._folder_id_cache
        raw = self._bw("list", "folders")
        folders = json.loads(raw or "[]")
        folder = next((f for f in folders if f.get("name") == self.folder_name), None)
        if folder and folder.get("id"):
            self._folder_id_cache = folder["id"]
            return self._folder_id_cache
        created = self._bw("create", "folder", stdin={"name": self.folder_name})
        self._folder_id_cache = json.loads(created)["id"]
        return self._folder_id_cache

    def items(self) -> List[Dict[str, Any]]:
        try:
            self._bw("sync")
        except Exception:
            pass
        raw = self._bw("list", "items", "--folderid", self._folder_id())
        out = []
        for item in json.loads(raw or "[]"):
            out.append({
                "id": item.get("id"),
                "name": item.get("name"),
                "folder": item.get("folderId") or "",
                "username": "",
                "password": item.get("notes") or "",
                "type": "str",
            })
        return out

    def index_items(self) -> Dict[str, Dict[str, Any]]:
        if self._item_index is None:
            self._item_index = {i["name"]: i for i in self.items()}
        return self._item_index

    def put(self, name: str, folder: str, username: str, password: str, type_: str) -> None:
        idx = self.index_items()
        payload = {"folderId": self._folder_id(), "type": 2, "name": name,
                   "notes": password, "secureNote": {"type": 0}}
        existing = idx.get(name)
        attempts = 0
        while attempts < 2:
            attempts += 1
            try:
                if existing and existing.get("id"):
                    self._bw("edit", "item", existing["id"], stdin=payload)
                    idx[name] = {"id": existing["id"], "name": name, "password": password}
                else:
                    new_id = None
                    created = self._bw("create", "item", stdin=payload)
                    try:
                        new_id = json.loads(created).get("id")
                        if new_id:
                            payload["id"] = new_id
                    except Exception:
                        pass
                    idx[name] = {"id": new_id, "name": name, "password": password}
                return
            except RuntimeError as exc:
                msg = str(exc).lower()
                if ("locked" in msg or "invalid master" in msg or "invalid_grant" in msg) and attempts < 2:
                    from . import auth
                    self.session = auth.unlock(self.cfg)
                    continue
                raise

    def delete(self, name: str) -> None:
        idx = self.index_items()
        existing = idx.get(name)
        if existing and existing.get("id"):
            self._bw("delete", "item", existing["id"])
            idx.pop(name, None)
