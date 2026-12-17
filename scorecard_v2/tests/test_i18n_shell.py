"""German and English rendering of the scorecard v2 Django shell."""

from django.template.loader import render_to_string
from django.utils import translation


def render(language):
    with translation.override(language):
        return render_to_string("scorecard_v2/index.html", {"version": "1"})


def test_shell_renders_in_both_languages():
    german = render("de")
    english = render("en")

    assert '<html data-theme="auto" lang="de">' in german
    assert '<html data-theme="auto" lang="en">' in english
    assert "<title>LeagueSphere - Scorecard v2</title>" in german
    assert "<title>LeagueSphere - Scorecard v2</title>" in english
    assert "scorecard_v2.shell.title" not in german
    assert "scorecard_v2.shell.title" not in english
