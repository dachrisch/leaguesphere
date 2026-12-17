"""German and English rendering of the scorecard Django shell."""

from django.template.loader import render_to_string
from django.test import RequestFactory
from django.utils import translation


def render(language):
    with translation.override(language):
        return render_to_string(
            "scorecard/index.html", request=RequestFactory().get("/scorecard/")
        )


def test_shell_language_attribute_follows_the_active_language():
    assert '<html lang="de">' in render("de")
    assert '<html lang="en">' in render("en")


def test_shell_title_and_unload_prompt_come_from_the_catalog():
    for page in (render("de"), render("en")):
        assert "<title>LeagueSphere - Scorecard</title>" in page
        assert "scorecard.shell.title" not in page
        assert "scorecard.shell.beforeunload" not in page
        assert (
            "Are you sure you want to leave this page? Your changes may not be saved."
            in page
        )
