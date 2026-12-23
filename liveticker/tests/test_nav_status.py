"""The site header's single ticker entry (LIVE / heute / Liveticker).

The status rules live in ``test_today_status.py``; this module pins the
user-facing wiring: the context processor, the JSON the header polls, the two
rendered anchors (phone bar and desktop right block) and the removal of the old
"Live" dropdown.
"""

import re
from datetime import time
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.contrib.staticfiles import finders
from django.core.cache import caches
from django.template import loader
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from gamedays.constants import LEAGUE_GAMEDAY_LIST
from gamedays.models import Gameday, Gameinfo
from gamedays.tests.setup_factories.factories import GameinfoFactory, GamedayFactory
from core.url_service import UrlService
from league_manager.utils.utils import get_menu_items
from liveticker.constants import (
    LIVETICKER_HOME,
    LIVETICKER_STATUS,
    LIVETICKER_V2_HOME,
)
from liveticker.context_processors import live_nav
from liveticker.service.today_status import (
    CACHE_ALIAS,
    CACHE_KEY,
    legacy_nav_status,
)
from liveticker.urls import gameday_ticker_url

# Anchors are read attribute by attribute, not as one fixed HTML string: the
# markup may gain utility classes without breaking these tests.
ANCHOR = re.compile(r"<a\b(?P<attrs>[^>]*)", re.S)
# Values are optional: ``data-live-nav`` is a bare flag attribute, the JS
# selector is ``[data-live-nav]``.
ATTRIBUTE = re.compile(r'(?P<name>[\w-]+)(?:="(?P<value>[^"]*)")?')


def attributes(anchor_html):
    return {
        attribute["name"]: attribute["value"] or ""
        for attribute in ATTRIBUTE.finditer(anchor_html)
    }


def ticker_anchors(html):
    return [
        attributes(match["attrs"])
        for match in ANCHOR.finditer(html)
        if "data-live-nav" in match["attrs"]
    ]


# The root conftest already gives every xdist worker its own file-based
# "snapshot" cache directory; these tests purge and refill the cache around a
# request, so they swap in a locmem one and never touch the on-disk cache.
ISOLATED_CACHES = {
    **settings.CACHES,
    CACHE_ALIAS: {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "nav-status-tests",
    },
}


def make_live_gameday():
    gameday = GamedayFactory(date=timezone.localdate(), status=Gameday.STATUS_PUBLISHED)
    GameinfoFactory(gameday=gameday, scheduled=time(9, 0), status="1. Halbzeit")
    return gameday


class SnapshotCacheMixin:
    """Only today's snapshot key belongs to one test; it is a process-global cache."""

    def purge_status_cache(self):
        caches[CACHE_ALIAS].delete(
            CACHE_KEY.format(date=timezone.localdate().isoformat())
        )

    def setUp(self):
        super().setUp()
        self.purge_status_cache()
        self.addCleanup(self.purge_status_cache)


