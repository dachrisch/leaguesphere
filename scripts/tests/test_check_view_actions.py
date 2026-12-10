"""Tests for scripts/check_view_actions.py (RBAC R3-1), on fixture trees."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_view_actions.py"
REPO = SCRIPT.parents[1]
spec = importlib.util.spec_from_file_location("check_view_actions", SCRIPT)
checker = importlib.util.module_from_spec(spec)
sys.modules["check_view_actions"] = checker
spec.loader.exec_module(checker)

SAVE = "class Save(APIView):\n    def post(self, request):\n        pass\n"


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def errors(root: Path, allowlist: str = "", base=None) -> list[str]:
    return checker.check(root, allowlist, base)


def keys(found: list[str]) -> list[str]:
    return [e.split(" ")[0] for e in found]


@pytest.fixture
def root(tmp_path):
    return tmp_path / "tree"


# --- class views ------------------------------------------------------------


def test_an_undeclared_write_view_fails(root):
    write(root, "app/views.py", SAVE)
    [error] = errors(root)
    assert "app/views.py::Save (line 1)" in error
    assert "with unsafe methods declares no action" in error
    assert "public_read" not in error


@pytest.mark.parametrize(
    "decl",
    [
        '    permission_classes = [CanPermission("game.score", legacy=X)]\n',
        '    permission_classes = [CanPermission(action="game.score")]\n',
        "    def get_permissions(self):\n"
        "        if self.x:\n"
        '            return [CanPermission("gameday.edit")]\n'
        "        return []\n",
    ],
)
def test_can_permission_declares_the_action(root, decl):
    write(root, "app/views.py", SAVE + decl)
    assert errors(root) == []


def test_an_aliased_can_permission_counts(root):
    write(
        root,
        "app/views.py",
        "from core.authz.drf import CanPermission as Can\n"
        + SAVE
        + '    permission_classes = [Can("x.y")]\n',
    )
    assert errors(root) == []


@pytest.mark.parametrize(
    "decl",
    [
        '    permission_classes = [CanPermission("")]\n',
        "    permission_classes = [CanPermission(NAME)]\n",
        "    permission_classes = [AllowAny]\n"
        "    def _never(self):\n"
        '        return CanPermission("x.y")\n',
        "    permission_classes = [AllowAny]\n"
        "    class Meta:\n"
        '        p = CanPermission("x.y")\n',
    ],
)
def test_a_declaration_that_never_runs_does_not_count(root, decl):
    write(root, "app/views.py", SAVE + decl)
    assert keys(errors(root)) == ["app/views.py::Save"]


def test_can_required_mixin_needs_an_action(root):
    write(
        root,
        "app/views.py",
        "class Page(CanRequiredMixin, FormView):\n"
        '    can_action = "officials.manage"\n'
        "class Blank(CanRequiredMixin, FormView):\n"
        '    can_action = ""\n'
        "class Computed(CanRequiredMixin, UpdateView):\n"
        "    can_action = NAME\n",
    )
    assert keys(errors(root)) == ["app/views.py::Blank", "app/views.py::Computed"]


def test_the_mixin_imported_from_the_tree_counts(root):
    # the real adapter resolves to a class in the tree, not an outside name
    write(
        root,
        "core/authz/views.py",
        "class CanRequiredMixin:\n    can_action = ''\n"
        "    def dispatch(self, request):\n        pass\n",
    )
    write(
        root,
        "app/views.py",
        "from core.authz.views import CanRequiredMixin\n"
        "class Page(LoginRequiredMixin, CanRequiredMixin):\n"
        '    can_action = "gameday.edit"\n'
        "class Edit(Page, UpdateView):\n    pass\n"
        "class Create(Page, CreateView):\n"
        '    can_action = "gameday.create"\n'
        "class Blank(CanRequiredMixin, UpdateView):\n    pass\n",
    )
    # a subclass without an action still fails; one with an action passes
    assert keys(errors(root)) == ["app/views.py::Blank"]


def test_a_tree_class_of_the_mixins_name_elsewhere_is_no_mixin(root):
    write(root, "app/mixins.py", "class CanRequiredMixin:\n    pass\n")
    write(
        root,
        "app/views.py",
        "from app.mixins import CanRequiredMixin\n"
        "class Edit(CanRequiredMixin, UpdateView):\n"
        '    can_action = "gameday.edit"\n',
    )
    assert keys(errors(root)) == ["app/views.py::Edit"]


def test_the_mixin_after_the_view_base_never_runs(root):
    write(
        root,
        "app/views.py",
        "class Save(UpdateView, CanRequiredMixin):\n"
        '    can_action = "x.y"\n'
        "class Child(Save):\n    pass\n",
    )
    found = errors(root)
    assert len(found) == 2
    assert all("CanRequiredMixin must come before the view base" in e for e in found)


def test_declarations_are_inherited_from_local_bases(root):
    write(
        root,
        "app/base.py",
        "class Staff(CanRequiredMixin, TemplateView):\n"
        '    can_action = "platform.configure"\n'
        "class Writes(APIView):\n"
        '    permission_classes = [CanPermission("roster.edit")]\n',
    )
    write(
        root,
        "app/views.py",
        "from app.base import Staff\n"
        "from .base import Writes as W\n"
        "import app.base as b\n"
        "class Page(Staff):\n    pass\n"
        "class Api(W):\n    def put(self, request):\n        pass\n"
        "class Other(b.Writes):\n    def put(self, request):\n        pass\n",
    )
    assert errors(root) == []


def test_a_subclass_may_set_the_action_of_an_inherited_mixin(root):
    write(
        root,
        "app/views.py",
        "class Base(CanRequiredMixin, View):\n    pass\n"
        "class Page(Base):\n"
        '    can_action = "gameday.edit"\n',
    )
    assert keys(errors(root)) == ["app/views.py::Base"]


def test_a_base_of_one_name_in_two_files_resolves_through_the_import(root):
    write(
        root,
        "app1/base.py",
        "class Base(APIView):\n" '    permission_classes = [CanPermission("x.y")]\n',
    )
    write(root, "app2/base.py", "class Base:\n    pass\n")
    write(
        root,
        "app3/views.py",
        "from app2.base import Base\n"
        "class Save(Base, APIView):\n    def post(self, r):\n        pass\n",
    )
    assert keys(errors(root)) == ["app3/views.py::Save"]


def test_an_aliased_outside_view_is_a_view(root):
    write(
        root,
        "app/views.py",
        "from rest_framework.views import APIView as Base\n"
        "from rest_framework.authtoken.views import ObtainAuthToken\n"
        "class Save(Base):\n    def post(self, r):\n        pass\n"
        "class Login(ObtainAuthToken):\n    pass\n",
    )
    assert keys(errors(root)) == ["app/views.py::Login", "app/views.py::Save"]


def test_two_classes_of_one_name_in_a_file_fail(root):
    write(
        root,
        "app/views.py",
        "class Show(DetailView):\n    pass\n" + SAVE.replace("Save", "Show"),
    )
    found = errors(root, "app/views.py::Show writes\n")
    assert "a second class of this name in the file" in found[0]


def test_nested_classes_are_not_views(root):
    write(
        root,
        "app/views.py",
        "class Outer:\n    class Show(DetailView):\n        pass\n",
    )
    assert errors(root) == []


def test_public_read_rules(root):
    write(
        root,
        "app/views.py",
        "class Open(ListView):\n"
        '    """Public gameday list: published gamedays only."""\n'
        "    public_read = True\n"
        "class OpenChild(Open):\n"
        '    """Also public."""\n'
        "class Bare(ListView):\n"
        "    public_read = True\n"
        "class Writes(CreateView):\n"
        '    """Says public."""\n'
        "    public_read = True\n",
    )
    found = errors(root)
    assert len(found) == 2
    assert "Bare (line 6): public_read needs a docstring" in found[0]
    assert "Writes (line 8): public_read on a view with unsafe methods" in found[1]


def test_a_read_view_is_told_about_public_read(root):
    write(root, "app/views.py", "class Show(DetailView):\n    pass\n")
    [error] = errors(root)
    assert "or public_read = True with a docstring" in error


@pytest.mark.parametrize(
    "body",
    [
        "    def create(self, request):\n        pass\n",
        "    @action(detail=True, methods=['post'])\n    def go(self, r, pk):\n"
        "        pass\n",
        "    @go.mapping.delete\n    def stop(self, r, pk):\n        pass\n",
        "    def get(self, r):\n        pass\n    post = get\n",
        "    http_method_names = ['get', 'delete']\n",
    ],
)
def test_unsafe_methods_are_found(root, body):
    write(root, "app/views.py", "class V(ViewSet):\n    name = 'x'\n" + body)
    [error] = errors(root)
    assert "with unsafe methods" in error


@pytest.mark.parametrize("base", ["SessionWizardView", "RedirectView", "ModelViewSet"])
def test_writing_bases_are_unsafe(root, base):
    write(root, "app/views.py", f"class V({base}):\n    pass\n")
    assert "with unsafe methods" in errors(root)[0]


def test_http_method_names_can_make_a_writing_base_read_only(root):
    write(
        root,
        "app/views.py",
        "class V(ModelViewSet):\n    http_method_names = ['get', 'head']\n",
    )
    assert "with unsafe methods" not in errors(root)[0]


def test_a_read_action_is_not_unsafe(root):
    write(
        root,
        "app/views.py",
        "class V(ViewSet):\n"
        "    @action(detail=False, methods=['get'])\n"
        "    def recent(self, r):\n        pass\n"
        "    @action(detail=False)\n"
        "    def other(self, r):\n        pass\n"
        "    @other.mapping\n"
        "    def odd(self, r):\n        pass\n"
        "    @staticmethod\n"
        "    def helper():\n        pass\n",
    )
    [error] = errors(root)
    assert "with unsafe methods" not in error


def test_generic_and_computed_bases(root):
    write(
        root,
        "app/views.py",
        "from rest_framework import generics\n"
        "class A(generics.ListAPIView):\n    pass\n"
        "class B(GenericViewSet[Thing]):\n    pass\n"
        "class C(make_base()):\n    pass\n",
    )
    assert keys(errors(root)) == ["app/views.py::A", "app/views.py::B"]


def test_non_views_and_skipped_dirs_are_ignored(root):
    write(root, "app/models.py", "class Gameday(Model):\n    x: int = 1\n")
    write(root, "app/tests/test_x.py", "class Fake(APIView):\n    pass\n")
    write(root, "app/migrations/0001.py", "class Fake(APIView):\n    pass\n")
    write(root, "app/broken.py", "class (:\n")
    assert errors(root) == []


def test_a_cycle_between_bases_terminates(root):
    write(root, "app/a.py", "from app.b import B\nclass A(B, View):\n    pass\n")
    write(root, "app/b.py", "from app.a import A\nclass B(A):\n    pass\n")
    assert "app/a.py::A (line 2)" in errors(root)[0]


# --- function views ---------------------------------------------------------

URLS = (
    "from django.urls import include, path\n"
    "from django.contrib.auth.decorators import login_required\n"
    "from django.contrib.auth import views as auth_views\n"
    "from . import views\n"
    "from .views import edit as edit_view\n"
    "from app.views import Page\n"
    "urlpatterns = [\n"
    "    path('a/', views.delete_team),\n"
    "    path('b/', login_required(edit_view), name='b'),\n"
    "    path('c/', view=views.show),\n"
    "    path('d/', Page.as_view()),\n"
    "    path('e/', include('app.other')),\n"
    "    path('f/', auth_views.logout_then_login),\n"
    "    path('g/', views.readonly),\n"
    "    path('h/', views.put_only),\n"
    "    path('i/', views.safe),\n"
    "    path('j/'),\n"
    "    path('k/', name='k'),\n"
    "    path('m/', local),\n"
    "    path('n/', ([], 'app', 'ns')),\n"
    "]\n"
    "def local(request):\n"
    "    pass\n"
)
VIEWS = (
    "from django.views.decorators.http import require_POST, require_http_methods\n"
    "@require_POST\ndef delete_team(request):\n    pass\n"
    "@csrf_exempt\ndef edit(request):\n    pass\n"
    "@require_http_methods(METHODS)\ndef show(request):\n    pass\n"
    "@require_http_methods(['GET'])\ndef readonly(request):\n    pass\n"
    "@require_http_methods(['GET', 'PUT'])\ndef put_only(request):\n    pass\n"
    "@require_safe\ndef safe(request):\n    pass\n"
    "class Page(CanRequiredMixin, View):\n    can_action = 'x.y'\n"
)


def test_routed_function_views_are_found_and_flagged(root):
    write(root, "app/urls.py", URLS)
    write(root, "app/views.py", VIEWS)
    write(root, "app/__init__.py", "")
    views, problems = checker.views_of(root)
    assert problems == []
    flags = {k: v.flag for k, v in views.items() if v.kind == "function"}
    assert flags == {
        "app/views.py::delete_team": "writes",
        "app/views.py::edit": "unknown",
        "app/views.py::show": "unknown",
        "app/views.py::readonly": "",
        "app/views.py::put_only": "writes",
        "app/views.py::safe": "",
        "app/urls.py::local": "unknown",
    }
    found = errors(root)
    assert len(found) == 7
    assert all("function view declares no action" in e for e in found)
    listed = "".join(f"{k} {f}".strip() + "\n" for k, f in flags.items())
    assert errors(root, listed) == []


def test_a_function_entry_must_carry_its_flag(root):
    write(
        root,
        "app/urls.py",
        "from app import views\nurlpatterns = [path('a/', views.edit)]\n",
    )
    write(root, "app/views.py", "def edit(request):\n    pass\n")
    [error] = errors(root, "app/views.py::edit\n")
    assert "is marked read-only; it should carry unknown" in error


def test_a_route_to_nothing_in_the_tree_fails_closed(root):
    write(
        root,
        "app/urls.py",
        "from app import views\nfrom app.gone import thing\nimport app.nothing\n"
        "urlpatterns: list = [path('a/', views.missing), path('b/', thing),\n"
        "    path('c/', app.nothing.view)]\n",
    )
    write(root, "app/views.py", "def edit(request):\n    pass\n")
    found = errors(root)
    assert "route to views.missing names nothing in the tree" in found[0]
    assert "route to thing names nothing in the tree" in found[1]
    assert "route to app.nothing.view names nothing in the tree" in found[2]


def test_routes_through_reexports_and_submodules(root):
    write(root, "app/__init__.py", "from app.inner.views import edit\n")
    write(root, "app/inner/__init__.py", "")
    write(root, "app/inner/views.py", "def edit(request):\n    pass\n")
    write(
        root,
        "app/urls.py",
        "import app\nimport app.inner.views\nfrom app import inner\n"
        "from app.inner import views as iv\nfrom . import inner as again\n"
        "urlpatterns = [path('a/', app.edit), path('b/', app.inner.views.edit),\n"
        "    path('c/', app.edit.__wrapped__), path('d/', lambda r: None),\n"
        "    path('e/', inner.views.edit), path('f/', iv.edit),\n"
        "    path('g/', again.views.edit), path('h/', os.path.join),\n"
        "    path('i/', print), path('j/', handler()[0])]\n",
    )
    views, problems = checker.views_of(root)
    assert problems == []
    assert list(views) == ["app/inner/views.py::edit"]


def test_a_module_without_urlpatterns_is_no_url_conf(root):
    write(root, "app/other.py", "path('a/', missing)\nx = 1\n")
    assert errors(root) == []


# --- the allowlist ----------------------------------------------------------


def test_the_allowlist_admits_and_must_shrink(root):
    write(root, "app/views.py", "class Show(DetailView):\n    pass\n")
    assert errors(root, "app/views.py::Show  # later\n") == []
    stale = errors(root, "app/views.py::Show\napp/views.py::Gone\n")
    assert stale == ["allowlist: app/views.py::Gone is not a view any more; remove it"]


def test_a_declared_view_leaves_the_allowlist(root):
    write(
        root,
        "app/views.py",
        "class Show(DetailView):\n"
        '    permission_classes = [CanPermission("gameday.read")]\n',
    )
    [error] = errors(root, "app/views.py::Show\n")
    assert "declares its action now; remove it" in error


def test_a_listed_read_view_that_starts_writing_fails(root):
    write(root, "app/views.py", SAVE)
    [error] = errors(root, "app/views.py::Save\n")
    assert "is marked read-only; it should carry writes" in error
    [error] = errors(root, "app/views.py::Save writes\n", {"app/views.py::Save": ""})
    assert "gained the flag writes" in error


def test_malformed_and_duplicate_lines_fail(root):
    write(root, "app/views.py", "class Show(DetailView):\n    pass\n")
    found = errors(
        root,
        "app/views.py::Show\napp/views.py::Show\njunk line\napp/views.py::Show odd\n",
    )
    assert "allowlist: malformed line 'junk line'" in found
    assert "allowlist: malformed line 'app/views.py::Show odd'" in found
    assert "allowlist: duplicate entry app/views.py::Show" in found


def test_with_a_base_a_new_entry_fails(root):
    write(
        root,
        "app/views.py",
        "class Show(DetailView):\n    pass\nclass New(DetailView):\n    pass\n",
    )
    text = "app/views.py::Show\napp/views.py::New\n"
    [error] = errors(root, text, {"app/views.py::Show": ""})
    assert "app/views.py::New is new; the list may only shrink" in error
    assert errors(root, text, None) == []


# --- the base ---------------------------------------------------------------


def git(cwd, *args):
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "commit", "-q", "--allow-empty", "-m", "empty")
    return tmp_path


def test_a_base_without_the_list_is_the_first_run(repo):
    assert checker.base_allowlist(repo, "HEAD") is None


def test_an_unreadable_base_fails(repo):
    with pytest.raises(checker.BaseError):
        checker.base_allowlist(repo, "origin/missing")


def test_the_base_is_the_merge_base(repo):
    write(repo, checker.ALLOWLIST_REL, "a.py::A writes\na.py::B\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "list")
    git(repo, "checkout", "-q", "-b", "pr")
    write(repo, "x.txt", "pr work\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "pr")
    git(repo, "checkout", "-q", "main")
    write(repo, checker.ALLOWLIST_REL, "a.py::A writes\n")  # B flipped on main
    git(repo, "commit", "-q", "-am", "flip B")
    git(repo, "checkout", "-q", "pr")
    assert checker.base_allowlist(repo, "main") == {"a.py::A": "writes", "a.py::B": ""}


def test_main_reports_and_exits(root, tmp_path, capsys):
    write(root, "app/views.py", "class Show(DetailView):\n    pass\n")
    listed = tmp_path / "allow.txt"
    listed.write_text("app/views.py::Show\n", encoding="utf-8")
    assert checker.main(["--root", str(root), "--allowlist", str(listed)]) == 0
    assert "1 allowlisted views" in capsys.readouterr().out
    listed.write_text("", encoding="utf-8")
    assert checker.main(["--root", str(root), "--allowlist", str(listed)]) == 1
    assert "FAILED: 1 problem(s)" in capsys.readouterr().out


def test_main_fails_when_the_base_cannot_be_read(root, tmp_path, capsys):
    write(root, "app/views.py", "class Show(DetailView):\n    pass\n")
    listed = tmp_path / "allow.txt"
    listed.write_text("app/views.py::Show\n", encoding="utf-8")
    argv = ["--root", str(root), "--allowlist", str(listed), "--base", "nope/ref"]
    assert checker.main(argv) == 1
    assert "--base nope/ref: not a commit here" in capsys.readouterr().out


def test_the_repo_is_green_with_its_allowlist():
    views, problems = checker.views_of(REPO)
    assert problems == []
    text = checker.DEFAULT_ALLOWLIST.read_text("utf-8")
    assert checker.check(REPO, text, None) == []


def test_the_script_runs_as_a_program(root, tmp_path):
    write(root, "app/views.py", "class Show(DetailView):\n    pass\n")
    listed = tmp_path / "allow.txt"
    listed.write_text("app/views.py::Show\n", encoding="utf-8")
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), "--allowlist", str(listed)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout


# --- review C-28 ------------------------------------------------------------


@pytest.mark.parametrize(
    "override",
    [
        "    permission_classes = [AllowAny]\n",
        "    def get_permissions(self):\n        return [AllowAny()]\n",
    ],
)
def test_an_own_permission_set_ends_the_inherited_declaration(root, override):
    write(
        root,
        "app/views.py",
        "class Base(APIView):\n"
        '    permission_classes = [CanPermission("gameday.read")]\n'
        "class Child(Base):\n" + override + "    def post(self, request):\n"
        "        pass\n",
    )
    [error] = errors(root)
    assert "app/views.py::Child (line 3): view with unsafe methods" in error


def test_an_explicit_public_read_false_ends_the_inherited_true(root):
    write(
        root,
        "app/views.py",
        "class Open(ListView):\n"
        '    """Public list."""\n'
        "    public_read = True\n"
        "class Closed(Open):\n"
        '    """Not public."""\n'
        "    public_read = False\n",
    )
    assert keys(errors(root)) == ["app/views.py::Closed"]


def catalogue(root):
    write(
        root,
        "access/actions.py",
        "_ACTIONS = (\n"
        '    _a("gameday.read", "de", "en", public_read=True),\n'
        '    _a("gameday.edit", "de", "en"),\n'
        "    _a(NAME),\n"
        ")\n",
    )


def test_a_declared_action_must_be_in_the_catalogue(root):
    catalogue(root)
    write(
        root,
        "app/views.py",
        "class Good(APIView):\n"
        '    permission_classes = [CanPermission("gameday.edit")]\n'
        "class Typo(APIView):\n"
        '    permission_classes = [CanPermission("gameday.scoer")]\n'
        "class Page(CanRequiredMixin, View):\n"
        '    can_action = "gamday.edit"\n'
        "class Helper:\n"
        "    def get_permissions(self):\n"
        '        return [CanPermission("nope.nope")]\n',
    )
    assert sorted(errors(root)) == [
        "app/views.py::Helper (line 7): unknown action 'nope.nope' "
        "(not in access/actions.py)",
        "app/views.py::Page (line 5): unknown action 'gamday.edit' "
        "(not in access/actions.py)",
        "app/views.py::Typo (line 3): unknown action 'gameday.scoer' "
        "(not in access/actions.py)",
    ]


def test_the_repo_catalogue_is_found():
    modules, _ = checker.collect(REPO)
    keys_ = checker.catalogue_keys(modules)
    assert {"gameday.edit", "game.score", "roster.edit"} <= keys_


@pytest.mark.parametrize("name", ["tests.py", "test_views.py", "views_test.py"])
def test_test_modules_are_skipped(root, name):
    write(root, f"app/{name}", "class FakeView(APIView):\n    pass\n")
    write(root, "app/conftest.py", "class Fake(APIView):\n    pass\n")
    assert errors(root) == []


def test_a_string_form_route_fails(root):
    write(root, "app/urls.py", "urlpatterns = [path('x/', 'app.views.secret')]\n")
    [error] = errors(root)
    assert "a string-form route ('app.views.secret') cannot be checked" in error


def test_a_function_view_can_be_a_public_read(root):
    write(
        root,
        "app/urls.py",
        "from app import views\n"
        "urlpatterns = [path('a/', views.health), path('b/', views.bare),\n"
        "    path('c/', views.loose), path('d/', views.writes)]\n",
    )
    write(
        root,
        "app/views.py",
        "@require_safe\ndef health(request):\n"
        '    """Liveness probe: no data."""\n'
        "health.public_read = True\n"
        "@require_safe\ndef bare(request):\n    pass\n"
        "bare.public_read = True\n"
        "def loose(request):\n"
        '    """Says public."""\n'
        "loose.public_read = True\n"
        "@require_POST\ndef writes(request):\n"
        '    """Says public."""\n'
        "writes.public_read = True\n"
        "other = object()\n"
        "other.flag = True\n",
    )
    found = errors(root)
    assert len(found) == 3
    assert "bare (line 6): public_read needs a docstring" in found[0]
    assert "loose (line 9): public_read on a function view whose methods" in found[1]
    assert "writes (line 13): public_read on a view with unsafe methods" in found[2]


# --- self-service views -------------------------------------------------------


def test_self_service_rules(root):
    write(
        root,
        "app/views.py",
        "class Switch(View):\n"
        '    """Changes only the user\'s own active league; membership checked in post()."""\n'
        "    self_service = True\n"
        "    def post(self, request):\n"
        "        pass\n"
        "class SwitchChild(Switch):\n"
        '    """Also the user\'s own league."""\n'
        "class Bare(View):\n"
        "    self_service = True\n"
        "    def post(self, request):\n"
        "        pass\n"
        "class Both(ListView):\n"
        '    """Says both."""\n'
        "    public_read = True\n"
        "    self_service = True\n",
    )
    found = errors(root)
    assert len(found) == 2
    assert "Bare (line 8): self_service needs a docstring" in found[0]
    assert "Both (line 12): public_read and self_service together" in found[1]


