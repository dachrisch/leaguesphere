"""R6-3 (R63): staff-only menus and page entry points become permission-driven.

While the relevant area is *off*, every entry is exactly today's; once it is
*on*, the kernel decides for the active league. These tests cover the roles the
plan names: anonymous, a referee (no Django user), a player, a team manager, a
league admin without ``is_staff`` and a ``SYSTEM_ADMIN``.
"""

from contextlib import contextmanager

from django.contrib.auth.models import AnonymousUser, User
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import translation

from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from core.authz import Actor, authz_scope
from core.authz.menu import menu_can
from core.authz.sources import REQUEST_ATTR, SESSION_KEY
from gameday_designer.menu import Gameday_designerMenuOrgaEntry
from gamedays.menu import GamedaysMenu, GamedaysMenuAdmin, GamedaysMenuTeam
from journey.menu import JourneyMenu
from matchreport.menu import MatchreportMenuAdmin
from officials.menu import OfficialsMenu
from officials.selfservice.policy import is_officials_staff
from gamedays.models import Gameday
from passcheck.menu import PasscheckMenu, PasscheckMenuAddEntryToOrgaGameday


class MenuBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        from access.tests.world import World

        cls.w = World()
        cls.staff = User.objects.create_user("menu-staff", is_staff=True)
        cls.plain = User.objects.create_user("menu-plain")
        cls.player = User.objects.create_user("menu-player")
        cls.tm = cls.w.user_with("menu-tm", preset="TEAM_MANAGER", team=cls.w.x)
        cls.la = cls.w.user_with("menu-la", preset="LEAGUE_ADMIN", league=cls.w.a)
        cls.sys = cls.w.user_with("menu-sys", preset="SYSTEM_ADMIN")
        # R4-6: the platform admin area cannot be switched on with only one
        # SYSTEM_ADMIN, and the admin-on tests below turn it on.
        cls.sys2 = User.objects.create_user("menu-sys2")
        Grant.objects.grant(cls.sys2, preset="SYSTEM_ADMIN", by=SYSTEM)
        cls.coordinator = cls.w.user_with("menu-coord", preset="OFFICIALS_COORDINATOR")

    @contextmanager
    def active_actor(self, actor, league=None):
        request = RequestFactory().get("/")
        request.user = actor.user if actor.user is not None else AnonymousUser()
        with authz_scope(actor, league.pk if league else None):
            setattr(request, REQUEST_ATTR, object())
            yield request

    @contextmanager
    def active(self, user, league=None):
        with self.active_actor(Actor(user=user), league) as request:
            yield request

    @staticmethod
    def names(menu, request):
        return [
            item["name"]
            for item in menu().get_menu_items(request)
            if not item.get("is_divider")
        ]

    @staticmethod
    def urls(menu, request):
        return [
            item["url"]
            for item in menu().get_menu_items(request)
            if not item.get("is_divider")
        ]

    def orga(self, user, league=None):
        with self.active(user, league) as request:
            return self.names(GamedaysMenuAdmin, request)


@override_settings(AUTHZ_CONTEXT=True)
class TestMenusOff(MenuBase):
    """Kind S: nothing changes while the areas are off."""

    def test_staff_keep_todays_entries(self):
        with self.active(self.staff, self.w.a) as request:
            assert self.names(GamedaysMenuAdmin, request) == [
                "Spieltag erstellen",
                "Backend",
            ]
            assert self.names(MatchreportMenuAdmin, request)  # one entry
            assert self.names(JourneyMenu, request) == ["Journey Dashboard"]
            assert self.names(Gameday_designerMenuOrgaEntry, request) == [
                "🎨 Spieltag Designer",
                "📊 Live Status",
            ]
            with translation.override("en"):
                assert self.names(Gameday_designerMenuOrgaEntry, request) == [
                    "🎨 Gameday Designer",
                    "📊 Live Status",
                ]
            assert "Offizielle Einträge" not in self.names(OfficialsMenu, request)

    def test_non_staff_get_no_admin_entries(self):
        for user in (self.plain, self.player, self.tm.user, self.la.user):
            with self.active(user, self.w.a) as request:
                with self.subTest(user=user.username):
                    assert self.names(GamedaysMenuAdmin, request) == []
                    assert self.names(MatchreportMenuAdmin, request) == []
                    assert self.names(JourneyMenu, request) == []
                    assert self.names(Gameday_designerMenuOrgaEntry, request) == []

    def test_spieltage_designer_link_is_non_staff_only(self):
        # a public read cannot express a switch: today's presentation stays
        non_staff = User.objects.create_user("menu-non-staff")
        with self.active(non_staff, self.w.a) as request:
            with self.assertNumQueries(0):  # a public read: no switch lookup
                assert "Spieltag ansehen" in self.names(GamedaysMenu, request)
        with self.active(self.staff, self.w.a) as request:
            with self.assertNumQueries(0):
                assert "Spieltag ansehen" not in self.names(GamedaysMenu, request)

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_superuser_keeps_the_officials_entries(self):
        superuser = User.objects.create_user("menu-super", is_superuser=True)
        with self.active(superuser, self.w.a) as request:
            assert "Offizielle Einträge" in self.names(OfficialsMenu, request)


