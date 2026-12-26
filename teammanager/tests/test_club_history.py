"""Club history page (#3252): staff/Liga-Admin access, diff rendering and queries."""

from http import HTTPStatus

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from gamedays.models import ClubHistoryEntry
from gamedays.service.club_history_service import ClubHistoryService
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from league_manager.help.loader import render_topic
from league_manager.help.registry import get_topic
from teammanager.club_history import history_changes


def history_url(club):
    return reverse("club-history", kwargs={"slug": club.slug})


def club_url(club):
    return reverse("club-detail", kwargs={"slug": club.slug})


class ClubHistoryAccessTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.club = ClubFactory(name="Augsburg Centurions")
        cls.league = LeagueFactory(name="History Liga")
        cls.season = SeasonFactory(name="2030")
        cls.team = TeamFactory(
            name="AC Herren",
            description="Augsburg Centurions Herren",
            club=cls.club,
        )
        SeasonLeagueTeamFactory(season=cls.season, league=cls.league, teams=[cls.team])
        cls.staff_actor = User.objects.create_user("history-editor", is_staff=True)
        cls.staff = User.objects.create_user("history-viewer", is_staff=True)
        cls.regular = User.objects.create_user("history-regular")
        cls.league_admin = User.objects.create_user("history-league-admin")
        Grant.objects.grant(
            cls.league_admin, preset="LEAGUE_ADMIN", league=cls.league, by=SYSTEM
        )
        cls.other_admin = User.objects.create_user("history-other-admin")
        cls.other_league = LeagueFactory(name="Other Liga")
        cls.other_club = ClubFactory(name="Other Club")
        other_team = TeamFactory(
            name="OC Herren",
            description="Other Club Herren",
            club=cls.other_club,
        )
        SeasonLeagueTeamFactory(
            season=cls.season, league=cls.other_league, teams=[other_team]
        )
        Grant.objects.grant(
            cls.other_admin, preset="LEAGUE_ADMIN", league=cls.other_league, by=SYSTEM
        )
        cls.club_manager = User.objects.create_user("history-club-manager")
        Grant.objects.grant(
            cls.club_manager,
            preset="CLUB_MANAGER",
            club=cls.club,
            by=SYSTEM,
        )
        cls.other_club_manager = User.objects.create_user("history-other-club-manager")
        Grant.objects.grant(
            cls.other_club_manager,
            preset="CLUB_MANAGER",
            club=cls.other_club,
            by=SYSTEM,
        )

    def setUp(self):
        pin_request_path_caches()
        self.entry = ClubHistoryService.record(
            actor=self.staff_actor,
            action="updated",
            club=self.club,
            changes={"name": {"old": "Alter Name", "new": "Augsburg Centurions"}},
            note="Namenskorrektur",
        )

    # query-assertion-exempt: access refusal; the page query budget is pinned in ClubHistoryQueryTest
    def test_anonymous_is_sent_to_login_and_sees_no_actor(self):
        response = self.client.get(history_url(self.club))

        assert response.status_code == HTTPStatus.FOUND
        assert response["Location"].startswith(reverse("login"))
        assert b"history-editor" not in response.content

    # query-assertion-exempt: access refusal; the page query budget is pinned in ClubHistoryQueryTest
    def test_regular_user_is_forbidden_and_sees_no_actor(self):
        self.client.force_login(self.regular)

        response = self.client.get(history_url(self.club))

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert b"history-editor" not in response.content

    # query-assertion-exempt: rendered content; the page query budget is pinned in ClubHistoryQueryTest
    def test_staff_renders_the_history_diff_and_note(self):
        self.client.force_login(self.staff)

        response = self.client.get(history_url(self.club))

        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "history-editor" in content
        assert "Bearbeitet" in content
        assert "Name: Alter Name → Augsburg Centurions" in content
        assert "Namenskorrektur" in content
        assert len(response.context["entries"]) == 1

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: authorization rule; the page query budget is pinned in ClubHistoryQueryTest
    def test_a_league_admin_with_the_area_on_may_read_club_history(self):
        set_rollout(league=self.league, area="gamedays", mode="on")
        self.client.force_login(self.league_admin)

        response = self.client.get(history_url(self.club))

        assert response.status_code == HTTPStatus.OK
        assert "history-editor" in response.content.decode()

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: authorization rule; the page query budget is pinned in ClubHistoryQueryTest
    def test_a_league_admin_of_another_league_is_forbidden(self):
        set_rollout(league=self.league, area="gamedays", mode="on")
        self.client.force_login(self.other_admin)

        response = self.client.get(history_url(self.club))

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert b"history-editor" not in response.content

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: authorization rule; the page query budget is pinned in ClubHistoryQueryTest
    def test_the_clubs_club_manager_with_the_area_on_may_read_history(self):
        set_rollout(league=self.league, area="gamedays", mode="on")
        self.client.force_login(self.club_manager)

        response = self.client.get(history_url(self.club))

        assert response.status_code == HTTPStatus.OK
        assert "history-editor" in response.content.decode()

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: authorization rule; the page query budget is pinned in ClubHistoryQueryTest
    def test_another_clubs_manager_is_forbidden_and_sees_no_actor(self):
        set_rollout(league=self.league, area="gamedays", mode="on")
        self.client.force_login(self.other_club_manager)

        response = self.client.get(history_url(self.club))

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert b"history-editor" not in response.content

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: authorization rule with active-league session
    def test_club_manager_history_ignores_another_active_league(self):
        set_rollout(league=self.league, area="gamedays", mode="on")
        self.client.force_login(self.club_manager)
        session = self.client.session
        session["active_league"] = self.other_league.pk
        session.save()

        response = self.client.get(history_url(self.club))

        assert response.status_code == HTTPStatus.OK
        assert "history-editor" in response.content.decode()
        detail = self.client.get(club_url(self.club)).content.decode()
        assert history_url(self.club) in detail

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: conditional link content; the page query budget is pinned in club-detail tests
    def test_club_detail_links_history_for_its_club_manager_only(self):
        set_rollout(league=self.league, area="gamedays", mode="on")
        set_rollout(league=self.other_league, area="gamedays", mode="on")
        self.client.force_login(self.club_manager)
        assert (
            history_url(self.club)
            in self.client.get(club_url(self.club)).content.decode()
        )

        self.client.force_login(self.other_club_manager)
        other_url = reverse("club-detail", kwargs={"slug": self.other_club.slug})
        assert (
            history_url(self.other_club) in self.client.get(other_url).content.decode()
        )
        assert (
            history_url(self.club)
            not in self.client.get(club_url(self.club)).content.decode()
        )

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: rollout legacy answer; the page query budget is pinned in ClubHistoryQueryTest
    def test_a_staff_user_remains_legacy_only_while_the_area_is_off(self):
        set_rollout(league=self.league, area="gamedays", mode="off")
        self.client.force_login(self.staff)

        response = self.client.get(history_url(self.club))

        assert response.status_code == HTTPStatus.OK

    # query-assertion-exempt: 404 rule; the page query budget is pinned in ClubHistoryQueryTest
    def test_unknown_club_is_404_for_a_staff_user(self):
        self.client.force_login(self.staff)

        response = self.client.get(
            reverse("club-history", kwargs={"slug": "does-not-exist"})
        )

        assert response.status_code == HTTPStatus.NOT_FOUND

    # query-assertion-exempt: conditional link content; the page query budget is pinned in club-detail tests
    def test_club_detail_links_history_only_for_people_who_may_read_it(self):
        self.client.get(club_url(self.club))  # warm the process-wide caches
        anonymous = self.client.get(club_url(self.club)).content.decode()
        assert history_url(self.club) not in anonymous
        assert "history-editor" not in anonymous

        self.client.force_login(self.regular)
        regular = self.client.get(club_url(self.club)).content.decode()
        assert history_url(self.club) not in regular
        assert "history-editor" not in regular

        self.client.force_login(self.staff)
        staff = self.client.get(club_url(self.club)).content.decode()
        assert history_url(self.club) in staff
        assert "history-editor" not in staff

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: conditional link content; the page query budget is pinned in club-detail tests
    def test_club_detail_links_history_for_a_league_admin_with_the_area_on(self):
        set_rollout(league=self.league, area="gamedays", mode="on")
        self.client.force_login(self.league_admin)

        content = self.client.get(club_url(self.club)).content.decode()

        assert history_url(self.club) in content

    def test_staff_club_page_query_budget_stays_flat(self):
        self.client.force_login(self.staff)
        self.client.get(club_url(self.club))  # warm the process-wide caches
        # 9 public queries + session + user + rollout rows for the link decision.
        with self.assertNumQueries(16):
            response = self.client.get(club_url(self.club))
        assert response.status_code == HTTPStatus.OK
        assert history_url(self.club) in response.content.decode()

    # query-assertion-exempt: empty-state content; the page query budget is pinned in ClubHistoryQueryTest
    def test_empty_history_renders_its_empty_state(self):
        club = ClubFactory(name="Frischer Verein")
        self.client.force_login(self.staff)

        response = self.client.get(history_url(club))

        assert response.status_code == HTTPStatus.OK
        assert "Noch kein Verlauf vorhanden." in response.content.decode()
        assert response.context["entries"] == []

    # query-assertion-exempt: null-actor rendering; the page query budget is pinned in ClubHistoryQueryTest
    def test_null_actor_is_rendered_without_a_username(self):
        club = ClubFactory(name="Anonymer Verlauf")
        ClubHistoryService.record(actor=None, action="created", club=club)
        self.client.force_login(self.staff)

        response = self.client.get(history_url(club))

        assert "Unbekannt" in response.content.decode()

    # query-assertion-exempt: pure diff-rendering helper; the page query budget is pinned in ClubHistoryQueryTest
    def test_changes_display_renders_a_subject_with_its_id_and_name(self):
        entry = ClubHistoryEntry(changes={"referee": {"id": 17, "name": "Anna Alpha"}})

        assert history_changes(entry) == [("Schiedsrichter", "", "Anna Alpha (#17)")]

    # query-assertion-exempt: pure diff-rendering helper; the page query budget is pinned in ClubHistoryQueryTest
    def test_changes_display_handles_scalar_payloads_and_unknown_fields(self):
        entry = ClubHistoryEntry(
            changes={
                "name": {"old": "Alt", "new": "Neu"},
                "custom": "Wert",
                "referee": {"old": "A", "new": "B"},
            }
        )

        rows = history_changes(entry)

        assert ("Name", "Alt", "Neu") in rows
        assert ("custom", "", "Wert") in rows
        assert ("Schiedsrichter", "A", "B") in rows

    # query-assertion-exempt: template rendering; the page query budget is pinned in ClubHistoryQueryTest
    def test_missing_change_values_render_empty_instead_of_none(self):
        ClubHistoryService.record(
            self.staff,
            "updated",
            self.club,
            changes={
                "name": {"new": "Nur neuer Wert"},
                "city": {"old": "Altstadt"},
            },
        )
        self.client.force_login(self.staff)

        content = self.client.get(history_url(self.club)).content.decode()

        assert "Name:  → Nur neuer Wert" in content
        assert "Ort: Altstadt → " in content
        assert "None" not in content

    # query-assertion-exempt: localized template rendering; the page query budget is pinned in ClubHistoryQueryTest
    def test_history_page_renders_english_labels(self):
        self.client.force_login(self.staff)
        content = self.client.get(
            history_url(self.club), HTTP_ACCEPT_LANGUAGE="en"
        ).content.decode()

        assert "History" in content
        assert "Augsburg Centurions" in content
        assert "Updated" in content
        assert "Name: Alter Name → Augsburg Centurions" in content
        assert "Changes" in content


class ClubHistoryQueryTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.club = ClubFactory(name="Queries FC")
        cls.staff = User.objects.create_user("query-staff", is_staff=True)
        cls.other_actors = [
            User.objects.create_user(f"query-actor-{index}", is_staff=True)
            for index in range(4)
        ]
        ClubHistoryService.record(cls.staff, "created", cls.club)

    def setUp(self):
        pin_request_path_caches()

    def login(self):
        self.client.force_login(self.staff)
        pin_request_path_caches()

    def test_query_count_does_not_grow_with_entries_or_actors(self):
        self.login()
        self.client.get(history_url(self.club))  # warm the process-wide caches
        with self.assertNumQueries(7):
            first = self.client.get(history_url(self.club))
        assert len(first.context["entries"]) == 1

        for actor in self.other_actors:
            ClubHistoryService.record(actor, "updated", self.club)

        self.login()
        self.client.get(history_url(self.club))  # warm the process-wide caches
        with self.assertNumQueries(7):
            later = self.client.get(history_url(self.club))
        assert len(later.context["entries"]) == 5

    def test_history_is_paginated(self):
        for index in range(50):
            ClubHistoryService.record(
                self.other_actors[index % len(self.other_actors)],
                "updated",
                self.club,
                changes={"name": {"old": str(index), "new": str(index + 1)}},
            )
        self.login()
        self.client.get(history_url(self.club))  # warm the process-wide caches

        with self.assertNumQueries(7):
            first = self.client.get(history_url(self.club))
        with self.assertNumQueries(7):
            second = self.client.get(history_url(self.club), {"page": 2})
        with self.assertNumQueries(7):
            clamped = self.client.get(history_url(self.club), {"page": 999})

        assert first.context["page_obj"].number == 1
        assert len(first.context["entries"]) == 50
        assert first.context["page_obj"].has_next()
        assert second.context["page_obj"].number == 2
        assert len(second.context["entries"]) == 1
        assert clamped.context["page_obj"].number == 2
        assert "Weiter" in first.content.decode()
        assert "Zurück" in second.content.decode()


class ClubHistoryHelpTest(TestCase):
    # query-assertion-exempt: help content test; the help page's query budget is not the subject here
    def test_clubs_help_topic_mentions_the_staff_only_history(self):
        html = render_topic(get_topic("clubs"), "de")
        assert "history/" in html
        assert "Staff" in html or "staff" in html
