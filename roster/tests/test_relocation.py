"""R2: the management surface lives at ``/roster/…`` and reads roster's tables.

These are the relocation's acceptance tests: the new paths render from the roster
tables, and the old ``/passcheck/…`` management paths redirect to them.
"""

from datetime import date

from django.test import TestCase

from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    LeagueFactory,
    PersonFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
    UserFactory,
)
from passcheck.models import Player as FrozenPlayer
from passcheck.models import Playerlist as FrozenPlayerlist
from roster.models import Player, Playerlist


class RosterManagementFixture(TestCase):
    def setUp(self):
        self.league = LeagueFactory(name="Relocation League")
        self.season = SeasonFactory(name="Saison 2026")
        self.team = TeamFactory(name="Relocation team", description="Relocation team")
        SeasonLeagueTeamFactory(
            season=self.season, league=self.league, teams=[self.team]
        )
        self.gameday = GamedayFactory(season=self.season, league=self.league)

        person = PersonFactory(first_name="Rita", last_name="Roster")
        self.player = Player.objects.create(person=person, pass_number="1000042")
        self.entry = Playerlist.objects.create(
            team=self.team,
            player=self.player,
            jersey_number=42,
            season=self.season,
            joined_on=date(2025, 1, 1),
        )

        # Only in passcheck's frozen tables: it must never reach the new page.
        frozen_person = PersonFactory(first_name="Frozen", last_name="Onlyfrozen")
        frozen_player = FrozenPlayer.objects.create(
            person=frozen_person, pass_number="1000043"
        )
        FrozenPlayerlist.objects.create(
            team=self.team, player=frozen_player, jersey_number=7
        )

        self.staff = UserFactory(username="relocation-staff", is_staff=True)
        self.client.force_login(self.staff)

    def roster_url(self, **kwargs):
        return f"/roster/team/{self.team.pk}/list/"


class TestRosterPageLivesAtRoster(RosterManagementFixture):
    # query-assertion-exempt: the base page render depends on the nav league-list cache
    def test_the_roster_page_renders_the_roster_tables(self):
        response = self.client.get(self.roster_url())
        assert response.status_code == 200
        content = response.content.decode()
        assert "Rita" in content
        assert "Onlyfrozen" not in content

    # query-assertion-exempt: the base page render depends on the nav league-list cache
    def test_the_season_scoped_page_renders(self):
        response = self.client.get(
            f"/roster/team/{self.team.pk}/list/season/{self.season.pk}/"
        )
        assert response.status_code == 200
        assert "Rita" in response.content.decode()

    def test_the_legacy_year_url_redirects_to_the_season(self):
        # A redirect renders nothing; the maintenance guard and the read gate's
        # rollout lookup are the only query work.
        with self.assertNumQueries(4):
            response = self.client.get(f"/roster/team/{self.team.pk}/list/2026/")
        assert response.status_code == 302
        assert response.url == (
            f"/roster/team/{self.team.pk}/list/season/{self.season.pk}/"
        )

    # query-assertion-exempt: the 404 page render depends on the nav league-list cache
    def test_an_unknown_team_is_a_404(self):
        response = self.client.get("/roster/team/999999/list/")
        assert response.status_code == 404


class TestOldPasscheckManagementPathsRedirect(RosterManagementFixture):
    def assert_redirects(self, old, new):
        response = self.client.get(old)
        assert response.status_code in (
            301,
            302,
        ), f"{old} answered {response.status_code}"
        assert response.url == new, f"{old} redirected to {response.url}"

    def test_the_roster_page(self):
        self.assert_redirects(
            f"/passcheck/team/{self.team.pk}/list/",
            f"/roster/team/{self.team.pk}/list/",
        )

    def test_the_legacy_year_page(self):
        self.assert_redirects(
            f"/passcheck/team/{self.team.pk}/list/2026/",
            f"/roster/team/{self.team.pk}/list/2026/",
        )

    def test_the_season_page(self):
        self.assert_redirects(
            f"/passcheck/team/{self.team.pk}/list/season/{self.season.pk}/",
            f"/roster/team/{self.team.pk}/list/season/{self.season.pk}/",
        )

    def test_the_carryover_page(self):
        self.assert_redirects(
            f"/passcheck/team/{self.team.pk}/season/{self.season.pk}/carryover/",
            f"/roster/team/{self.team.pk}/season/{self.season.pk}/carryover/",
        )

    def test_the_player_create_page(self):
        self.assert_redirects("/passcheck/player/create/", "/roster/player/create/")

    def test_the_player_update_page(self):
        self.assert_redirects(
            f"/passcheck/player/{self.entry.pk}/update/",
            f"/roster/player/{self.entry.pk}/update/",
        )

    def test_the_player_update_page_keeps_its_season_parameter(self):
        # A redirect renders nothing: only the maintenance guard queries.
        # The redirect runs before anything reads the session or the roster.
        with self.assertNumQueries(0):
            response = self.client.get(
                f"/passcheck/player/{self.entry.pk}/update/?season={self.season.pk}"
            )
        assert response.url == (
            f"/roster/player/{self.entry.pk}/update/?season={self.season.pk}"
        )

    def test_the_player_leave_page(self):
        self.assert_redirects(
            f"/passcheck/player/{self.entry.pk}/leave/",
            f"/roster/player/{self.entry.pk}/leave/",
        )

    def test_the_player_history_page(self):
        self.assert_redirects(
            f"/passcheck/player/{self.entry.pk}/history/",
            f"/roster/player/{self.entry.pk}/history/",
        )

    def test_the_player_games_page(self):
        self.assert_redirects(
            f"/passcheck/player/{self.entry.pk}/games/list/",
            f"/roster/player/{self.entry.pk}/games/list/",
        )

    def test_the_transfer_list_page(self):
        self.assert_redirects("/passcheck/transfer/list/", "/roster/transfer/list/")

    def test_the_player_transfer_page(self):
        self.assert_redirects(
            f"/passcheck/player/{self.entry.pk}/transfer/",
            f"/roster/player/{self.entry.pk}/transfer/",
        )

    def test_the_player_delete_page(self):
        self.assert_redirects(
            f"/passcheck/player/{self.entry.pk}/delete/",
            f"/roster/player/{self.entry.pk}/delete/",
        )


class TestPasscheckKeepsItsOwnSurface(RosterManagementFixture):
    # query-assertion-exempt: the base page render depends on the nav league-list cache
    def test_the_passcheck_home_page_still_renders(self):
        response = self.client.get("/passcheck/")
        assert response.status_code == 200

    # query-assertion-exempt: the base page render depends on the nav league-list cache
    def test_the_passcheck_team_picker_still_renders(self):
        response = self.client.get("/passcheck/team/all/list/")
        assert response.status_code == 200