@override_settings(AUTHZ_CONTEXT=True)
class TestMenusOn(MenuBase):
    def test_league_admin_without_is_staff_gets_gameday_create_not_backend(self):
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        assert not self.la.user.is_staff
        assert self.orga(self.la.user, self.w.a) == ["Spieltag erstellen"]

    def test_system_admin_gets_backend_and_create(self):
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        set_rollout(league="platform", area="admin", mode="on")
        assert set(self.orga(self.sys.user, self.w.a)) == {
            "Spieltag erstellen",
            "Backend",
        }

    def test_staff_without_a_grant_gets_no_admin_entry(self):
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        set_rollout(league="platform", area="admin", mode="on")
        set_rollout(league="platform", area="misc", mode="on")
        assert self.orga(self.staff, self.w.a) == []
        with self.active(self.staff, self.w.a) as request:
            assert self.names(MatchreportMenuAdmin, request) == []
            assert self.names(JourneyMenu, request) == []
            assert self.names(Gameday_designerMenuOrgaEntry, request) == []

    def test_team_manager_keeps_team_entries(self):
        set_rollout(league=self.w.a, area="rosters", mode="on")
        with self.active(self.tm.user, self.w.a) as request:
            assert "Spieler erstellen" in self.names(PasscheckMenu, request)
            assert self.names(PasscheckMenuAddEntryToOrgaGameday, request) == [
                "offene Spielerwechsel",
                "offene Spieleränderungen",
            ]

    def test_officials_coordinator_gets_the_department_entries(self):
        set_rollout(league="platform", area="officials-dept", mode="on")
        with self.active(self.coordinator.user, self.w.a) as request:
            assert "Offizielle Einträge" in self.names(OfficialsMenu, request)
            # the self-service banner's is_staff is the same decision (R3-6)
            assert is_officials_staff(request) is True
        with self.active(self.plain, self.w.a) as request:
            assert is_officials_staff(request) is False

    def test_team_ids_follow_team_manage_in_the_league(self):
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        with self.active(self.la.user, self.w.a) as request:
            assert menu_can(
                request, "team.manage", league=self.w.a, legacy=lambda: False
            )
        with self.active(self.plain, self.w.a) as request:
            assert not menu_can(
                request, "team.manage", league=self.w.a, legacy=lambda: False
            )

    def test_a_league_grant_of_another_active_league_is_not_shown(self):
        # A and B both on: the LA of A on B's page must see nothing (D19)
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        set_rollout(league=self.w.b, area="gamedays", mode="on")
        assert self.orga(self.la.user, self.w.b) == []
        assert self.orga(self.la.user, self.w.a) == ["Spieltag erstellen"]


@override_settings(AUTHZ_CONTEXT=True)
class TestReferee(MenuBase):
    def test_a_referee_without_a_django_user_gets_no_admin_entry(self):
        # a Moodle-only official: an actor with official_id and no user
        referee = Actor(official_id=7)
        with self.active_actor(referee, None) as request:
            assert self.names(GamedaysMenuAdmin, request) == []
            assert self.names(MatchreportMenuAdmin, request) == []
            assert self.names(JourneyMenu, request) == []
            assert self.names(Gameday_designerMenuOrgaEntry, request) == []


