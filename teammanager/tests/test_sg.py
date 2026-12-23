"""Spielgemeinschaft (SG) visibility and referee management on club pages (#3243)."""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from gamedays.models import ClubHistoryEntry
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.models import Official
from officials.service.club_referees import (
    team_is_allowed_destination,
    reassign_club_referee,
)


def club_url(club):
    return reverse("club-detail", kwargs={"slug": club.slug})


class TestSGClubDetail(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.league = LeagueFactory(name="SG Club League")
        cls.season = SeasonFactory(name="2031")
        cls.club_a = ClubFactory(name="SG Club A")
        cls.club_b = ClubFactory(name="SG Club B")
        cls.club_c = ClubFactory(name="SG Club C")
        cls.team_a = TeamFactory(
            name="SG Club Team A",
            description="SG Club Team A",
            club=cls.club_a,
            category="adults",
        )
        cls.team_b = TeamFactory(
            name="SG Club Team B",
            description="SG Club Team B",
            club=cls.club_b,
            category="adults",
        )
        cls.sg = TeamFactory(
            name="SG Club Shared",
            description="SG Club Shared",
            is_sg=True,
            category="women",
        )
        cls.sg.sg_clubs.add(cls.club_a, cls.club_b)
        SeasonLeagueTeamFactory(
            season=cls.season,
            league=cls.league,
            teams=[cls.team_a, cls.team_b, cls.sg],
        )
        Official.objects.create(
            first_name="Anna", last_name="Alpha", team=cls.sg, external_id="9001"
        )
        cls.manager_a = User.objects.create_user("sg-club-manager-a")
        Grant.objects.grant(
            cls.manager_a, preset="CLUB_MANAGER", club=cls.club_a, by=SYSTEM
        )
        cls.manager_b = User.objects.create_user("sg-club-manager-b")
        Grant.objects.grant(
            cls.manager_b, preset="CLUB_MANAGER", club=cls.club_b, by=SYSTEM
        )
        cls.other_manager = User.objects.create_user("sg-club-manager-c")
        Grant.objects.grant(
            cls.other_manager, preset="CLUB_MANAGER", club=cls.club_c, by=SYSTEM
        )

    def test_sg_appears_on_every_member_club_with_marker_members_and_roster_link(self):
        for club in (self.club_a, self.club_b):
            self.client.get(club_url(club))  # warm the process-wide caches
            with self.assertNumQueries(12):
                response = self.client.get(club_url(club))
            content = response.content.decode()
            assert response.status_code == 200
            entry = next(
                entry
                for entry in response.context["team_entries"]
                if entry.team.pk == self.sg.pk
            )
            assert entry.is_sg is True
            assert entry.member_clubs == ("SG Club A", "SG Club B")
            assert entry.team.pk in [
                team.pk for team in response.context["destination_teams"]
            ]
            assert (
                reverse(
                    "roster-list-for-season",
                    kwargs={"pk": self.sg.pk, "season_id": self.season.pk},
                )
                in content
            )
            assert "SG Club Shared" in content
            assert ">SG<" in content
            assert "SG Club A" in content and "SG Club B" in content

        response = self.client.get(club_url(self.club_c))
        assert self.sg.pk not in [
            entry.team.pk for entry in response.context["team_entries"]
        ]
        response = self.client.get(club_url(self.club_a))
        assert response.context["metrics"]["referees"] == 0
        assert response.context["can_view_referees"] is False
        assert response.context["referee_groups"] == []
        assert "Alpha, Anna" not in response.content.decode()
        assert "A****" not in response.content.decode()

    def test_more_sg_teams_and_members_keep_the_club_page_query_count_flat(self):
        extra = TeamFactory(
            name="SG Club Extra",
            description="SG Club Extra",
            is_sg=True,
            category="youth",
        )
        extra.sg_clubs.add(self.club_a, self.club_b)
        self.client.get(club_url(self.club_a))  # warm process-wide caches
        with self.assertNumQueries(12):
            response = self.client.get(club_url(self.club_a))
        assert {entry.team.pk for entry in response.context["team_entries"]} >= {
            self.sg.pk,
            extra.pk,
        }
        assert extra.is_sg is True

    # query-assertion-exempt: masking outcome per actor; the public page budget is pinned in the SG club-detail test
    def test_sg_referees_are_unmasked_for_member_club_manager_only_when_on(self):
        set_rollout(league="all", area="officials", mode="on")
        self.client.force_login(self.manager_a)
        pin_request_path_caches()
        content = self.client.get(club_url(self.club_a)).content.decode()
        assert "Alpha, Anna" in content

        self.client.force_login(self.manager_b)
        pin_request_path_caches()
        content = self.client.get(club_url(self.club_b)).content.decode()
        assert "Alpha, Anna" in content

        self.client.force_login(self.other_manager)
        pin_request_path_caches()
        content = self.client.get(club_url(self.club_c)).content.decode()
        assert "SG Club Shared" not in content
        assert "Alpha, Anna" not in content


class TestSGRefereeReassign(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.league = LeagueFactory(name="SG Reassign League")
        cls.season = SeasonFactory(name="2032")
        cls.club_a = ClubFactory(name="Reassign Club A")
        cls.club_b = ClubFactory(name="Reassign Club B")
        cls.club_c = ClubFactory(name="Reassign Club C")
        cls.team_a = TeamFactory(
            name="Reassign Team A", description="Reassign Team A", club=cls.club_a
        )
        cls.team_b = TeamFactory(
            name="Reassign Team B", description="Reassign Team B", club=cls.club_b
        )
        cls.sg = TeamFactory(name="Reassign SG", description="Reassign SG", is_sg=True)
        cls.sg.sg_clubs.add(cls.club_a, cls.club_b)
        SeasonLeagueTeamFactory(
            season=cls.season,
            league=cls.league,
            teams=[cls.team_a, cls.team_b, cls.sg],
        )
        cls.official = Official.objects.create(
            first_name="Rita", last_name="Ref", team=cls.team_a
        )
        cls.official_on_sg = Official.objects.create(
            first_name="Sven", last_name="SGRef", team=cls.sg
        )
        cls.manager_a = User.objects.create_user("sg-reassign-a")
        Grant.objects.grant(
            cls.manager_a, preset="CLUB_MANAGER", club=cls.club_a, by=SYSTEM
        )
        cls.manager_b = User.objects.create_user("sg-reassign-b")
        Grant.objects.grant(
            cls.manager_b, preset="CLUB_MANAGER", club=cls.club_b, by=SYSTEM
        )
        cls.other_manager = User.objects.create_user("sg-reassign-c")
        Grant.objects.grant(
            cls.other_manager, preset="CLUB_MANAGER", club=cls.club_c, by=SYSTEM
        )

    def setUp(self):
        pin_request_path_caches()
        set_rollout(league="all", area="gamedays", mode="on")

    def post(self, user, official, team, club=None):
        self.client.force_login(user)
        pin_request_path_caches()
        return self.client.post(
            reverse(
                "club-referee-reassign",
                kwargs={"slug": (club or self.club_a).slug},
            ),
            {"official_id": official.pk, "team_id": team.pk},
        )

    # query-assertion-exempt: referee reassignment outcome; write query cost is pinned in test_club_referee_reassign
    def test_member_club_manager_can_move_a_referee_into_and_out_of_the_sg(self):
        response = self.post(self.manager_a, self.official, self.sg)
        assert response.status_code == 302
        self.official.refresh_from_db()
        assert self.official.team_id == self.sg.pk

        # A manager of the other member club can move an SG referee back to a
        # team of that club (the SG belongs to both clubs).
        response = self.post(
            self.manager_b, self.official_on_sg, self.team_b, self.club_b
        )
        assert response.status_code == 302
        self.official_on_sg.refresh_from_db()
        assert self.official_on_sg.team_id == self.team_b.pk

    # query-assertion-exempt: refusal outcome; the refusal leaves the row unchanged
    def test_non_member_club_manager_cannot_manage_the_sg_referee(self):
        response = self.post(
            self.other_manager, self.official_on_sg, self.team_a, self.club_c
        )
        assert response.status_code == 403
        self.official_on_sg.refresh_from_db()
        assert self.official_on_sg.team_id == self.sg.pk

    # query-assertion-exempt: ownership predicate truth table; query cost is pinned in the service tests
    def test_team_is_allowed_destination_includes_sg_member_clubs_only(self):
        assert team_is_allowed_destination(self.sg, self.club_a) is True
        assert team_is_allowed_destination(self.sg, self.club_b) is True
        assert team_is_allowed_destination(self.sg, self.club_c) is False
        assert team_is_allowed_destination(self.team_a, self.club_a) is True
        assert team_is_allowed_destination(None, self.club_a) is False

    # query-assertion-exempt: help markdown rendering only; no database access
    def test_sg_help_topic_documents_sg_in_german_and_english(self):
        from league_manager.help.loader import render_topic
        from league_manager.help.registry import get_topic

        for lang, needle in (("de", "Spielgemeinschaft"), ("en", "Spielgemeinschaft")):
            html = render_topic(get_topic("clubs"), lang)
            assert needle in html
            assert "SG" in html