def test_an_explicit_self_service_false_ends_the_inherited_true(root):
    write(
        root,
        "app/views.py",
        "class Switch(View):\n"
        '    """The user\'s own league; membership checked in post()."""\n'
        "    self_service = True\n"
        "    def post(self, request):\n"
        "        pass\n"
        "class Closed(Switch):\n"
        '    """Not self-service any more."""\n'
        "    self_service = False\n",
    )
    [error] = errors(root)
    assert "app/views.py::Closed (line 6): view with unsafe methods" in error


def test_a_write_view_is_told_about_self_service(root):
    write(root, "app/views.py", SAVE)
    [error] = errors(root)
    assert "or self_service = True with a docstring" in error


def test_a_self_service_view_on_the_list_must_leave_it(root):
    write(
        root,
        "app/views.py",
        "class Switch(View):\n"
        '    """The user\'s own league; membership checked in post()."""\n'
        "    self_service = True\n"
        "    def post(self, request):\n"
        "        pass\n",
    )
    [error] = errors(root, "app/views.py::Switch writes\n")
    assert "app/views.py::Switch declares its action now; remove it" in error


def test_a_function_view_can_be_self_service(root):
    write(
        root,
        "app/urls.py",
        "from app import views\n"
        "urlpatterns = [path('a/', views.link), path('b/', views.bare),\n"
        "    path('c/', views.loose)]\n",
    )
    write(
        root,
        "app/views.py",
        "@require_POST\ndef link(request):\n"
        '    """Links the user\'s own account; ownership checked here."""\n'
        "link.self_service = True\n"
        "@require_POST\ndef bare(request):\n    pass\n"
        "bare.self_service = True\n"
        "def loose(request):\n"
        '    """Says self-service."""\n'
        "loose.self_service = True\n",
    )
    found = errors(root)
    assert len(found) == 2
    assert "bare (line 6): self_service needs a docstring" in found[0]
    assert "loose (line 9): self_service on a function view whose methods" in found[1]


