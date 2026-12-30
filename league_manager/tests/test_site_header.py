"""The option D site header: entries, language links, switcher, live pill."""

from contextlib import ExitStack
from unittest import mock

from django.contrib.auth.models import AnonymousUser, User
from django.core.cache import cache
from django.db import connection
from django.middleware.csrf import get_token
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import translation

from core.url_service import UrlService
from league_manager.context_processors import global_menu
from league_manager.navigation import NavCatalogue, build_nav_catalogue
from league_manager.utils.utils import get_menu_items
from liveticker.constants import LIVETICKER_V2_HOME

HEADER = "includes/site_header.html"
LIVE = "includes/live_nav.html"

CATALOGUE = NavCatalogue(
    sections=[
        {
            "key": "spieltage",
            "name": "Spieltage",
            "items": [
                {
                    "id": "spieltage-overview",
                    "label": "Übersicht",
                    "url": "/gamedays/",
                    "static": False,
                }
            ],
        },
        {
            "key": "team",
            "name": "Team",
            "items": [
                {
                    "id": "team-map",
                    "label": "Teamkarte",
                    "url": "/team/map/",
                    "static": False,
                },
                {
                    "id": "team-embed",
                    "label": "Widget einbetten",
                    "url": "https://example.test/embed/",
                    "static": True,
                },
            ],
        },
    ],
    entries=[],
)


def _request(user=None, path="/gamedays/?page=2"):
    request = RequestFactory().get(path)
    request.user = user if user is not None else AnonymousUser()
    return request


def _context(user=None, catalogue=CATALOGUE, **extra):
    request = extra.pop("request", None) or _request(user)
    context = {
        "request": request,
        "user": getattr(request, "user", AnonymousUser()),
        "csrf_token": get_token(request),
        "nav_catalogue": catalogue,
        **extra,
    }
    return request, context


def _render(user=None, catalogue=CATALOGUE, template=HEADER, **extra):
    _req, context = _context(user=user, catalogue=catalogue, **extra)
    # The rendered header is driven by the explicit catalogue; keep the
    # legacy global_menu processor from touching the database in SimpleTestCase.
    with mock.patch(
        "league_manager.context_processors.get_menu_items", return_value={}
    ):
        return render_to_string(template, context, request=_req)


def _access_context(stack, count=2):
    """Patch the access_header tag's data source (no database needed)."""
    stack.enter_context(override_settings(AUTHZ_CONTEXT=True))
    stack.enter_context(
        mock.patch(
            "access.templatetags.access_header.actor_for",
            return_value=(object(), None),
        )
    )
    stack.enter_context(
        mock.patch(
            "access.templatetags.access_header.requests.area_on", return_value=True
        )
    )
    stack.enter_context(
        mock.patch(
            "access.templatetags.access_header.requests.manages_people",
            return_value=True,
        )
    )
    stack.enter_context(
        mock.patch("access.templatetags.access_header._count", return_value=count)
    )
    stack.enter_context(
        mock.patch(
            "access.templatetags.league_switch.actor_for",
            return_value=(object(), None),
        )
    )
    stack.enter_context(
        mock.patch(
            "access.templatetags.league_switch._leagues_with_an_area_on",
            return_value=set(),
        )
    )


def _switcher_context(stack):
    """Patch the league_switcher tag so it returns two leagues (no database)."""
    stack.enter_context(override_settings(AUTHZ_CONTEXT=True))
    stack.enter_context(
        mock.patch(
            "access.templatetags.league_switch.actor_for",
            return_value=(object(), 1),
        )
    )
    stack.enter_context(
        mock.patch(
            "access.templatetags.league_switch._leagues_with_an_area_on",
            return_value={1, 2},
        )
    )
    stack.enter_context(
        mock.patch(
            "access.templatetags.league_switch.member_leagues",
            return_value=({1: ("a", "Alpha"), 2: ("b", "Beta")}, None),
        )
    )