@override_settings(AUTHZ_CONTEXT=True)
class TestMenuQueryBudget(MenuBase):
    def test_anonymous_and_flag_off_pay_nothing_and_on_pays_one_switch_read(self):
        # anonymous: the early return, no rollout lookup
        with self.active(AnonymousUser(), self.w.a) as request:
            with self.assertNumQueries(0):
                assert (
                    menu_can(request, "gameday.create", legacy=lambda: False) is False
                )
        # the flag off: the legacy answer, no lookup
        with self.active(self.plain, self.w.a) as request:
            with override_settings(AUTHZ_CONTEXT=False), self.assertNumQueries(0):
                assert (
                    menu_can(request, "gameday.create", legacy=lambda: False) is False
                )
        # flag on, no area on: exactly one cached rollout read
        with self.active(self.plain, self.w.a) as request:
            with self.assertNumQueries(1):
                assert (
                    menu_can(request, "gameday.create", legacy=lambda: False) is False
                )


@override_settings(AUTHZ_CONTEXT=True)
class TestGamedayPageEntryPoints(MenuBase):
    """The template's edit entry points are ``gameday.edit``, not ``is_staff``."""

    def setUp(self):
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        self.client = Client()
        self.gameinfos = reverse(
            "league-gameday-gameinfos-update", kwargs={"pk": self.w.gd.pk}
        ).encode()

    def _login(self, user):
        self.client.force_login(user)
        session = self.client.session
        session[SESSION_KEY] = self.w.a.pk
        session.save()

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_league_admin_without_is_staff_sees_the_edit_entry_points(self):
        assert not self.la.user.is_staff
        self._login(self.la.user)
        response = self.client.get(
            reverse("league-gameday-detail", kwargs={"pk": self.w.gd.pk})
        )
        assert response.status_code == 200
        assert b"Spieltag bearbeiten" in response.content
        assert self.gameinfos in response.content  # the schedule edit button

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_a_plain_user_gets_no_edit_entry_points(self):
        self._login(self.plain)
        response = self.client.get(
            reverse("league-gameday-detail", kwargs={"pk": self.w.gd.pk})
        )
        assert response.status_code == 200
        assert b"Spieltag bearbeiten" not in response.content
        assert self.gameinfos not in response.content

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_league_admin_sees_the_seasons_link_in_the_list(self):
        self._login(self.la.user)
        response = self.client.get(reverse("league-gameday-list"))
        assert response.status_code == 200
        assert b"Saisons" in response.content

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_staff_without_a_grant_loses_the_entry_point_when_on(self):
        self._login(self.staff)
        response = self.client.get(
            reverse("league-gameday-detail", kwargs={"pk": self.w.gd.pk})
        )
        assert b"Spieltag bearbeiten" not in response.content
        assert self.gameinfos not in response.content

    def _panel(self, user, status=Gameday.STATUS_PUBLISHED):
        """The switch-dependent entries of the page, and what they open answers."""
        Gameday.objects.filter(pk=self.w.gd.pk).update(status=status)
        self._login(user)
        kwargs = {"pk": self.w.gd.pk}
        page = self.client.get(reverse("league-gameday-detail", kwargs=kwargs))
        shown = {}
        for name in (
            "matchreport-gameday-detail",
            "matchreport-gameday-passcheck-download",
            "league-gameday-delete",
        ):
            url = reverse(name, kwargs=kwargs)
            shown[name] = f'"{url}"'.encode() in page.content
            if name == "league-gameday-delete":
                answer = self.client.post(url).status_code == 302
            else:
                answer = self.client.get(url).status_code == 200
            assert shown[name] is answer, name
        return list(shown.values())

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_the_author_sees_no_panel_entry_that_would_refuse(self):
        assert self._panel(self.w.author) == [False, False, False]

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_the_author_may_delete_a_draft(self):
        # not self.w.author: the account with pk 1 never owns a draft
        Gameday.objects.filter(pk=self.w.gd.pk).update(author=self.plain)
        assert self._panel(self.plain, Gameday.STATUS_DRAFT) == [False, False, True]

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_a_league_admin_sees_what_each_switch_allows(self):
        # the reports' own switches are off: staff only
        assert self._panel(self.la.user) == [False, False, True]

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_a_league_admin_reads_the_passcheck_list_with_the_rosters_switch(self):
        set_rollout(league=self.w.a, area="rosters", mode="on")
        assert self._panel(self.la.user) == [False, True, True]