@override_settings(LIVETICKER_V2_ENABLED=True, CACHES=ISOLATED_CACHES)
class TestLiveNavContextProcessor(SnapshotCacheMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.request = RequestFactory().get("/")
        self.request.user = AnonymousUser()

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_live_gameday_today_renders_the_live_state(self):
        gameday = make_live_gameday()

        nav = live_nav(self.request)["live_nav"]

        assert nav["state"] == "live"
        assert nav["label"] == "LIVE"
        assert nav["live_count"] == 1
        assert nav["href"] == gameday_ticker_url(gameday)
        assert nav["aria_label"] == "Liveticker: Spiel läuft"

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_no_gameday_today_is_the_idle_link_to_the_overview(self):
        nav = live_nav(self.request)["live_nav"]

        assert nav == {
            "state": "idle",
            "label": "Liveticker",
            "live_count": 0,
            "href": UrlService.build_absolute_url(LIVETICKER_V2_HOME),
            "aria_label": "Liveticker öffnen",
        }

    def test_cold_cache_costs_one_query_and_a_hit_none(self):
        make_live_gameday()

        with self.assertNumQueries(1):
            first = live_nav(self.request)
        with self.assertNumQueries(0):
            second = live_nav(self.request)

        assert first == second

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_a_broken_status_falls_back_to_the_legacy_entry(self):
        with mock.patch(
            "liveticker.context_processors.nav_status",
            side_effect=RuntimeError("status down"),
        ):
            nav = live_nav(self.request)["live_nav"]

        assert nav == legacy_nav_status()
        assert nav["href"] == reverse(LIVETICKER_HOME)


@override_settings(LIVETICKER_V2_ENABLED=False)
class TestLiveNavFlagOff(TestCase):
    def test_plain_legacy_link_without_touching_the_database(self):
        make_live_gameday()

        with self.assertNumQueries(0):
            nav = live_nav(RequestFactory().get("/"))["live_nav"]

        assert nav == {
            "state": "idle",
            "label": "Liveticker",
            "live_count": 0,
            "href": reverse(LIVETICKER_HOME),
            "aria_label": "Liveticker öffnen",
        }


@override_settings(LIVETICKER_V2_ENABLED=True, CACHES=ISOLATED_CACHES)
class TestStatusEndpoint(SnapshotCacheMixin, TestCase):
    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_anonymous_get_returns_the_five_nav_keys(self):
        make_live_gameday()

        response = self.client.get(reverse(LIVETICKER_STATUS))

        assert response.status_code == 200
        assert response["Content-Type"].startswith("application/json")
        assert set(response.json()) == {
            "state",
            "label",
            "live_count",
            "href",
            "aria_label",
        }
        assert response.json()["state"] == "live"
        assert response.json()["label"] == "LIVE"

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_answer_is_cached_for_thirty_seconds(self):
        response = self.client.get(reverse(LIVETICKER_STATUS))

        assert "max-age=30" in response["Cache-Control"]

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_post_is_not_allowed(self):
        response = self.client.post(reverse(LIVETICKER_STATUS))

        assert response.status_code == 405

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_endpoint_url_is_public(self):
        assert reverse(LIVETICKER_STATUS) == "/liveticker/status/"


@override_settings(LIVETICKER_V2_ENABLED=False)
class TestStatusEndpointFlagOff(TestCase):
    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_flag_off_returns_idle_and_the_legacy_link(self):
        response = self.client.get(reverse(LIVETICKER_STATUS))

        assert response.status_code == 200
        assert response.json() == {
            "state": "idle",
            "label": "Liveticker",
            "live_count": 0,
            "href": reverse(LIVETICKER_HOME),
            "aria_label": "Liveticker öffnen",
        }


@override_settings(LIVETICKER_V2_ENABLED=True, CACHES=ISOLATED_CACHES)
class TestRenderedHeader(SnapshotCacheMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.content = self.client.get(reverse(LEAGUE_GAMEDAY_LIST)).content.decode()

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_exactly_two_ticker_anchors_with_href_state_and_aria(self):
        anchors = ticker_anchors(self.content)

        assert len(anchors) == 2
        for anchor in anchors:
            assert anchor["href"] == UrlService.build_absolute_url(LIVETICKER_V2_HOME)
            assert anchor["data-state"] == "idle"
            assert anchor["aria-label"] == "Liveticker öffnen"
            assert "ls-ticker" in anchor["class"].split()
            assert anchor["data-live-nav"] == ""

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_one_anchor_in_the_bar_below_xl_and_one_in_the_desktop_block(self):
        assert re.search(
            r'<div class="d-xl-none me-auto ls-ticker-bar">\s*<a\b[^>]*data-live-nav',
            self.content,
        )
        assert re.search(
            r'<div class="d-none d-xl-flex align-items-center">\s*'
            r"<a\b[^>]*data-live-nav",
            self.content,
        )

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_no_dropdown_named_live_is_rendered(self):
        toggles = re.findall(
            r'<a class="nav-link dropdown-toggle"[^>]*>\s*(?P<name>[^<]+)',
            self.content,
        )

        assert "Live" not in [name.strip() for name in toggles]

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_guest_gets_a_sign_in_button(self):
        assert re.search(
            r'<a class="ls-signin[^"]*" href="'
            + re.escape(reverse("login"))
            + r'">Anmelden</a>',
            self.content,
        )

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_catalogue_sections_render_in_the_panel_and_sheet(self):
        assert self.content.count('data-section="spieltage"') == 2
        assert 'id="ls-all-areas-panel"' in self.content
        assert 'id="ls-all-areas-sheet"' in self.content
        assert "Übersicht" in self.content

    # query-assertion-exempt: header markup only; the page render's query cost is not what this test asserts
    def test_header_switches_at_1200_px_and_uses_the_brand_logo(self):
        # 768-1199px used to wrap and clip the right-hand items; the new bars
        # switch at the same 1200px line with a compact mobile bar.
        assert 'class="site-header"' in self.content
        assert "ls-bar--desktop" in self.content
        assert "ls-bar--mobile" in self.content
        assert "navbar" not in self.content
        assert "logo-ball-swoosh-on-dark.svg" in self.content
        assert "logo-wordmark-light.svg" in self.content
        assert f'href="{reverse("league-home")}"' in self.content
        assert 'aria-label="LeagueSphere Startseite"' in self.content

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_header_loads_the_polling_script(self):
        assert "league_manager/js/live_nav.js" in self.content


class TestErrorPage(TestCase):
    """Error pages must never render an empty ticker anchor.

    Django's ``page_not_found`` passes the request, so the context processor
    runs on a 404; the 500 page is rendered *without* a request, where the
    include's ``|default:`` filters are the only thing keeping the entry named.
    """

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_404_page_carries_the_legacy_ticker_link(self):
        response = self.client.get("/this-path-does-not-exist/")

        assert response.status_code == 404
        content = response.content.decode()
        anchors = ticker_anchors(content)
        assert len(anchors) == 2
        for anchor in anchors:
            assert anchor["href"] == "/liveticker/"
            assert anchor["data-state"] == "idle"
            assert anchor["aria-label"] == "Liveticker öffnen"
        assert content.count('<span class="ls-ticker__label">Liveticker</span>') == 2

    @override_settings(LIVETICKER_V2_ENABLED=True)
    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_404_page_keeps_a_named_link_with_the_flag_on(self):
        content = self.client.get("/this-path-does-not-exist/").content.decode()

        anchors = ticker_anchors(content)
        assert len(anchors) == 2
        for anchor in anchors:
            assert anchor["href"], "the error page must not link to nowhere"
            assert anchor["aria-label"], "the error page must name the link"

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_500_page_is_rendered_without_a_request_and_still_names_the_link(self):
        html = loader.get_template("500.html").render()

        anchors = ticker_anchors(html)
        assert len(anchors) == 2
        for anchor in anchors:
            assert anchor["href"] == "/liveticker/"
            assert anchor["data-state"] == "idle"
            assert anchor["aria-label"] == "Liveticker öffnen"
        assert html.count('<span class="ls-ticker__label">Liveticker</span>') == 2


class TestMenuRegistry(TestCase):
    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_the_live_group_is_gone(self):
        request = RequestFactory().get("/")
        request.user = AnonymousUser()

        assert "Live" not in get_menu_items(request)


class TestPollingScript(TestCase):
    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched to isolate the shared snapshot cache)
    def test_script_polls_the_status_endpoint_every_minute_while_visible(self):
        path = finders.find("league_manager/js/live_nav.js")
        assert path, "the header's status poller is missing from the static files"

        source = Path(path).read_text()

        assert "/liveticker/status/" in source
        assert "setInterval" in source
        assert "60000" in source
        assert "visibilityState" in source
        # A tab that comes back after being hidden refreshes immediately.
        assert "visibilitychange" in source