class HeaderMarkupTests(SimpleTestCase):
    def test_guest_gets_help_and_sign_in_but_no_avatar_or_account_menu(self):
        html = _render(AnonymousUser())

        assert 'class="site-header"' in html
        assert 'aria-label="Hilfe"' in html
        assert 'href="/login/"' in html
        assert ">Anmelden</a>" in html
        assert "account-nav" not in html
        assert "access-nav" not in html
        assert "logout-form" not in html
        assert "access-badge" not in html
        assert 'class="ls-avatar"' not in html

    def test_view_as_user_menu_item_is_translated(self):
        with ExitStack() as stack:
            _access_context(stack)
            stack.enter_context(
                mock.patch("access.impersonation.is_system_admin", return_value=True)
            )
            user = User(username="admin")
            with translation.override("de"):
                german = _render(user)
            with translation.override("en"):
                english = _render(user)
        assert 'id="impersonate-nav"' in german
        assert "Als Benutzer ansehen" in german
        assert "View as user" in english
        assert "Als Benutzer ansehen" not in english

    def test_authenticated_user_sees_avatar_initials_and_account_menu(self):
        with ExitStack() as stack:
            _access_context(stack, count=2)
            user = User(username="jdoe", first_name="Jane", last_name="Doe")
            html = _render(user)

        assert 'class="ls-avatar"' in html
        assert 'class="ls-avatar__initials"' in html
        assert ">JD</span>" in html
        assert 'id="account-nav"' in html
        assert 'id="access-nav"' in html
        assert reverse("access-my") in html
        assert 'id="roles-nav"' in html
        assert reverse("access-people") in html
        assert reverse("requests-inbox") in html
        assert 'id="access-badge">2<' in html
        assert "offen" in html
        assert 'id="logout-form"' in html
        assert 'action="/logout/"' in html
        assert 'method="post"' in html

    def test_account_menu_opens_with_the_identity_and_the_personal_area(self):
        with ExitStack() as stack:
            _access_context(stack, count=0)
            html = _render(User(username="<jdoe>", email="jane@example.com"))

        menu = html.split('id="account-nav"', 1)[1].split('id="logout-form"', 1)[0]
        assert "&lt;jdoe&gt;" in menu and "<jdoe>" not in menu
        assert ">jane@example.com</span>" in menu
        assert f'href="{reverse("home")}"' in menu
        order = [
            menu.index(part)
            for part in ("&lt;jdoe&gt;", "jane@", "Mein Bereich", 'id="access-nav"')
        ]
        assert order == sorted(order)

    def test_account_menu_links_my_teams_in_both_languages(self):
        with ExitStack() as stack:
            _access_context(stack)
            user = User(username="member")
            with translation.override("de"):
                german = _render(user)
            with translation.override("en"):
                english = _render(user)
        assert 'id="teams-nav"' in german
        assert f'href="{reverse("teammanager")}"' in german
        assert "Meine Teams" in german
        assert "Meine Teams" not in english
        assert "My teams" in english

    def test_account_menu_without_email_or_access_header(self):
        with mock.patch(
            "access.templatetags.access_header._compute_access_header",
            return_value=None,
        ):
            html = _render(User(username="member"))

        menu = html.split('id="account-nav"', 1)[1].split('id="logout-form"', 1)[0]
        assert ">member</span>" in menu
        assert "ls-account__email" not in menu
        assert "Mein Bereich" in menu
        assert 'id="access-nav"' not in menu

    def test_avatar_initials_fall_back_to_username(self):
        with ExitStack() as stack:
            _access_context(stack, count=0)
            user = User(username="coach_7")
            html = _render(user)

        assert ">CO</span>" in html
        assert "access-badge" not in html

    def test_panel_and_mobile_sheet_render_from_nav_catalogue_not_menu_items(self):
        html = _render(
            AnonymousUser(),
            menu_items={
                "Trap": {
                    "name": "Trap",
                    "items": [
                        {"name": "STALE_MENU_TRAP", "url": "/trap/", "static": False}
                    ],
                }
            },
        )

        assert "STALE_MENU_TRAP" not in html
        assert html.count('data-section="spieltage"') == 2
        assert html.count('data-section="team"') == 2
        assert html.count("Teamkarte") == 2
        assert html.count("Widget einbetten") == 2
        # Static entries open in a new tab.
        assert (
            'href="https://example.test/embed/" rel="noopener" target="_blank"' in html
        )
        # "Mein Bereich" is the first entry of both the panel and the sheet.
        assert html.count("Mein Bereich") >= 2
        assert html.index("Mein Bereich") < html.index("Teamkarte")

    def test_header_tolerates_missing_nav_catalogue(self):
        html = _render(AnonymousUser(), catalogue=None)

        assert 'class="site-header"' in html
        assert "Mein Bereich" in html

    def test_removes_bootstrap_navbar_and_bg_steel_from_the_header(self):
        html = _render(AnonymousUser())

        assert "navbar" not in html
        assert "bg-steel" not in html

    def test_desktop_bar_has_brand_all_areas_omnisearch_and_help(self):
        html = _render(AnonymousUser())

        assert "league_manager/brand/logo-ball-swoosh-on-dark.svg" in html
        assert "league_manager/brand/logo-wordmark-light.svg" in html
        assert 'aria-label="LeagueSphere Startseite"' in html
        assert reverse("league-home") in html
        assert ">Alle Bereiche</span>" in html
        assert 'aria-controls="ls-all-areas-panel"' in html
        assert 'aria-expanded="false"' in html
        # The omnisearch mount point lives inside the desktop search slot.
        search_slot = html.split("data-search-desktop", 1)[1]
        assert 'id="ls-omnisearch"' in search_slot
        assert 'data-endpoint="/api/nav/search/"' in search_slot
        assert 'role="search"' in search_slot
        assert f'action="{reverse("help-index")}"' in search_slot
        assert "Suchen: Seiten, Teams, Spieltage, Aktionen" in search_slot
        assert "Strg K" in search_slot

    def test_mobile_bar_has_hamburger_brand_search_and_avatar_slot(self):
        html = _render(AnonymousUser())

        assert 'aria-controls="ls-all-areas-sheet"' in html
        assert 'aria-label="Menü öffnen"' in html
        assert 'aria-label="Suche öffnen"' in html
        assert 'id="ls-all-areas-sheet"' in html
        assert 'id="ls-search-sheet"' in html
        assert "data-mobile-search-mount" in html
        assert ">Alle Bereiche</h2>" in html
        assert "league_manager/css/site_header.css" in html
        assert "league_manager/js/site_header.js" in html

    def test_mobile_sheet_has_account_footer_entries(self):
        html = _render(AnonymousUser())

        sheet = html.split('id="ls-all-areas-sheet"', 1)[1]
        assert "data-language-switcher" in sheet
        assert f'href="{reverse("help-index")}"' in sheet
        assert "Hilfe" in sheet
        assert f'href="{reverse("login")}"' in sheet
        assert "Anmelden" in sheet
        assert "Abmelden" not in sheet
        assert 'href="/logout/"' not in sheet

    def test_mobile_sheet_has_logout_for_authenticated_users(self):
        with ExitStack() as stack:
            _access_context(stack, count=0)
            html = _render(User(username="member"))

        sheet = html.split('id="ls-all-areas-sheet"', 1)[1].split(
            'id="ls-search-sheet"', 1
        )[0]
        assert "Abmelden" in sheet
        # The mobile sheet submits the one account-menu logout form.
        assert 'form="logout-form"' in sheet
        assert html.count('action="/logout/"') == 1
        assert html.count('id="logout-form"') == 1


