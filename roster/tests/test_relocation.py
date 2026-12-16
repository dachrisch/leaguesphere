"""R2/R3: the management surface lives at ``/roster/…``; the old paths are gone.

R2 moved every management page to ``/roster/…`` and left 302 redirects for the
old ``/passcheck/…`` paths during the alpha. Phase C removed those redirects
(owner decision 2026-12-13), so the old paths are a plain 404 and nothing depends
on passcheck having roster tables.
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
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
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

        self.staff = UserFactory(username="relocation-staff", is_staff=True)
        self.client.force_login(self.staff)

    def roster_url(self, **kwargs):
        return f"/roster/team/{self.team.pk}/list/"


class TestRosterPageLivesAtRoster(RosterManagementFixture):
    # query-assertion-exempt: the base page render depends on the nav league-list cache
    def test_the_roster_page_renders_the_roster_tables(self):
        response = self.client.get(self.roster_url())
        assert response.status_code == 200
        assert "Rita" in response.content.decode()

    # query-assertion-exempt: the base page render depends on the nav league-list cache
    def test_the_season_scoped_page_renders(self):
        response = self.client.get(
            f"/roster/team/{self.team.pk}/list/season/{self.season.pk}/"
        )
        assert response.status_code == 200
        assert "Rita" in response.content.decode()

    def test_the_legacy_year_url_redirects_to_the_season(self):
        # A redirect renders nothing: the read gate's rollout lookup, the team
        # and the two season lookups (year slug, current-season fallback) are
        # the query work. Pin the DB-guard and maintenance caches first - they
        # are process-global, so without this the count is 6 in isolation but 4
        # when a neighbour has warmed them.
        pin_request_path_caches()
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


class TestOldPasscheckPathsAreGone(RosterManagementFixture):
    def old_paths(self):
        team, season, entry = self.team.pk, self.season.pk, self.entry.pk
        return [
            f"/passcheck/team/{team}/list/",
            f"/passcheck/team/{team}/list/2026/",
            f"/passcheck/team/{team}/list/season/{season}/",
            f"/passcheck/team/{team}/season/{season}/carryover/",
            "/passcheck/player/create/",
            f"/passcheck/player/{entry}/update/",
            f"/passcheck/player/{entry}/delete/",
            f"/passcheck/player/{entry}/leave/",
            f"/passcheck/player/{entry}/reactivate/",
            f"/passcheck/player/{entry}/history/",
            f"/passcheck/player/{entry}/transfer/",
            f"/passcheck/player/{entry}/games/list/",
            f"/passcheck/player/{entry}/games/list/2026/",
            "/passcheck/transfer/list/",
        ]

    # query-assertion-exempt: the 404 page render depends on the nav league-list cache
    def test_every_old_management_path_is_a_404(self):
        for path in self.old_paths():
            response = self.client.get(path)
            assert (
                response.status_code == 404
            ), f"{path} answered {response.status_code}"

    # query-assertion-exempt: a 404 renders the base page (see above)
    def test_a_season_parameter_is_not_a_fallback(self):
        # Phase C removed `?season=`: the old URL does not resolve even with it.
        response = self.client.get(
            f"/passcheck/player/{self.entry.pk}/update/?season={self.season.pk}"
        )
        assert response.status_code == 404


class TestPasscheckKeepsItsOwnSurface(RosterManagementFixture):
    # query-assertion-exempt: the base page render depends on the nav league-list cache
    def test_the_passcheck_home_page_still_renders(self):
        response = self.client.get("/passcheck/")
        assert response.status_code == 200

    # query-assertion-exempt: the base page render depends on the nav league-list cache
    def test_the_passcheck_team_picker_still_renders(self):
        response = self.client.get("/passcheck/team/all/list/")
        assert response.status_code == 200
