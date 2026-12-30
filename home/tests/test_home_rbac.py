"""The home page through the platform ``misc`` switch (R3-9).

*On*: a user's team is the team of their team manager grant, else their
profile team (D41, read-only until R7), never a team named like the user; the
league overview ("Liga-Verwaltung", "Saisons") is ``league.overview``, a
league admin's, and shows the newest published gameday of their leagues.
*Off* (and *shadow*) keep today's rules: profile team, then team account;
the overview for staff, every league, drafts included.
"""

import datetime

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from access import shadow
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON, SHADOW
from gamedays.models import Gameday, UserProfile
from home.service.home_service import build_context, team_for_user

TODAY = datetime.date(2030, 5, 1)


def labels(context):
    return [section["label"] for section in context["sections"]]


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = w = World()
        cls.la = w.user_with("la", preset="LEAGUE_ADMIN", league=w.a).user
        cls.tm = w.user_with("tm", preset="TEAM_MANAGER", team=w.y).user
        UserProfile.objects.create(user=cls.tm, team=w.x)
        cls.profiled = User.objects.create_user("profiled")
        UserProfile.objects.create(user=cls.profiled, team=w.z)
        cls.account = User.objects.create_user(w.x.name)  # a shared team account
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.sa = w.user_with("sa", preset="SYSTEM_ADMIN").user
        # B's newest gameday is a draft dated after A's
        Gameday.objects.filter(pk=w.gd_b.pk).update(
            status=Gameday.STATUS_DRAFT, date=datetime.date(2030, 6, 1)
        )

    def setUp(self):
        shadow.flush()

    def fresh(self, user):
        return User.objects.get(pk=user.pk)  # a new request: no cached actor

    def on(self, mode=ON):
        set_rollout(league="platform", area="misc", mode=mode)


class TestTeamForUser(Base):
    def test_off_the_profile_then_the_team_account(self):
        tm = self.fresh(self.tm)
        with self.assertNumQueries(2):  # profile, rollout rows
            assert team_for_user(tm) == self.w.x
        assert team_for_user(self.fresh(self.account)) == self.w.x

    def test_on_the_grant_wins_then_the_profile_and_no_name_match(self):
        self.on()
        tm = self.fresh(self.tm)
        with self.assertNumQueries(4):  # profile, rollout rows, grants, team
            assert team_for_user(tm) == self.w.y
        assert team_for_user(self.fresh(self.profiled)) == self.w.z  # D41
        assert team_for_user(self.fresh(self.account)) is None


