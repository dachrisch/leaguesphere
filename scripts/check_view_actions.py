#!/usr/bin/env python3
"""Guard: every view declares the action it is decided on (RBAC R3-1, R31).

The multi-tenant RBAC plan decides every request through one catalogue action
(D12, R31). A view that names none is decided by whatever check it happens to
carry, which is how a route stays open after its app flips to the kernel. This
check makes the declaration visible in the code.

Rules:

- Walk every `*.py` under the root, skipping `tests/`, `migrations/`,
  `scripts/`, `docs/`, `node_modules/`, virtualenvs and test modules
  (`tests.py`, `test_*.py`, `*_test.py`, `conftest.py`). Parse with `ast`.
  Names are resolved through each module's imports (aliases included) to the
  class or function they name in the tree.
- A *class view* is a top-level class with a base that is a view: a class in
  the tree that is one, or an outside class whose name ends in `View`,
  `ViewSet` or `APIView` (or is a known DRF view such as `ObtainAuthToken`).
- A *function view* is a top-level function that a URL conf (a module with
  `urlpatterns`) routes through `path()`/`re_path()`, unwrapped from
  decorators applied in the URL conf (`login_required(views.x)`). A route
  that names a function or class in the tree that cannot be found fails the
  check (fail closed), and so does a string-form route (`path("x/",
  "app.views.f")`). A function view *declares its action* with the
  `@can_required("<action>", ...)` decorator (`core.authz.views`, R3-5),
  which also enforces it; the action must be a key of the catalogue.
- A class view *declares its action* when `permission_classes`, or a
  `return` of `get_permissions`, holds `CanPermission("<action>")` (or
  `action="<action>"`), or it derives from `CanRequiredMixin` (placed before
  the view base, else its `dispatch` never runs) with a non-empty
  `can_action`. Declarations are inherited from bases in the tree, unless
  the class assigns its own `permission_classes` or defines its own
  `get_permissions` (DRF uses those as they are). Every action named this
  way, by any class, must be a key of the catalogue in `access/actions.py`.
- A view without unsafe methods may instead be a *public read*: a class says
  `public_read = True` (inherited, and ended by an explicit `False`), a
  function view says `f.public_read = True` next to its definition and is
  limited to safe methods (`@require_safe` / `@require_GET`). Either needs a
  docstring that names the public contract. Health checks and error pages
  leave the list this way: they need no action.
- A view that only changes the signed-in user's own context (their active
  league, the link of their own account) may instead be *self-service*: a
  class says `self_service = True` (inherited, and ended by an explicit
  `False`), a function view says `f.self_service = True` next to its
  definition and names its methods (`@require_POST` /
  `@require_http_methods`). It may write: no right is granted for acting on
  one's own context, so no catalogue action fits. It needs a docstring that
  says whose context it changes and where the membership or ownership is
  checked. A view cannot be both a public read and self-service.
- *Unsafe methods*: a `post`/`put`/`patch`/`delete` method (or a viewset's
  `create`/`update`/`partial_update`/`destroy`), also as an assignment
  (`post = get`); an `@action` or `@x.mapping.<method>` with an unsafe
  method; a writing Django/DRF/formtools base (`CreateView`, `UpdateAPIView`,
  `ModelViewSet`, `RedirectView`, `SessionWizardView`, ...). An explicit
  `http_method_names` decides on its own.
- Allowlist line: `path/to/file.py::Name [writes|unknown]  # note`. The flag
  is checked: `writes` for a view with unsafe methods (a function view with
  `require_POST`/`require_http_methods` naming one), `unknown` for a function
  view without such a decorator, none for a read-only view.
- Fails: an undeclared view not on the list; a misplaced `CanRequiredMixin`;
  `public_read` on a view with unsafe methods or without a docstring;
  `self_service` without a docstring, on a function view that names no
  methods, or together with `public_read`; an entry
  whose view declares its action now or no longer exists, or whose flag is
  wrong; a duplicate entry; two top-level classes of one name in a file; and,
  with `--base`, an entry the base's list did not have, or one that gained a
  flag (the list may only shrink). The base is the merge-base with `--base`;
  an unreadable base fails, and only a base without the list (its first run)
  skips the shrink check.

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
KNOWN_VIEWS = {"ObtainAuthToken"}
UNSAFE_METHODS = {"post", "put", "patch", "delete"}
UNSAFE_VIEWSET_METHODS = {"create", "update", "partial_update", "destroy"}
# Django / DRF / formtools classes that answer unsafe methods themselves.
WRITING_BASES = {
    "BaseCreateView",
    "BaseDeleteView",
    "BaseFormView",
    "BaseUpdateView",
    "CookieWizardView",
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
    "NamedUrlCookieWizardView",
    "NamedUrlSessionWizardView",
    "NamedUrlWizardView",
    "PasswordChangeView",
    "PasswordResetConfirmView",
    "PasswordResetView",
    "ProcessFormView",
    "RedirectView",
    "RetrieveDestroyAPIView",
    "RetrieveUpdateAPIView",
    "RetrieveUpdateDestroyAPIView",
    "SessionWizardView",
    "UpdateAPIView",
    "UpdateModelMixin",
    "UpdateView",
    "WizardView",
}
ROUTE_CALLS = {"path", "re_path", "url"}
CATALOGUE = "access.actions"
WRITES, UNKNOWN = "writes", "unknown"
FLAGS = {"", WRITES, UNKNOWN}


class BaseError(Exception):
    """The ``--base`` ref cannot be read."""


@dataclass
class Module:
    rel: str
    dotted: str
    tree: ast.Module
    imports: dict = field(default_factory=dict)  # local -> (module, name|None)
    classes: dict = field(default_factory=dict)  # name -> ClassDef
    funcs: dict = field(default_factory=dict)  # name -> FunctionDef
    duplicates: list = field(default_factory=list)
    public_funcs: set = field(default_factory=set)  # f.public_read = True
    self_service_funcs: set = field(default_factory=set)  # f.self_service = True


@dataclass
class Facts:
    is_view: bool = False
    declares: bool = False
    unsafe: bool = False
    mixin: bool = False
    action: str | None = None
    public_read: bool = False
    self_service: bool = False
    misplaced_mixin: bool = False
    # the class body's own say, never inherited
    sets_permissions: bool = False  # assigns permission_classes / get_permissions
    sets_public_read: bool = False
    sets_self_service: bool = False
    named: set = field(default_factory=set)  # actions it names


@dataclass
class Finding:
    key: str
    lineno: int
    kind: str  # "class" or "function"
    flag: str  # "", WRITES, UNKNOWN
    declares: bool = False
    public_read: bool = False
    self_service: bool = False
    has_docstring: bool = False
    misplaced_mixin: bool = False


def last_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Subscript):
        return last_name(node.value)
    return ""


def dotted(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        head = dotted(node.value)
        return f"{head}.{node.attr}" if head else None
    if isinstance(node, ast.Subscript):
        return dotted(node.value)
    return None


def const_str(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


# --- the tree ---------------------------------------------------------------


def walk_tree(root: Path):
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts[:-1]):
            continue
        if _is_test_module(rel.name):
            continue
        yield rel.as_posix(), path


def _is_test_module(name: str) -> bool:
    return (
        name in ("tests.py", "conftest.py")
        or name.startswith("test_")
        or name.endswith("_test.py")
    )


def module_name(rel: str) -> str:
    parts = rel[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def read_imports(mod: Module) -> None:
    package = mod.dotted.split(".")
    if not mod.rel.endswith("__init__.py"):
        package = package[:-1]
    for node in mod.tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    mod.imports[alias.asname] = (alias.name, None)
                else:
                    head = alias.name.split(".")[0]
                    mod.imports[head] = (head, None)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                anchor = package[: len(package) - (node.level - 1)]
                base = ".".join(anchor + ([base] if base else []))
            for alias in node.names:
                mod.imports[alias.asname or alias.name] = (base, alias.name)


def collect(root: Path) -> tuple[dict, list]:
    """Every module in the tree, by dotted name; parse problems."""
    modules, problems = {}, []
    for rel, path in walk_tree(root):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        except (SyntaxError, UnicodeDecodeError) as err:
            print(f"{rel}: cannot parse ({err})")
            continue
        mod = Module(rel=rel, dotted=module_name(rel), tree=tree)
        read_imports(mod)
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                if node.name in mod.classes:
                    mod.duplicates.append(node)
                mod.classes[node.name] = node
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                mod.funcs[node.name] = node
            elif (
                isinstance(node, ast.Assign)
                and isinstance(node.value, ast.Constant)
                and node.value.value is True
            ):
                for target in node.targets:
                    if isinstance(target, ast.Attribute) and isinstance(
                        target.value, ast.Name
                    ):
                        if target.attr == "public_read":
                            mod.public_funcs.add(target.value.id)
                        elif target.attr == "self_service":
                            mod.self_service_funcs.add(target.value.id)
        modules[mod.dotted] = mod
    return modules, problems


class Resolver:
    def __init__(self, root: Path, modules: dict):
        self.root = root
        self.modules = modules
        self.tops = {m.split(".")[0] for m in modules}

    def in_tree(self, dotted_name: str) -> bool:
        return dotted_name.split(".")[0] in self.tops

    def lookup(self, module: str, name: str, depth=0):
        """("class"|"func", Module, node), ("module", Module, None),
        ("external", name), or None when the tree should have it."""
        mod = self.modules.get(module)
        if mod is None:
            sub = self.modules.get(f"{module}.{name}") if module else None
            if sub is not None:
                return ("module", sub, None)
            return None if self.in_tree(module) else ("external", name)
        if name in mod.classes:
            return ("class", mod, mod.classes[name])
        if name in mod.funcs:
            return ("func", mod, mod.funcs[name])
        sub = self.modules.get(f"{module}.{name}")
        if sub is not None:
            return ("module", sub, None)
        if name in mod.imports and depth < 8:
            return self.resolve_local(mod, name, depth + 1)
        return None

    def resolve_local(self, mod: Module, name: str, depth=0):
        if name in mod.classes:
            return ("class", mod, mod.classes[name])
        if name in mod.funcs:
            return ("func", mod, mod.funcs[name])
        if name not in mod.imports:
            return ("external", name)  # a builtin or a star import
        module, orig = mod.imports[name]
        if orig is None:
            target = self.modules.get(module)
            if target is not None:
                return ("module", target, None)
            return None if self.in_tree(module) else ("external", name)
        return self.lookup(module, orig, depth)

    def resolve(self, mod: Module, node: ast.expr):
        name = dotted(node)
        if name is None:
            return ("external", last_name(node))
        head, *rest = name.split(".")
        found = self.resolve_local(mod, head)
        for part in rest:
            if found is None or found[0] == "external":
                return ("external", part) if found else None
            if found[0] != "module":
                return ("external", part)  # an attribute of a class or func
            found = self.lookup(found[1].dotted, part)
        return found


# --- class views ------------------------------------------------------------


def _can_permission_action(node: ast.AST, mod: Module) -> str | None:
    """The action a ``CanPermission(...)`` call names, else None."""
    if not isinstance(node, ast.Call):
        return None
    name = last_name(node.func)
    if isinstance(node.func, ast.Name) and name in mod.imports:
        name = mod.imports[name][1] or name
    if name != "CanPermission":
        return None
    action = const_str(node.args[0]) if node.args else None
    for kw in node.keywords:
        if kw.arg == "action":
            action = const_str(kw.value)
    return action or None


def _named(tree: ast.AST, mod: Module) -> set:
    found = (_can_permission_action(n, mod) for n in ast.walk(tree))
    return {action for action in found if action}


def _unsafe_decorator(deco: ast.expr) -> bool:
    """``@action(methods=["post"])`` and ``@x.mapping.delete``."""
    if isinstance(deco, ast.Attribute):
        return (
            isinstance(deco.value, ast.Attribute)
            and deco.value.attr == "mapping"
            and deco.attr in UNSAFE_METHODS
        )
    if not (isinstance(deco, ast.Call) and last_name(deco.func) == "action"):
        return False
    for kw in deco.keywords:
        if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
            names = {(const_str(e) or "").lower() for e in kw.value.elts}
            return bool(names & UNSAFE_METHODS)
    return False


def own_facts(node: ast.ClassDef, mod: Module):
    """What the class body says by itself; ``methods`` is the explicit
    ``http_method_names`` (or None)."""
    facts = Facts()
    methods = None
    for stmt in node.body:
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            for target in targets:
                if not isinstance(target, ast.Name) or stmt.value is None:
                    continue
                if target.id in UNSAFE_METHODS | UNSAFE_VIEWSET_METHODS:
                    facts.unsafe = True
                elif target.id == "permission_classes":
                    facts.sets_permissions = True
                    facts.named |= _named(stmt.value, mod)
                elif target.id == "can_action":
                    facts.action = const_str(stmt.value) or ""
                elif target.id == "public_read":
                    facts.sets_public_read = True
                    facts.public_read = (
                        isinstance(stmt.value, ast.Constant)
                        and stmt.value.value is True
                    )
                elif target.id == "self_service":
                    facts.sets_self_service = True
                    facts.self_service = (
                        isinstance(stmt.value, ast.Constant)
                        and stmt.value.value is True
                    )
                elif target.id == "http_method_names" and isinstance(
                    stmt.value, (ast.List, ast.Tuple)
                ):
                    methods = {(const_str(e) or "").lower() for e in stmt.value.elts}
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if stmt.name in UNSAFE_METHODS | UNSAFE_VIEWSET_METHODS:
                facts.unsafe = True
            if any(_unsafe_decorator(d) for d in stmt.decorator_list):
                facts.unsafe = True
            if stmt.name == "get_permissions":
                facts.sets_permissions = True
                for ret in ast.walk(stmt):
                    if isinstance(ret, ast.Return) and ret.value is not None:
                        facts.named |= _named(ret.value, mod)
    facts.declares = bool(facts.named)
    return facts, methods


MIXIN_HOME = ("core/authz/views.py", "CanRequiredMixin")


class ClassFacts:
    def __init__(self, resolver: Resolver):
        self.resolver = resolver
        self.memo: dict = {}
        self.active: set = set()

    def base(self, mod: Module, expr: ast.expr) -> Facts:
        found = self.resolver.resolve(mod, expr)
        if found is not None and found[0] == "class":
            return self.of(found[1], found[2])
        name = found[1] if found and found[0] == "external" else last_name(expr)
        return Facts(
            is_view=name.endswith(VIEW_SUFFIXES) or name in KNOWN_VIEWS,
            unsafe=name in WRITING_BASES,
            mixin=name == "CanRequiredMixin",
        )

    def of(self, mod: Module, node: ast.ClassDef) -> Facts:
        key = (mod.rel, node.name, node.lineno)
        if key in self.memo:
            return self.memo[key]
        if key in self.active:
            return Facts()  # a cycle through a name collision
        self.active.add(key)
        facts, methods = own_facts(node, mod)
        # the adapter itself, imported from the tree (not only by name)
        facts.mixin = (mod.rel, node.name) == MIXIN_HOME
        inherited_declares = inherited_public = inherited_self = False
        first_view = None
        mixin_at = None
        for index, expr in enumerate(node.bases):
            b = self.base(mod, expr)
            if b.mixin and mixin_at is None:
                mixin_at = index
            if b.is_view and first_view is None and not b.mixin:
                first_view = index
            facts.is_view |= b.is_view
            inherited_declares |= b.declares
            facts.unsafe |= b.unsafe
            facts.mixin |= b.mixin
            inherited_public |= b.public_read
            inherited_self |= b.self_service
            facts.misplaced_mixin |= b.misplaced_mixin
            if facts.action is None:
                facts.action = b.action
        # DRF reads the subclass's own permission_classes / get_permissions as
        # they are, and an explicit public_read = False ends an inherited True
        if not facts.sets_permissions:
            facts.declares |= inherited_declares
        if not facts.sets_public_read:
            facts.public_read |= inherited_public
        if not facts.sets_self_service:
            facts.self_service |= inherited_self
        if mixin_at is not None and first_view is not None and first_view < mixin_at:
            facts.misplaced_mixin = True
        if methods is not None:
            facts.unsafe = bool(methods & UNSAFE_METHODS)
        self.active.discard(key)
        self.memo[key] = facts
        return facts


# --- function views ---------------------------------------------------------


def _route_target(call: ast.Call) -> ast.expr | None:
    if len(call.args) >= 2:
        return call.args[1]
    for kw in call.keywords:
        if kw.arg == "view":
            return kw.value
    return None


def can_required_action(node: ast.FunctionDef, mod: Module) -> str | None:
    """The action a ``@can_required("<action>", ...)`` decorator names, else None."""
    for deco in node.decorator_list:
        if not isinstance(deco, ast.Call):
            continue
        name = last_name(deco.func)
        if isinstance(deco.func, ast.Name) and name in mod.imports:
            name = mod.imports[name][1] or name
        if name != "can_required":
            continue
        action = const_str(deco.args[0]) if deco.args else None
        for kw in deco.keywords:
            if kw.arg == "action":
                action = const_str(kw.value)
        return action or None
    return None


def function_flag(node: ast.FunctionDef) -> str:
    for deco in node.decorator_list:
        name = last_name(deco.func if isinstance(deco, ast.Call) else deco)
        if name == "require_POST":
            return WRITES
        if name in ("require_GET", "require_safe"):
            return ""
        if name == "require_http_methods" and isinstance(deco, ast.Call):
            arg = deco.args[0] if deco.args else None
            if isinstance(arg, (ast.List, ast.Tuple)):
                names = {(const_str(e) or "").lower() for e in arg.elts}
                return WRITES if names & UNSAFE_METHODS else ""
    return UNKNOWN


def function_views(resolver: Resolver, problems: list, keys: set | None = None) -> dict:
    """Routed function views by key; route problems go to ``problems``.

    ``keys`` is the catalogue: a ``@can_required`` action outside it is a
    problem (``None``: a tree without the catalogue, as in the fixtures).
    """
    found = {}
    for mod in resolver.modules.values():
        if not any(
            isinstance(s, (ast.Assign, ast.AnnAssign))
            and any(
                isinstance(t, ast.Name) and t.id == "urlpatterns"
                for t in (s.targets if isinstance(s, ast.Assign) else [s.target])
            )
            for s in mod.tree.body
        ):
            continue
        for call in ast.walk(mod.tree):
            if not (isinstance(call, ast.Call) and last_name(call.func) in ROUTE_CALLS):
                continue
            target = _route_target(call)
            while (
                isinstance(target, ast.Call)
                and last_name(target.func) not in ("as_view", "include")
                and target.args
            ):
                target = target.args[0]  # login_required(views.x)
            if target is None or isinstance(target, (ast.Call, ast.Lambda)):
                continue  # as_view(), include() or a computed view
            if isinstance(target, ast.Constant):
                problems.append(
                    f"{mod.rel} (line {call.lineno}): a string-form route "
                    f"({target.value!r}) cannot be checked; route the view itself"
                )
                continue
            if isinstance(target, (ast.List, ast.Tuple)):
                continue  # include()'s tuple form
            ref = resolver.resolve(mod, target)
            if ref is None:
                problems.append(
                    f"{mod.rel} (line {call.lineno}): route to "
                    f"{dotted(target) or '?'} names nothing in the tree"
                )
            elif ref[0] == "func":
                node = ref[2]
                key = f"{ref[1].rel}::{node.name}"
                action = can_required_action(node, ref[1])
                if action and keys is not None and action not in keys:
                    problems.append(
                        f"{key} (line {node.lineno}): unknown action "
                        f"{action!r} (not in access/actions.py)"
                    )
                found[key] = Finding(
                    key=key,
                    lineno=node.lineno,
                    kind="function",
                    flag=function_flag(node),
                    declares=bool(action),
                    public_read=node.name in ref[1].public_funcs,
                    self_service=node.name in ref[1].self_service_funcs,
                    has_docstring=ast.get_docstring(node) is not None,
                )
    return found


# --- the check --------------------------------------------------------------


def catalogue_keys(modules: dict) -> set | None:
    """The action keys of ``access/actions.py`` (``_a("<key>", ...)``)."""
    mod = modules.get(CATALOGUE)
    if mod is None:
        return None
    return {
        const_str(n.args[0])
        for n in ast.walk(mod.tree)
        if isinstance(n, ast.Call) and last_name(n.func) == "_a" and n.args
    } - {None}


def unknown_actions(modules: dict, keys: set | None) -> list:
    """Every action a class names (a view or not) must be in the catalogue."""
    if keys is None:
        return []  # a tree without the catalogue (fixtures); the repo has it
    problems = []
    for mod in modules.values():
        for node in mod.classes.values():
            own, _ = own_facts(node, mod)
            named = own.named | ({own.action} if own.action else set())
            for action in sorted(named - keys):
                problems.append(
                    f"{mod.rel}::{node.name} (line {node.lineno}): unknown action "
                    f"{action!r} (not in access/actions.py)"
                )
    return problems


def views_of(root: Path) -> tuple[dict, list]:
    modules, problems = collect(root)
    resolver = Resolver(root, modules)
    facts = ClassFacts(resolver)
    keys = catalogue_keys(modules)
    problems += unknown_actions(modules, keys)
    found = {}
    for mod in modules.values():
        for node in mod.duplicates:
            problems.append(
                f"{mod.rel}::{node.name} (line {node.lineno}): a second class "
                "of this name in the file; rename one"
            )
        for node in mod.classes.values():
            f = facts.of(mod, node)
            if not f.is_view:
                continue
            key = f"{mod.rel}::{node.name}"
            declares = f.declares or (
                f.mixin and bool(f.action) and not f.misplaced_mixin
            )
            found[key] = Finding(
                key=key,
                lineno=node.lineno,
                kind="class",
                flag=WRITES if f.unsafe else "",
                declares=declares,
                public_read=f.public_read,
                self_service=f.self_service,
                has_docstring=ast.get_docstring(node) is not None,
                misplaced_mixin=f.misplaced_mixin and f.mixin and bool(f.action),
            )
    found.update(function_views(resolver, problems, keys))
    return found, problems


def read_allowlist(text: str) -> tuple[list, list]:
    """Return ([(key, flag)] in order, malformed lines)."""
    entries, bad = [], []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        key, _, flag = line.partition(" ")
        flag = flag.strip()
        if "::" not in key or not key.split("::", 1)[0].endswith(".py"):
            bad.append(raw)
        elif flag not in FLAGS:
            bad.append(raw)
        else:
            entries.append((key, flag))
    return entries, bad


def git(root: Path, *args: str):
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False
    )


def base_allowlist(root: Path, base: str) -> dict | None:
    """The merge-base's list ({key: flag}), None when it has none yet.

    Raises ``BaseError`` when the ref cannot be read: a shrink-only rule that
    switches itself off on a missing ref would be no rule.
    """
    if git(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}").returncode:
        raise BaseError(f"--base {base}: not a commit here (fetch it?)")
    merge = git(root, "merge-base", base, "HEAD")
    ref = merge.stdout.strip() if merge.returncode == 0 else base
    if git(root, "cat-file", "-e", f"{ref}:{ALLOWLIST_REL}").returncode:
        return None  # the list is new on this branch
    shown = git(root, "show", f"{ref}:{ALLOWLIST_REL}")
    return dict(read_allowlist(shown.stdout)[0])


def check(root: Path, allowlist_text: str, base_entries: dict | None) -> list:
    views, errors = views_of(root)
    entries, bad = read_allowlist(allowlist_text)
    errors += [f"allowlist: malformed line {line!r}" for line in bad]
    listed = {}
    for key, flag in entries:
        if key in listed:
            errors.append(f"allowlist: duplicate entry {key}")
        listed[key] = flag

    for key in sorted(views):
        view = views[key]
        where = f"{key} (line {view.lineno})"
        problem = _form_problem(view, where)
        if problem:
            errors.append(problem)
            continue
        declared = view.declares or view.public_read or view.self_service
        if declared and key in listed:
            errors.append(f"allowlist: {key} declares its action now; remove it")
        elif not declared and key not in listed:
            errors.append(f"{where}: {_undeclared(view)}")
        elif not declared and listed[key] != view.flag:
            want = view.flag or "no flag"
            errors.append(
                f"allowlist: {key} is marked {listed[key] or 'read-only'}; "
                f"it should carry {want}"
            )
    for key in sorted(set(listed) - set(views)):
        errors.append(f"allowlist: {key} is not a view any more; remove it")
    if base_entries is not None:
        for key, flag in sorted(listed.items()):
            if key not in base_entries:
                errors.append(
                    f"allowlist: {key} is new; the list may only shrink "
                    "(declare the view's action instead)"
                )
            elif flag and not base_entries[key]:
                errors.append(
                    f"allowlist: {key} gained the flag {flag}; a listed view "
                    "may not start writing (declare its action instead)"
                )
    return errors


def _form_problem(view: Finding, where: str) -> str | None:
    """What is wrong with the way a view declares itself, if anything."""
    if view.misplaced_mixin:
        return (
            f"{where}: CanRequiredMixin must come before the view base, "
            "else its dispatch never runs"
        )
    if view.public_read and view.flag == UNKNOWN:
        return (
            f"{where}: public_read on a function view whose methods are "
            "not declared; add @require_safe or @require_GET"
        )
    if view.public_read and view.flag:
        return (
            f"{where}: public_read on a view with unsafe methods; name a "
            "CanPermission/CanRequiredMixin action"
        )
    if view.public_read and not view.has_docstring:
        return f"{where}: public_read needs a docstring naming the public contract"
    if view.self_service and view.public_read:
        return (
            f"{where}: public_read and self_service together; a view that "
            "changes the user's own context is not a public read"
        )
    if view.self_service and view.flag == UNKNOWN:
        return (
            f"{where}: self_service on a function view whose methods are "
            "not declared; add @require_POST or @require_http_methods"
        )
    if view.self_service and not view.has_docstring:
        return (
            f"{where}: self_service needs a docstring saying whose context "
            "it changes and where membership or ownership is checked"
        )
    return None


def _undeclared(view: Finding) -> str:
    if view.kind == "function":
        return (
            'function view declares no action; add @can_required("<action>", '
            "legacy=...) from core.authz.views"
        )
    kind = "with unsafe methods " if view.flag else ""
    return (
        f"view {kind}declares no action; "
        'add CanPermission("<action>") or CanRequiredMixin with can_action'
        + (
            ", or self_service = True with a docstring if it only changes the "
            "user's own context"
            if view.flag
            else ", or public_read = True with a docstring"
        )
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--allowlist", type=Path, default=DEFAULT_ALLOWLIST)
    parser.add_argument(
        "--base", help="git ref whose list (at the merge-base) this one may only shrink"
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    text = args.allowlist.read_text(encoding="utf-8")
    try:
        base_entries = base_allowlist(root, args.base) if args.base else None
    except BaseError as err:
        print(f"check_view_actions FAILED: {err}")
        return 1
    errors = check(root, text, base_entries)
    for error in errors:
        print(error)
    entries = len(read_allowlist(text)[0])
    if errors:
        print(f"check_view_actions FAILED: {len(errors)} problem(s)")
        return 1
    print(
        "check_view_actions OK: every view declares its action or is one of "
        f"{entries} allowlisted views"
    )
    return 0


if (
    __name__ == "__main__"
):  # pragma: no cover -- run as a program in test_the_script_runs_as_a_program
    sys.exit(main())