# --- function views: @can_required (R3-5) -----------------------------------


def test_can_required_declares_a_function_view(root):
    catalogue(root)
    write(
        root,
        "app/urls.py",
        "from app import views\n"
        "urlpatterns = [path('a/', views.edit), path('b/', views.aliased),"
        " path('c/', views.keyword), path('d/', views.typo),"
        " path('e/', views.bare)]\n",
    )
    write(
        root,
        "app/views.py",
        "from core.authz.views import can_required, can_required as need\n"
        "@can_required('gameday.edit', legacy=lambda r: True)\n"
        "def edit(request):\n    pass\n"
        "@need('gameday.edit', legacy=lambda r: True)\n"
        "def aliased(request):\n    pass\n"
        "@require_POST\n"
        "@can_required(action='gameday.edit', legacy=lambda r: True)\n"
        "def keyword(request):\n    pass\n"
        "@can_required('gameday.scoer', legacy=lambda r: True)\n"
        "def typo(request):\n    pass\n"
        "@can_required\n"
        "def bare(request):\n    pass\n",
    )
    assert sorted(errors(root)) == [
        "app/views.py::bare (line 16): function view declares no action; "
        'add @can_required("<action>", legacy=...) from core.authz.views',
        "app/views.py::typo (line 12): unknown action 'gameday.scoer' "
        "(not in access/actions.py)",
    ]


def test_a_declared_function_view_leaves_the_allowlist(root):
    write(
        root,
        "app/urls.py",
        "from app import views\nurlpatterns = [path('a/', views.edit)]\n",
    )
    write(
        root,
        "app/views.py",
        "@can_required('gameday.edit', legacy=lambda r: True)\n"
        "def edit(request):\n    pass\n",
    )
    assert errors(root) == []
    [error] = errors(root, "app/views.py::edit unknown\n")
    assert "declares its action now; remove it" in error