@override_settings(AUTHZ_CONTEXT=True)
class TestLeagueTableTeamIds(MenuBase):
    def setUp(self):
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        from league_table.tests.setup_factories.factories_leaguetable import (
            LeagueSeasonConfigFactory,
        )

        self.w.a.slug = "menu-a"
        self.w.a.save()
        self.w.season.slug = "menu-2030"
        self.w.season.save()
        LeagueSeasonConfigFactory(league=self.w.a, season=self.w.season)
        self.url = reverse(
            "league-table-overall-table-by-slug-and-table",
            kwargs={"league": "menu-a", "season": "menu-2030"},
        )

    def _get(self, user):
        client = Client()
        if user is not None:
            client.force_login(user)
            session = client.session
            session[SESSION_KEY] = self.w.a.pk
            session.save()
        return client.get(self.url)

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_the_view_sets_show_team_ids_for_team_manage(self):
        response = self._get(self.la.user)
        assert response.status_code == 200
        assert response.context["show_team_ids"] is True

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_the_view_hides_team_ids_for_a_plain_user(self):
        response = self._get(self.plain)
        assert response.status_code == 200
        assert response.context["show_team_ids"] is False

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_an_anonymous_table_renders_without_team_ids(self):
        response = self._get(None)
        assert response.status_code == 200
        assert response.context["show_team_ids"] is False

    def test_the_partial_renders_the_team_id_column_from_the_flag(self):
        from django.template.loader import render_to_string

        info = {"table": []}
        with self.assertNumQueries(0):
            shown = render_to_string(
                "leaguetable/league_table.html",
                {"info": info, "show_team_ids": True},
            )
            hidden = render_to_string("leaguetable/league_table.html", {"info": info})
        assert "Team-ID" in shown
        assert "Team-ID" not in hidden


@override_settings(AUTHZ_CONTEXT=True)
class TestMenuGatedByActiveLeague(MenuBase):
    def test_an_admin_entry_of_another_league_is_not_shown(self):
        # the LA of A is on, B is off: the active league is B on the page
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        assert self.orga(self.la.user, self.w.b) == []


class TestVenueMenuEntry(TestCase):
    # query-assertion-exempt: menu item construction, no database read
    def test_venues_link_is_under_the_team_menu(self):
        request = RequestFactory().get("/")
        request.user = AnonymousUser()
        assert GamedaysMenuTeam.get_name() == "Team"
        items = GamedaysMenuTeam().get_menu_items(request)
        assert [item["url"] for item in items] == [reverse("venue-map-page")]
        assert items[0]["name"] == "Teamkarte"


class TestGamedayPageOff(MenuBase):
    """Kind S: with the area off, a non-staff author sees exactly today's page."""

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_author_does_not_get_the_staff_admin_card(self):
        client = Client()
        client.force_login(self.w.author)
        response = client.get(
            reverse("league-gameday-detail", kwargs={"pk": self.w.gd.pk})
        )
        assert response.status_code == 200
        assert b"Spieltag bearbeiten" not in response.content  # admin card: staff
        assert (
            reverse(
                "league-gameday-gameinfos-update", kwargs={"pk": self.w.gd.pk}
            ).encode()
            not in response.content
        )

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_staff_gets_the_admin_card(self):
        client = Client()
        client.force_login(self.staff)
        response = client.get(
            reverse("league-gameday-detail", kwargs={"pk": self.w.gd.pk})
        )
        assert b"Spieltag bearbeiten" in response.content

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_staff_detail_page_sets_show_team_ids(self):
        # the detail page includes leaguetable/league_table.html: the view must
        # supply the flag, or staff silently lose the Team-ID column (kind S).
        client = Client()
        client.force_login(self.staff)
        response = client.get(
            reverse("league-gameday-detail", kwargs={"pk": self.w.gd.pk})
        )
        assert response.status_code == 200
        assert response.context["show_team_ids"] is True

    # query-assertion-exempt: page behavior; the menu adapter's query budget is pinned in core/tests/test_authz_menu.py.
    def test_plain_detail_page_hides_team_ids(self):
        client = Client()
        client.force_login(self.plain)
        response = client.get(
            reverse("league-gameday-detail", kwargs={"pk": self.w.gd.pk})
        )
        assert response.status_code == 200
        assert response.context["show_team_ids"] is False
