#!/usr/bin/env python3
"""Guard: every view declares the action it is decided on (RBAC R3-1, R31).

The multi-tenant RBAC plan decides every request through one catalogue action
(D12, R31). A view that names none is decided by whatever check it happens to
carry, which is how a route stays open after its app flips to the kernel. This
check makes the declaration visible in the code.

Rules:

- Walk every `*.py` under the root, skipping `tests/`, `migrations/`,
  `scripts/`, `docs/`, `node_modules/` and virtualenvs. Parse with `ast`.
- A *view* is a class with a base whose name ends in `View`, `ViewSet` or
  `APIView` (Django's `View` and its generics, DRF's `APIView`, generics and
  viewsets), directly or through another view class in the scanned tree.
- A view *declares its action* when its class body, or a base class in the
  tree, holds `CanPermission("<action>", ...)` (in `permission_classes` or
  `get_permissions`), or it derives from `CanRequiredMixin` and sets a
  non-empty `can_action = "<action>"`.
- A view without unsafe methods may instead say `public_read = True` and carry
  a docstring that names the public contract. A view *has unsafe methods* when
  it (or a base in the tree) defines `post`/`put`/`patch`/`delete` (or a
  viewset's `create`/`update`/`partial_update`/`destroy`), has an `@action`
  with an unsafe method, or derives from a Django/DRF class that writes
  (`CreateView`, `UpdateAPIView`, `ModelViewSet`, the write mixins, ...).
- Fails: an undeclared view not on the allowlist; `public_read = True` on a
  view with unsafe methods or without a docstring; an allowlist entry for a
  view that is declared now or no longer exists (stale: remove it); a
  duplicate entry; and, with `--base`, an entry that the base's allowlist did
  not have (the list may only shrink).
- Allowlist line: `path/to/file.py::ClassName`, optionally `# reason`. An
  app's entries leave the list when the app flips to the kernel (R3-x).
- Known limits: only classes are seen (the tree has no `@api_view` functions);
  a base imported under another name, or declared through a helper that
  builds `permission_classes` at runtime, is not followed.

Stdlib only (the always-on `scope_coverage` CircleCI job has no project deps).

Run locally with:  python3 scripts/check_view_actions.py --root .
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass, field
from pathlib import Path
import subprocess
import sys

DEFAULT_ALLOWLIST = Path(__file__).resolve().parent / "view_actions_allowlist.txt"
ALLOWLIST_REL = "scripts/view_actions_allowlist.txt"
SKIP_DIRS = {
    "tests",
    "test",
    "migrations",
    "scripts",
    "docs",
    "node_modules",
    "venv",
    ".venv",
    ".git",
    "site-packages",
    "__pycache__",
}
VIEW_SUFFIXES = ("View", "ViewSet", "APIView")
UNSAFE_METHODS = {"post", "put", "patch", "delete"}
UNSAFE_VIEWSET_METHODS = {"create", "update", "partial_update", "destroy"}
# Django / DRF classes that answer unsafe methods themselves.
WRITING_BASES = {
    "BaseCreateView",
    "BaseDeleteView",
    "BaseFormView",
    "BaseUpdateView",
    "CreateAPIView",
    "CreateModelMixin",
    "CreateView",
    "DeleteView",
    "DeletionMixin",
    "DestroyAPIView",
    "DestroyModelMixin",
    "FormView",
    "ListCreateAPIView",
    "LoginView",
    "LogoutView",
    "ModelViewSet",
    "PasswordChangeView",
    "PasswordResetConfirmView",
    "PasswordResetView",
    "ProcessFormView",
    "RetrieveDestroyAPIView",
    "RetrieveUpdateAPIView",
    "RetrieveUpdateDestroyAPIView",
    "UpdateAPIView",
    "UpdateModelMixin",
    "UpdateView",
}


@dataclass
class ViewClass:
    path: str
    name: str
    bases: list[str]
    lineno: int
    has_docstring: bool
    declares: bool = False
    can_action: str | None = None
    mixin: bool = False
    public_read: bool = False
    unsafe: bool = False
    local_bases: list["ViewClass"] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.path}::{self.name}"


def base_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Subscript):
        return base_name(node.value)
    return ""


def _is_can_permission(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and base_name(node.func) == "CanPermission"
        and bool(node.args)
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
        and bool(node.args[0].value)
    )


def _const_str(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _unsafe_action(deco: ast.expr) -> bool:
    """``@action(methods=["post"])`` and friends."""
    if not (isinstance(deco, ast.Call) and base_name(deco.func) == "action"):
        return False
    for kw in deco.keywords:
        if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
            names = {(_const_str(e) or "").lower() for e in kw.value.elts}
            return bool(names & UNSAFE_METHODS)
    return False


def read_class(path: str, node: ast.ClassDef) -> ViewClass:
    view = ViewClass(
        path=path,
        name=node.name,
        bases=[base_name(b) for b in node.bases],
        lineno=node.lineno,
        has_docstring=ast.get_docstring(node) is not None,
    )
    view.declares = any(_is_can_permission(n) for n in ast.walk(node))
    for stmt in node.body:
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            for target in targets:
                if not isinstance(target, ast.Name) or stmt.value is None:
                    continue
                if target.id == "can_action":
                    view.can_action = _const_str(stmt.value) or ""
                elif target.id == "public_read":
                    view.public_read = (
                        isinstance(stmt.value, ast.Constant)
                        and stmt.value.value is True
                    )
                elif target.id == "http_method_names" and isinstance(
                    stmt.value, (ast.List, ast.Tuple)
                ):
                    names = {(_const_str(e) or "").lower() for e in stmt.value.elts}
                    view.unsafe |= bool(names & UNSAFE_METHODS)
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if stmt.name in UNSAFE_METHODS or stmt.name in UNSAFE_VIEWSET_METHODS:
                view.unsafe = True
            if any(_unsafe_action(d) for d in stmt.decorator_list):
                view.unsafe = True
    view.mixin = "CanRequiredMixin" in view.bases
    view.unsafe |= bool(set(view.bases) & WRITING_BASES)
    return view


def walk_tree(root: Path):
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts[:-1]):
            continue
        yield rel.as_posix(), path


def collect(root: Path) -> dict[str, list[ViewClass]]:
    """Every class in the tree, by name (a name can repeat across files)."""
    classes: dict[str, list[ViewClass]] = {}
    for rel, path in walk_tree(root):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        except (SyntaxError, UnicodeDecodeError) as err:
            print(f"{rel}: cannot parse ({err})")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                view = read_class(rel, node)
                classes.setdefault(view.name, []).append(view)
    return classes


def resolve(classes: dict[str, list[ViewClass]]) -> list[ViewClass]:
    """Link local bases and fold inherited facts; return the view classes."""
    for group in classes.values():
        for cls in group:
            for name in cls.bases:
                candidates = classes.get(name, [])
                same_file = [c for c in candidates if c.path == cls.path]
                cls.local_bases.extend(same_file or candidates[:1])

    memo: dict[int, tuple[bool, bool, bool, bool, str | None]] = {}

    def facts(cls: ViewClass, seen=()):
        if id(cls) in memo:
            return memo[id(cls)]
        is_view = any(b.endswith(VIEW_SUFFIXES) for b in cls.bases)
        declares, unsafe, mixin, action = (
            cls.declares,
            cls.unsafe,
            cls.mixin,
            cls.can_action,
        )
        for base in cls.local_bases:
            if base is cls or id(base) in seen:
                continue
            b_view, b_decl, b_unsafe, b_mixin, b_action = facts(base, seen + (id(cls),))
            is_view |= b_view
            declares |= b_decl
            unsafe |= b_unsafe
            mixin |= b_mixin
            if action is None:
                action = b_action
        result = (is_view, declares, unsafe, mixin, action)
        memo[id(cls)] = result
        return result

    views = []
    for group in classes.values():
        for cls in group:
            is_view, declares, unsafe, mixin, action = facts(cls)
            if not is_view:
                continue
            cls.unsafe = unsafe
            cls.declares = declares or (mixin and bool(action))
            views.append(cls)
    return sorted(views, key=lambda v: v.key)


def read_allowlist(text: str) -> tuple[list[str], list[str]]:
    """Return (entries in order, malformed lines)."""
    entries, bad = [], []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if "::" not in line or not line.split("::", 1)[0].endswith(".py"):
            bad.append(raw)
            continue
        entries.append(line)
    return entries, bad


def base_allowlist(root: Path, base: str) -> set[str] | None:
    result = subprocess.run(
        ["git", "show", f"{base}:{ALLOWLIST_REL}"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None  # the list is new on this branch
    return set(read_allowlist(result.stdout)[0])


def check(root: Path, allowlist_text: str, base_entries: set[str] | None) -> list:
    errors = []
    views = resolve(collect(root))
    by_key = {v.key: v for v in views}
    entries, bad = read_allowlist(allowlist_text)
    errors += [f"allowlist: malformed line {line!r}" for line in bad]
    seen = set()
    for entry in entries:
        if entry in seen:
            errors.append(f"allowlist: duplicate entry {entry}")
        seen.add(entry)
    listed = set(entries)

    for view in views:
        if view.public_read and view.unsafe:
            errors.append(
                f"{view.key} (line {view.lineno}): public_read on a view with "
                "unsafe methods; name a CanPermission/CanRequiredMixin action"
            )
            continue
        if view.public_read and not view.has_docstring:
            errors.append(
                f"{view.key} (line {view.lineno}): public_read needs a docstring "
                "naming the public contract"
            )
            continue
        declared = view.declares or view.public_read
        if declared and view.key in listed:
            errors.append(f"allowlist: {view.key} declares its action now; remove it")
        elif not declared and view.key not in listed:
            kind = "with unsafe methods " if view.unsafe else ""
            errors.append(
                f"{view.key} (line {view.lineno}): view {kind}declares no action; "
                'add CanPermission("<action>") or CanRequiredMixin with can_action'
                + ("" if view.unsafe else ", or public_read = True with a docstring")
            )
    for entry in sorted(listed - set(by_key)):
        errors.append(f"allowlist: {entry} is not a view any more; remove it")
    if base_entries is not None:
        for entry in sorted(listed - base_entries):
            errors.append(
                f"allowlist: {entry} is new; the list may only shrink "
                "(declare the view's action instead)"
            )
    return errors


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--allowlist", type=Path, default=DEFAULT_ALLOWLIST)
    parser.add_argument(
        "--base", help="git ref whose allowlist this one may only shrink from"
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    text = args.allowlist.read_text(encoding="utf-8")
    base_entries = base_allowlist(root, args.base) if args.base else None
    errors = check(root, text, base_entries)
    for error in errors:
        print(error)
    entries = len(read_allowlist(text)[0])
    if errors:
        print(f"check_view_actions FAILED: {len(errors)} problem(s)")
        return 1
    print(
        f"check_view_actions OK: every view declares its action or is one of "
        f"{entries} allowlisted views"
    )
    return 0


if (
    __name__ == "__main__"
):  # pragma: no cover - run as a program in test_the_script_runs_as_a_program
    sys.exit(main())