class LanguageSwitcherTests(SimpleTestCase):
    def test_language_links_keep_the_current_path_and_live_in_menu_and_sheet(self):
        request = _request(AnonymousUser(), path="/gamedays/?page=2")
        with translation.override("en"):
            html = _render(AnonymousUser(), request=request)

        assert html.count("data-language-switcher") == 1
        assert ">English</span>" in html
        assert ">Deutsch</a>" in html
        assert "/i18n/setlang/?language=de&amp;next=/gamedays/%3Fpage%3D2" in html
        assert "language=en&amp;next=" not in html
        assert ">Language</span>" in html

    def test_account_menu_also_carries_the_language_switcher(self):
        with ExitStack() as stack:
            _access_context(stack, count=0)
            request = _request(User(username="member"), path="/gamedays/?page=2")
            with translation.override("en"):
                html = _render(User(username="member"), request=request)

        assert html.count("data-language-switcher") == 2
        assert 'id="account-nav"' in html
        account = html.split('id="account-nav"', 1)[1]
        assert "data-language-switcher" in account


class LeagueSwitcherTests(SimpleTestCase):
    def test_switcher_forms_render_when_the_tag_returns_leagues(self):
        with ExitStack() as stack:
            _access_context(stack, count=0)
            _switcher_context(stack)
            request = _request(User(username="member"), path="/gamedays/")
            with translation.override("de"):
                html = _render(User(username="member"), request=request)

        assert 'data-testid="league-switcher"' in html
        assert 'name="league" value="a"' in html
        assert 'name="league" value="b"' in html
        assert 'action="/access/switch-league/"' in html
        assert 'method="post"' in html
        assert "csrfmiddlewaretoken" in html
        assert 'name="next" value="/gamedays/"' in html
        assert html.count('aria-current="true"') == 1
        assert "Alpha" in html
        assert "Beta" in html
        assert html.count("bi-check2") == 1

    def test_without_an_active_league_the_toggle_invites_a_choice(self):
        with ExitStack() as stack:
            _access_context(stack, count=0)
            stack.enter_context(override_settings(AUTHZ_CONTEXT=True))
            stack.enter_context(
                mock.patch(
                    "access.templatetags.league_switch.actor_for",
                    return_value=(object(), None),
                )
            )
            stack.enter_context(
                mock.patch(
                    "access.templatetags.league_switch._leagues_with_an_area_on",
                    return_value={1, 2},
                )
            )
            stack.enter_context(
                mock.patch(
                    "access.templatetags.league_switch.member_leagues",
                    return_value=({1: ("a", "Alpha"), 2: ("b", "Beta")}, None),
                )
            )
            html = _render(User(username="member"))

        assert "Liga wählen" in html
        assert 'aria-current="true"' not in html
        assert "bi-check2" not in html

    def test_switcher_is_absent_when_the_tag_returns_none(self):
        with ExitStack() as stack:
            _access_context(stack, count=0)
            html = _render(User(username="member"))

        assert "league-switcher" not in html
        assert "access/switch-league" not in html


