"""The team navigation links to the club, its teams and the team's gamedays."""

from types import SimpleNamespace

from django.template import Context, Template
from django.test import TestCase
from django.urls import reverse

from gamedays.tests.setup_factories.factories import ClubFactory, TeamFactory
from roster.constants import (
    ROSTER_TEAM_GAMEDAYS,
    ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
)


class TestTeamNavigation(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.club = ClubFactory(name="Testverein")
        cls.team = TeamFactory(
            name="Testverein 1",
            description="Testverein 1",
            club=cls.club,
        )
        cls.other = TeamFactory(
            name="Testverein 2",
            description="Testverein 2",
            club=cls.club,
        )

    def render_nav(self, team_id):
        return Template("{% load team_navigation %}{% team_navigation %}").render(
            Context({"team_id": team_id})
        )

    def test_the_spieltage_item_links_to_the_team_gamedays(self):
        with self.assertNumQueries(1):
            html = self.render_nav(self.team.pk)

        assert "Spieltage" in html
        assert reverse(ROSTER_TEAM_GAMEDAYS, kwargs={"pk": self.team.pk}) in html

    def test_navigation_shows_the_club_and_its_teams(self):
        with self.assertNumQueries(1):
            html = self.render_nav(self.team.pk)

        assert "Vereins-Navigation" in html
        assert "td-clubnav" in html
        assert "bi-house-door" in html
        assert self.club.name in html
        assert reverse("club-detail", kwargs={"slug": self.club.slug}) in html
        assert "Teams" in html
        assert f"/club/{self.club.slug}/team/{self.team.pk}/list/" in html
        assert f"/club/{self.club.slug}/team/{self.other.pk}/list/" in html
        assert (
            reverse("view-officials-list-for-team", kwargs={"pk": self.team.pk}) in html
        )
        assert "Offizielle" in html
        assert "Testverein 1" in html
        assert "Testverein 2" in html

    def test_club_navigation_hides_dummy_location_teams(self):
        TeamFactory(
            name="Testverein Dummy",
            description="Testverein Dummy",
            location="dummy",
            club=self.club,
        )
        template = Template("{% load team_navigation %}{% team_navigation club=club %}")
        with self.assertNumQueries(1):
            html = template.render(Context({"club": self.club}))
        assert "Testverein Dummy" not in html
        assert "Testverein 1" in html
        assert "Testverein 2" in html
        assert "Offizielle" in html

    def test_a_team_without_a_club_has_no_club_dropdown(self):
        team = TeamFactory(name="Clublos", description="Clublos", is_sg=True)
        assert team.club_id is None

        with self.assertNumQueries(1):
            html = self.render_nav(team.pk)

        assert "Vereins-Navigation" in html
        assert "Teams" not in html

    def test_club_page_navigation_renders_without_a_team_query(self):
        template = Template(
            "{% load team_navigation %}"
            "{% team_navigation club=club club_teams=club_teams %}"
        )
        with self.assertNumQueries(0):
            html = template.render(
                Context(
                    {
                        "club": self.club,
                        "club_teams": [self.team, self.other],
                    }
                )
            )

        assert "Vereins-Navigation" in html
        assert self.club.name in html
        assert reverse("club-detail", kwargs={"slug": self.club.slug}) in html
        assert f"/club/{self.club.slug}/team/{self.team.pk}/list/" in html
        assert f"/club/{self.club.slug}/team/{self.other.pk}/list/" in html
        assert reverse("club-season-games", kwargs={"slug": self.club.slug}) in html
        assert (
            reverse("view-officials-list-for-team", kwargs={"pk": self.team.pk}) in html
        )
        assert (
            reverse("view-officials-list-for-team", kwargs={"pk": self.other.pk})
            in html
        )
        assert "Offizielle" in html

    def test_empty_context_and_unknown_team_render_nothing(self):
        template = Template("{% load team_navigation %}{% team_navigation %}")
        with self.assertNumQueries(0):
            assert template.render(Context({})).strip() == ""
        with self.assertNumQueries(1):
            assert self.render_nav(999999).strip() == ""

    def test_club_navigation_without_preloaded_teams_loads_them(self):
        template = Template("{% load team_navigation %}{% team_navigation club=club %}")
        with self.assertNumQueries(1):
            html = template.render(Context({"club": self.club}))

        assert "Testverein 1" in html
        assert "Testverein 2" in html

    def test_season_context_links_the_season_specific_gamedays(self):
        template = Template("{% load team_navigation %}{% team_navigation %}")
        with self.assertNumQueries(1):
            html = template.render(
                Context(
                    {
                        "team_id": self.team.pk,
                        "season": SimpleNamespace(pk=42),
                    }
                )
            )
        assert (
            reverse(
                ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
                kwargs={"pk": self.team.pk, "season_id": 42},
            )
            in html
        )
