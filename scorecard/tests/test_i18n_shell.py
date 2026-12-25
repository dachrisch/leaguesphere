"""German and English rendering of the scorecard Django shell."""

from django.template.loader import render_to_string
from django.test import RequestFactory
from django.utils import translation


def render(language):
    with translation.override(language):
        return render_to_string(
            "scorecard/index.html", request=RequestFactory().get("/scorecard/v1/")
        )


def test_shell_language_attribute_follows_the_active_language():
    assert '<html lang="de">' in render("de")
    assert '<html lang="en">' in render("en")


def test_shell_announces_the_sunset_and_links_to_v2():
    german, english = render("de"), render("en")
    assert "Diese alte Version wird demnächst abgeschaltet." in german
    assert "This old version will be switched off soon." in english
    for page in (german, english):
        assert 'href="/scorecard/v2/"' in page
        assert '<meta content="noindex" name="robots"/>' in page


def test_shell_title_and_unload_prompt_come_from_the_catalog():
    for language, prompt in (
        (
            "de",
            "Möchtest du diese Seite wirklich verlassen? Deine Änderungen "
            "werden möglicherweise nicht gespeichert.",
        ),
        (
            "en",
            "Are you sure you want to leave this page? Your changes may not be saved.",
        ),
    ):
        page = render(language)
        assert "<title>LeagueSphere - Scorecard</title>" in page
        assert "scorecard.shell.title" not in page
        assert "scorecard.shell.beforeunload" not in page
        assert prompt in page