class LivePillTests(SimpleTestCase):
    def test_idle_state_keeps_the_named_legacy_link_and_hides_with_css(self):
        html = _render(
            AnonymousUser(),
            template=LIVE,
            live_nav={
                "state": "idle",
                "label": "Liveticker",
                "live_count": 0,
                "href": "/liveticker/v2/",
                "aria_label": "Liveticker öffnen",
            },
        )

        assert 'class="ls-ticker"' in html
        assert "data-live-nav" in html
        assert 'data-state="idle"' in html
        assert 'href="/liveticker/v2/"' in html
        assert 'aria-label="Liveticker öffnen"' in html
        assert '<span class="ls-ticker__label">Liveticker</span>' in html

    def test_live_state_renders_the_count_pill_in_both_bars(self):
        live = {
            "state": "live",
            "label": "LIVE",
            "live_count": 3,
            "href": "/liveticker/v2/gameday/1/",
            "aria_label": "Liveticker: Spiel läuft",
        }
        html = _render(AnonymousUser(), live_nav=live)

        assert html.count("data-live-nav") == 2
        assert html.count('data-state="live"') == 2
        assert html.count('data-live-count="3"') == 2
        assert html.count("Liveticker: Spiel läuft") == 2
        assert html.count('class="ls-ticker__word">Live · </span>3') == 2

    def test_missing_live_nav_falls_back_to_a_named_link(self):
        html = _render(AnonymousUser(), template=LIVE)

        assert f'href="{UrlService.build_absolute_url(LIVETICKER_V2_HOME)}"' in html
        assert 'data-state="idle"' in html
        assert 'aria-label="Liveticker öffnen"' in html
        assert '<span class="ls-ticker__label">Liveticker</span>' in html

    def test_header_polls_the_status_endpoint(self):
        html = _render(AnonymousUser())

        assert "league_manager/js/live_nav.js" in html


class CatalogueReuseTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_catalogue_reuses_the_global_menu_mapping_for_the_request(self):
        request = _request(AnonymousUser())
        context = global_menu(request)

        assert context["menu_items"] is request._league_manager_menu_items
        with self.assertNumQueries(0):
            catalogue = build_nav_catalogue(request)
        assert "team" in [section["key"] for section in catalogue.sections]


class HeaderIntegrationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_public_page_renders_guest_header_without_staff_entries(self):
        with self.assertNumQueries(4):
            response = self.client.get("/login/")

        assert response.status_code == 200
        html = response.content.decode()
        assert 'class="site-header"' in html
        assert 'data-section="spieltage"' in html
        assert 'data-section="orga"' not in html
        assert "account-nav" not in html
        assert ">Anmelden</a>" in html

    def test_staff_catalogue_contains_staff_sections_that_the_header_renders(self):
        user = User.objects.create_superuser(
            username="header_staff", password="pw", email="staff@example.test"
        )
        with CaptureQueriesContext(connection) as baseline:
            get_menu_items(_request(user))
        request = _request(user)
        with self.assertNumQueries(len(baseline)):
            catalogue = build_nav_catalogue(request)

        assert "orga" in {section["key"] for section in catalogue.sections}
        html = _render(user, catalogue=catalogue, request=request)
        assert 'data-section="orga"' in html
        assert 'data-section="spieltage"' in html
