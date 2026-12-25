"""Every control on the gameday detail page is named at every viewport width."""

from html.parser import HTMLParser
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from gamedays.constants import LEAGUE_GAMEDAY_DETAIL
from gamedays.models import GamedayDesignerState
from gamedays.service.gameday_migration_service import GamedayMigrationError
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import ResourceUrlFactory, UserFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

VOID_TAGS = {"br", "hr", "img", "input", "link", "meta", "source", "wbr"}


class ControlParser(HTMLParser):
    """Collect links and buttons with the name a phone user gets.

    Text below ``d-none`` (hidden on phones) or ``aria-hidden`` does not name
    a control; ``title`` alone is not accepted either. ``x-text`` elements are
    filled by Alpine in the browser and count as text.
    """

    def __init__(self):
        super().__init__()
        self.controls = []
        self.exposed_icons = []
        self._stack = []
        self._open = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        # ":class" marks the Alpine icon of the shared league table partial.
        if "bi" in classes and ":class" not in attrs:
            if attrs.get("aria-hidden") != "true":
                self.exposed_icons.append(classes)
        if tag in VOID_TAGS:
            return
        hidden = "d-none" in classes or attrs.get("aria-hidden") == "true"
        control = None
        if tag in ("a", "button"):
            control = {
                "tag": tag,
                "attrs": attrs,
                "text": "",
                "hides_text": False,
            }
            self.controls.append(control)
            self._open.append(control)
        elif self._open and "d-none" in classes:
            self._open[-1]["hides_text"] = True
        self._stack.append((tag, hidden, control))
        if "x-text" in attrs:
            self.handle_data(attrs["x-text"])

    def handle_endtag(self, tag):
        while self._stack:
            name, _, control = self._stack.pop()
            if control is not None:
                self._open.remove(control)
            if name == tag:
                return

    def handle_data(self, data):
        if not self._open:
            return
        # Only elements inside the control decide whether its text names it.
        for _, hidden, control in reversed(self._stack):
            if control is not None:
                break
            if hidden:
                return
        self._open[-1]["text"] += data.strip()


class GamedayDetailAccessibilityTests(TestCase):
    def _prepare(self, gameday):
        self.client.force_login(UserFactory(is_staff=True))
        ResourceUrlFactory(gameday=gameday)
        # Renders the team application panel, which has its own icons.
        gameday.allow_teams_to_apply_override = True
        gameday.save()
        pin_request_path_caches()
        return reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk})

    def _parse(self, response):
        parser = ControlParser()
        parser.feed(response.content.decode())
        return parser

    def _assert_accessible(self, parser):
        unnamed = [
            control["attrs"]
            for control in parser.controls
            if not (control["text"] or control["attrs"].get("aria-label"))
        ]
        assert unnamed == [], "\n".join(map(str, unnamed))
        assert parser.exposed_icons == []

    def _assert_schedule_link(self, parser, gameday, name, label_on_phones):
        url = reverse("league-gameday-gameinfos-update", kwargs={"pk": gameday.pk})
        [link] = [c for c in parser.controls if c["attrs"].get("href") == url]
        assert link["attrs"]["aria-label"] == name
        assert link["hides_text"] is not label_on_phones
        if label_on_phones:
            # The accessible name contains the visible text.
            assert link["text"] and link["text"] in name

    def _assert_admin_card_labels_visible(self, parser, gameday):
        urls = [
            reverse(name, kwargs={"pk": gameday.pk})
            for name in (
                "league-gameday-update",
                "matchreport-gameday-detail",
                "matchreport-gameday-passcheck-download",
                "league-gameday-applications",
                "league-gameday-delete",
            )
        ]
        for url in urls:
            matches = [
                control
                for control in parser.controls
                if url
                in (control["attrs"].get("href"), control["attrs"].get("data-url"))
            ]
            assert matches, url
            assert matches[0]["text"] and not matches[0]["hides_text"], url

    @patch(
        "gamedays.service.gameday_migration_service.GamedayMigrationService.build_plan"
    )
    def test_table_based_schedule_controls(self, mock_build_plan):
        mock_build_plan.return_value = {"slots": [], "team_mapping": {}, "warnings": []}
        gameday = DBSetup().g62_qualify_finished()

        url = self._prepare(gameday)
        with self.assertNumQueries(19):
            response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="de")
        parser = self._parse(response)

        self._assert_accessible(parser)
        self._assert_admin_card_labels_visible(parser, gameday)
        self._assert_schedule_link(
            parser, gameday, "Spielplan bearbeiten", label_on_phones=False
        )

    @patch(
        "gamedays.service.gameday_migration_service.GamedayMigrationService.build_plan"
    )
    def test_schedule_controls_without_migration(self, mock_build_plan):
        mock_build_plan.side_effect = GamedayMigrationError("no template")
        gameday = DBSetup().g62_qualify_finished()

        url = self._prepare(gameday)
        with self.assertNumQueries(19):
            response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="de")
        parser = self._parse(response)

        self._assert_accessible(parser)
        self._assert_schedule_link(
            parser, gameday, "Spielplan bearbeiten", label_on_phones=True
        )

    @patch("gamedays.service.gameday_service.EmptySchedule.to_html", return_value=None)
    def test_create_schedule_controls(self, _):
        # The template offers "create" for a schedule of None; the view's
        # EmptySchedule renders the string "None", so the value is patched.
        gameday = DBSetup().create_empty_gameday()

        url = self._prepare(gameday)
        with self.assertNumQueries(15):
            response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="de")
        parser = self._parse(response)

        self._assert_accessible(parser)
        self._assert_schedule_link(
            parser, gameday, "Spielplan erstellen", label_on_phones=True
        )

    def test_designer_schedule_controls(self):
        gameday = DBSetup().create_empty_gameday()
        GamedayDesignerState.objects.create(
            gameday=gameday, state_data={"nodes": [{"id": "1", "type": "field"}]}
        )

        url = self._prepare(gameday)
        with self.assertNumQueries(11):
            response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="de")
        parser = self._parse(response)

        self._assert_accessible(parser)
        self._assert_admin_card_labels_visible(parser, gameday)
