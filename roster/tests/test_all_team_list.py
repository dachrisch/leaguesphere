"""The roster team picker redesigned as one card per club."""

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from gamedays.models import Club
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.constants import ROSTER_LIST_FOR_ALL_TEAMS


class TestRosterAllTeamList(TestCase):
    def setUp(self):
        cache.clear()
        pin_request_path_caches()

    def tearDown(self):
        cache.clear()

    # query-assertion-exempt: rendered card content; directory query flatness pinned in test_team_repository_service
    def test_cards_group_teams_by_non_dummy_club_with_display_names_and_leagues(
        self,
    ):
        league = LeagueFactory(name="Kreisliga", slug="kreisliga")
        season = SeasonFactory(name="2031")
        season.slug = "2031"
        season.save()
        club = ClubFactory(name="Adler Verein")
        team = TeamFactory(
            name="Adler Herren",
            description="Adler Herren Team",
            display_name="Adler Herren Anzeige",
            club=club,
        )
        fallback_team = TeamFactory(
            name="Adler Damen",
            description="Adler Damen Team",
            club=club,
        )
        SeasonLeagueTeamFactory(
            season=season,
            league=league,
            teams=[team, fallback_team],
        )
        dummy_club = Club.objects.create(name="dummy", slug="dummy")
        TeamFactory(
            name="Dummy Team",
            description="Dummy Team",
            location="dummy",
            club=dummy_club,
        )

        response = self.client.get(reverse(ROSTER_LIST_FOR_ALL_TEAMS))

        assert response.status_code == 200
        template_names = [t.name for t in response.templates if t.name is not None]
        assert "team/all_teams_list.html" in template_names
        content = response.content.decode()
        assert 'id="team-search"' in content
        assert "officials/js/all_teams_search.js" in content
        assert "club-card" in content
        club_link = reverse("club-detail", kwargs={"slug": club.slug})
        assert (
            f'<a class="text-reset text-decoration-none d-block"\n'
            f'                               href="{club_link}">Adler Verein</a>'
            in content
        )
        assert (
            'class="list-group-item team-card d-flex flex-wrap align-items-center gap-2"'
            in content
        )
        assert "Adler Herren Anzeige" in content
        assert "Adler Damen Team" in content
        assert "Kreisliga" in content
        assert f"/club/{club.slug}/team/{team.pk}/list/" in content
        assert f"/club/{club.slug}/team/{fallback_team.pk}/list/" in content
        assert "Dummy Team" not in content
        assert ">dummy</div>" not in content
