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


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def errors(root: Path, allowlist: str = "", base=None) -> list[str]:
    return checker.check(root, allowlist, base)


@pytest.fixture
def root(tmp_path):
    return tmp_path / "tree"


def test_an_undeclared_write_view_fails(root):
    write(
        root,
        "app/views.py",
        "class Save(APIView):\n    def post(self, request):\n        pass\n",
    )
    [error] = errors(root)
    assert "app/views.py::Save (line 1)" in error
    assert "with unsafe methods declares no action" in error
    assert "public_read" not in error


def test_can_permission_declares_the_action(root):
    write(
        root,
        "app/views.py",
        "class Save(APIView):\n"
        '    permission_classes = [CanPermission("game.score", legacy=X)]\n'
        "    def post(self, request):\n        pass\n",
    )
    assert errors(root) == []


def test_can_permission_in_get_permissions_counts(root):
    write(
        root,
        "app/views.py",
        "class Save(ModelViewSet):\n"
        "    def get_permissions(self):\n"
        '        return [CanPermission("gameday.edit")]\n',
    )
    assert errors(root) == []


def test_an_empty_or_computed_action_does_not_count(root):
    write(
        root,
        "app/views.py",
        "class A(UpdateView):\n"
        '    permission_classes = [CanPermission("")]\n'
        "class B(UpdateView):\n"
        "    permission_classes = [CanPermission(NAME)]\n"
        "class C(CanRequiredMixin, UpdateView):\n"
        "    can_action = NAME\n",
    )
    assert len(errors(root)) == 3


def test_can_required_mixin_needs_an_action(root):
    write(
        root,
        "app/views.py",
        "class Page(CanRequiredMixin, FormView):\n"
        '    can_action = "officials.manage"\n'
        "class Blank(CanRequiredMixin, FormView):\n"
        '    can_action = ""\n',
    )
    [error] = errors(root)
    assert "Blank" in error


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
        "class Page(Staff):\n    pass\n"
        "class Api(Writes):\n    def put(self, request):\n        pass\n",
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
    [error] = errors(root)
    assert "app/views.py::Base" in error


def test_public_read_needs_a_docstring_and_no_writes(root):
    write(
        root,
        "app/views.py",
        "class Open(ListView):\n"
        '    """Public gameday list: published gamedays only."""\n'
        "    public_read = True\n"
        "class Bare(ListView):\n"
        "    public_read = True\n"
        "class Writes(CreateView):\n"
        '    """Says public."""\n'
        "    public_read = True\n",
    )
    found = errors(root)
    assert len(found) == 2
    assert "Bare (line 4): public_read needs a docstring" in found[0]
    assert "Writes (line 6): public_read on a view with unsafe methods" in found[1]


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
        "    http_method_names = ['get', 'delete']\n",
    ],
)
def test_unsafe_methods_are_found(root, body):
    write(root, "app/views.py", "class V(ViewSet):\n    name = 'x'\n" + body)
    [error] = errors(root)
    assert "with unsafe methods" in error


def test_a_read_action_is_not_unsafe(root):
    write(
        root,
        "app/views.py",
        "class V(ViewSet):\n"
        "    @action(detail=False, methods=['get'])\n"
        "    def recent(self, r):\n        pass\n"
        "    @action(detail=False)\n"
        "    def other(self, r):\n        pass\n",
    )
    [error] = errors(root)
    assert "with unsafe methods" not in error


def test_generic_and_dotted_bases_are_followed(root):
    write(
        root,
        "app/views.py",
        "class A(generics.ListAPIView):\n    pass\n"
        "class B(GenericViewSet[Thing]):\n    pass\n"
        "class C(make_base()):\n    pass\n",
    )
    found = errors(root)
    assert [e.split(" ")[0] for e in found] == ["app/views.py::A", "app/views.py::B"]


def test_non_views_and_skipped_dirs_are_ignored(root):
    write(root, "app/models.py", "class Gameday(Model):\n    pass\n")
    write(root, "app/tests/test_x.py", "class Fake(APIView):\n    pass\n")
    write(root, "app/migrations/0001.py", "class Fake(APIView):\n    pass\n")
    write(root, "app/broken.py", "class (:\n")
    assert errors(root) == []


def test_a_cycle_between_bases_terminates(root):
    write(root, "app/views.py", "class A(B, View):\n    pass\nclass B(A):\n    pass\n")
    # a real cycle cannot be written in Python; a name collision can fake one
    assert "app/views.py::A (line 1)" in errors(root)[0]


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


def test_malformed_and_duplicate_lines_fail(root):
    write(root, "app/views.py", "class Show(DetailView):\n    pass\n")
    found = errors(root, "app/views.py::Show\napp/views.py::Show\njunk line\n")
    assert "allowlist: malformed line 'junk line'" in found
    assert "allowlist: duplicate entry app/views.py::Show" in found


def test_with_a_base_a_new_entry_fails(root):
    write(
        root,
        "app/views.py",
        "class Show(DetailView):\n    pass\nclass New(DetailView):\n    pass\n",
    )
    text = "app/views.py::Show\napp/views.py::New\n"
    [error] = errors(root, text, {"app/views.py::Show"})
    assert "app/views.py::New is new; the list may only shrink" in error
    assert errors(root, text, None) == []


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def test_base_allowlist_reads_git_and_is_none_when_new(tmp_path):
    git(tmp_path, "init", "-q")
    git(
        tmp_path,
        "-c",
        "user.email=t@t",
        "-c",
        "user.name=t",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "empty",
    )
    assert checker.base_allowlist(tmp_path, "HEAD") is None
    write(tmp_path, checker.ALLOWLIST_REL, "a.py::A  # x\n")
    git(tmp_path, "add", ".")
    git(
        tmp_path,
        "-c",
        "user.email=t@t",
        "-c",
        "user.name=t",
        "commit",
        "-q",
        "-m",
        "list",
    )
    assert checker.base_allowlist(tmp_path, "HEAD") == {"a.py::A"}


def test_main_reports_and_exits(root, tmp_path, capsys):
    write(root, "app/views.py", "class Show(DetailView):\n    pass\n")
    listed = tmp_path / "allow.txt"
    listed.write_text("app/views.py::Show\n", encoding="utf-8")
    assert checker.main(["--root", str(root), "--allowlist", str(listed)]) == 0
    assert "1 allowlisted views" in capsys.readouterr().out
    listed.write_text("", encoding="utf-8")
    assert checker.main(["--root", str(root), "--allowlist", str(listed)]) == 1
    assert "FAILED: 1 problem(s)" in capsys.readouterr().out


def test_main_with_base_on_a_tree_without_git(root, tmp_path):
    write(root, "app/views.py", "class Show(DetailView):\n    pass\n")
    listed = tmp_path / "allow.txt"
    listed.write_text("app/views.py::Show\n", encoding="utf-8")
    argv = ["--root", str(root), "--allowlist", str(listed), "--base", "HEAD"]
    assert checker.main(argv) == 0


def test_the_repo_is_green_with_its_allowlist():
    assert checker.check(REPO, checker.DEFAULT_ALLOWLIST.read_text("utf-8"), None) == []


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