class TestOverview(Base):
    def test_off_staff_oversee_every_league(self):
        user = self.fresh(self.staff)
        with self.assertNumQueries(14):
            context = build_context(user, today=TODAY)
        assert context["role"] == "staff"
        assert "Saisons" in labels(context)
        assert context["context_text"].startswith("B")  # the newest, a draft
        guest = build_context(self.fresh(self.la), today=TODAY)
        assert guest["role"] == "guest" and "Saisons" not in labels(guest)

    def test_shadow_keeps_the_legacy_answer_and_compares(self):
        self.on(SHADOW)
        user = self.fresh(self.la)
        with self.assertNumQueries(4):
            with self.assertLogs("authz.shadow", "WARNING") as logs:
                context = build_context(user, today=TODAY)
        assert context["role"] == "guest"
        (line,) = logs.output  # one per overseen league: A
        assert "action=league.overview" in line
        assert "intended=D7-author rule=league:LEAGUE_ADMIN" in line

    def test_on_the_league_admin_oversees_their_leagues_published_gamedays(self):
        self.on()
        user = self.fresh(self.la)
        with self.assertNumQueries(17):
            context = build_context(user, today=TODAY)
        assert context["role"] == "staff"
        assert context["role_text"] == "Liga-Verwaltung"  # #3146 finding 15
        assert "Saisons" in labels(context)
        assert context["context_text"] is None
        assert context["league_links"] == [
            {
                "name": "A",
                "slug": "a",
                "dashboard_url": "/gamedays/gamedays/2030/A/",
            }
        ]
        alone = build_context(self.fresh(self.staff), today=TODAY)
        assert alone["role"] == "guest" and "Saisons" not in labels(alone)

    def test_on_the_system_admin_oversees_every_league_without_drafts(self):
        self.on()
        user = self.fresh(self.sa)
        with self.assertNumQueries(17):
            context = build_context(user, today=TODAY)
        assert context["role"] == "staff"
        assert context["role_text"] == "System-Administration"  # #3146 finding 15
        assert context["context_text"] is None
        assert [link["name"] for link in context["league_links"]] == ["A", "B"]

    def test_on_the_review_card_counts_the_admins_published_gamedays(self):
        # a past draft of league B in the same season stays out of A's review
        Gameday.objects.filter(pk=self.w.gd_b.pk).update(
            date=datetime.date(2030, 4, 30)
        )
        self.on()
        user = self.fresh(self.la)
        with self.assertNumQueries(17):
            context = build_context(user, today=TODAY)
        assert context["role"] == "staff"
        assert "draft of B" not in str(context["cards"])

    def test_league_links_cover_empty_override_and_year_fallback(self):
        from gamedays.models import League, Season
        from home.service.cards.providers import Overview, _league_links
        from league_table.models import LeagueSeasonConfig

        League.objects.create(name="Empty League")
        next_season = Season.objects.create(name="2031", slug="2031")
        LeagueSeasonConfig.objects.create(
            league=self.w.a,
            season=next_season,
            current_for_league=self.w.a.pk,
        )
        with self.assertNumQueries(3):
            links = _league_links(Overview(True, live=True), TODAY)
        by_name = {link["name"]: link for link in links}
        assert by_name["A"]["dashboard_url"] == "/gamedays/gamedays/2031/A/"
        assert (
            by_name["Empty League"]["dashboard_url"]
            == "/gamedays/gamedays/2030/Empty%20League/"
        )
        with self.assertNumQueries(0):
            assert _league_links(Overview(True, frozenset(), live=True), TODAY) == []

    def test_the_anonymous_oversee_nothing_for_free(self):
        from django.contrib.auth.models import AnonymousUser

        from home.service.cards.providers import league_overview

        with self.assertNumQueries(0):
            assert league_overview(AnonymousUser()).allowed is False


class TestClubManager(Base):
    def _club_manager(self):
        return self.w.user_with(
            "club-manager", preset="CLUB_MANAGER", club=self.w.club_a
        ).user

    def test_on_a_club_manager_without_a_team_gets_the_club_role(self):
        self.on()
        context = build_context(self.fresh(self._club_manager()), today=TODAY)

        assert context["role"] == "club"
        assert context["role_text"] == "Vereinsmanager für World Club A"
        (card,) = context["cards"]
        assert card["key"] == "club"
        assert card["title"] == "Vereinsverwaltung"
        assert "World Club A" in card["summary"]
        assert card["links"] == [
            {
                "label": "Verein öffnen",
                "url": reverse("club-detail", kwargs={"slug": self.w.club_a.slug}),
            }
        ]

    def test_on_the_club_manager_page_stays_query_flat(self):
        self.on()
        user = self.fresh(self._club_manager())
        with self.assertNumQueries(4):
            build_context(user, today=TODAY)

    def test_off_keeps_the_guest_message_for_a_club_manager(self):
        context = build_context(self.fresh(self._club_manager()), today=TODAY)

        assert context["role"] == "guest"
        assert "kein Team zugeordnet" in context["role_text"]

    # query-assertion-exempt: precedence outcome; the club page query budget is pinned in test_on_the_club_manager_page_stays_query_flat
    def test_a_team_grant_wins_over_the_club_role(self):
        from access.models import SYSTEM, Grant

        self.on()
        user = self._club_manager()
        Grant.objects.grant(user, preset="TEAM_MANAGER", team=self.w.x, by=SYSTEM)
        context = build_context(self.fresh(user), today=TODAY)

        assert context["role"] == "team"
        assert context["team"] == self.w.x
