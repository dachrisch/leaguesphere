"""German and English rendering of the share templates."""

from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase
from django.utils import translation


class ShareTemplateCatalogTest(SimpleTestCase):
    def test_generator_noscript_renders_in_both_languages(self):
        with translation.override("de"):
            german = render_to_string(
                "share/generator.html", request=RequestFactory().get("/")
            )
        with translation.override("en"):
            english = render_to_string(
                "share/generator.html", request=RequestFactory().get("/")
            )

        assert "Du benötigst JavaScript, um den Generator zu verwenden." in german
        assert "You need JavaScript to use the generator." in english
        assert "share.generator.noscript" not in german
        assert "share.generator.noscript" not in english
