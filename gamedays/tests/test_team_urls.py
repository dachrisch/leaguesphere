"""Branch coverage for the canonical club/team-dashboard URL helpers (#3370)."""

from types import SimpleNamespace

from django.test import SimpleTestCase

from gamedays.service.team_urls import canonical_club_for_team, team_dashboard_url


class TeamUrlsTest(SimpleTestCase):
    def setUp(self):
        self.club = SimpleNamespace(slug="munich-spatzen", pk=1, name="Munich Spatzen")
        self.other = SimpleNamespace(slug="other", pk=2, name="Other")

    def test_canonical_club_prefers_the_teams_own_club(self):
        team = SimpleNamespace(pk=7, club_id=1, club=self.club, is_sg=False)
        assert canonical_club_for_team(team) is self.club

    def test_canonical_club_returns_none_without_club_or_sg(self):
        team = SimpleNamespace(pk=7, club_id=None, is_sg=False)
        assert canonical_club_for_team(team) is None

    def test_canonical_club_picks_first_member_club_by_name_for_sg(self):
        team = SimpleNamespace(pk=9, club_id=None, is_sg=True)
        beta = SimpleNamespace(slug="b-club", pk=2, name="Beta")
        alpha = SimpleNamespace(slug="a-club", pk=3, name="alpha")
        assert canonical_club_for_team(team, sg_clubs=[beta, alpha]) is alpha

    def test_canonical_club_reads_member_clubs_when_sg_clubs_not_given(self):
        beta = SimpleNamespace(slug="b-club", pk=2, name="Beta")
        alpha = SimpleNamespace(slug="a-club", pk=3, name="alpha")

        class Related:
            def all(self):
                return [beta, alpha]

        team = SimpleNamespace(pk=9, club_id=None, is_sg=True, sg_clubs=Related())
        assert canonical_club_for_team(team) is alpha

    def test_canonical_club_returns_none_for_sg_without_member_clubs(self):
        team = SimpleNamespace(pk=9, club_id=None, is_sg=True)
        assert canonical_club_for_team(team, sg_clubs=[]) is None

    def test_team_dashboard_url_uses_own_club_base_and_season_forms(self):
        team = SimpleNamespace(pk=7, club_id=1, club=self.club, is_sg=False)
        assert team_dashboard_url(team) == "/club/munich-spatzen/team/7/list/"
        assert (
            team_dashboard_url(team, 6) == "/club/munich-spatzen/team/7/list/season/6/"
        )

    def test_team_dashboard_url_uses_given_club_when_team_has_no_club(self):
        team = SimpleNamespace(pk=8, club_id=None, is_sg=False)
        assert team_dashboard_url(team, club=self.other) == "/club/other/team/8/list/"

    def test_team_dashboard_url_falls_back_to_sg_member_club(self):
        team = SimpleNamespace(pk=9, club_id=None, is_sg=True)
        beta = SimpleNamespace(slug="b-club", pk=2, name="Beta")
        alpha = SimpleNamespace(slug="a-club", pk=3, name="alpha")
        assert (
            team_dashboard_url(team, sg_clubs=[beta, alpha])
            == "/club/a-club/team/9/list/"
        )

    def test_team_dashboard_url_is_empty_without_any_club(self):
        team = SimpleNamespace(pk=8, club_id=None, is_sg=False)
        assert team_dashboard_url(team) == ""
