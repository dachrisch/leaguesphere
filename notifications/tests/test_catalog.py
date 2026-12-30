import re

from django.test import SimpleTestCase
from django.utils import translation

from notifications import catalog
from notifications.rendering import render

PLACEHOLDER = re.compile(r"%\((\w+)\)s")


class CatalogTests(SimpleTestCase):
    def test_every_kind_has_complete_german_and_english_texts(self):
        for name, kind in catalog.KINDS.items():
            with self.subTest(kind=name):
                for language in ("de", "en"):
                    with translation.override(language):
                        title = str(kind.title)
                        body = str(kind.body)
                    self.assertFalse(title.startswith("notifications."))
                    self.assertFalse(body.startswith("notifications."))
                    placeholders = set(PLACEHOLDER.findall(title + " " + body))
                    self.assertEqual(placeholders, set(kind.params))

    def test_rendering_uses_the_active_language(self):
        with translation.override("de"):
            german = render(
                "access.request_created",
                {"requester": "Ada", "right": "Admin", "scope": "Liga"},
            )
        with translation.override("en"):
            english = render(
                "access.request_created",
                {"requester": "Ada", "right": "Admin", "scope": "League"},
            )
        self.assertEqual(german.title, "Neue Zugriffsanfrage: Ada")
        self.assertEqual(english.title, "New access request: Ada")
        self.assertIn("Admin", german.body)
        self.assertIn("League", english.body)

    def test_unknown_kind_and_bad_params_raise(self):
        with self.assertRaises(catalog.UnknownKind):
            catalog.get_kind("nope.unknown")
        with self.assertRaises(catalog.InvalidParams):
            catalog.validate_params(catalog.KINDS["access.request_created"], {})
        with self.assertRaises(catalog.InvalidParams):
            catalog.validate_params(
                catalog.KINDS["access.request_created"],
                {"requester": "a", "right": "b", "scope": "c", "extra": "d"},
            )

    def test_category_defaults(self):
        self.assertTrue(catalog.category_default(catalog.ACCESS))
        self.assertFalse(catalog.category_default(catalog.GAMEDAY))
        self.assertIsNone(catalog.category_default(catalog.ROSTER))
