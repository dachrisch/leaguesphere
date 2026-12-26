"""Issue #3423, bug 19: placeholder teams and clubs are not offered as real."""

from django.test import TestCase
from django.urls import reverse

from gamedays.constants import LEAGUE_SEASON_LEAGUE_SETUP
from gamedays.forms import GamedayForm
from gamedays.models import Club
from gamedays.models.club import get_or_create_dummy_club
from gamedays.service.placeholder_team import get_or_create_placeholder_team
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
    UserFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


class TestSeasonSetupTeams(TestCase):
    def setUp(self):
        self.season = SeasonFactory(name="2041")
        self.real = TeamFactory(name="Real", description="Real Team")
        self.winner, _ = get_or_create_placeholder_team("Gewinner HF1")
        self.loser, _ = get_or_create_placeholder_team("Verlierer HF1")
        self.client.force_login(UserFactory(is_staff=True))

    def options(self):
        """Offered team ids per league, and the selected ones."""
        pin_request_path_caches()
        url = reverse(LEAGUE_SEASON_LEAGUE_SETUP, args=[self.season.pk])
        with self.assertNumQueries(self.queries):
            rows = self.client.get(url).context["rows"]
        return [[team.pk for team in row["team_options"]] for row in rows]

    # query-assertion-exempt: the call's count is asserted in options()
    def test_only_real_teams_are_offered(self):
        LeagueFactory(name="A League")
        self.queries = 10
        self.assertEqual(self.options(), [[self.real.pk]])

    # query-assertion-exempt: the call's count is asserted in options()
    def test_an_assigned_placeholder_stays_selectable_in_its_own_league(self):
        SeasonLeagueTeamFactory(
            season=self.season,
            league=LeagueFactory(name="A League"),
            teams=[self.winner, self.real],
        )
        LeagueFactory(name="B League")
        self.queries = 15
        self.assertEqual(
            self.options(), [[self.winner.pk, self.real.pk], [self.real.pk]]
        )


class TestGamedayVenues(TestCase):
    def setUp(self):
        self.real = Club.objects.create(name="Real Club", slug="real-club")
        self.dummy = get_or_create_dummy_club()

    def venues(self, form):
        with self.assertNumQueries(1):
            return set(form.fields["venue"].queryset)

    # query-assertion-exempt: the call's count is asserted in venues()
    def test_the_dummy_club_is_not_offered(self):
        self.assertEqual(self.venues(GamedayForm()), {self.real})

    # query-assertion-exempt: the call's count is asserted in venues()
    def test_a_stored_dummy_venue_stays_valid(self):
        gameday = GamedayFactory(venue=self.dummy)
        form = GamedayForm(instance=gameday)
        self.assertEqual(self.venues(form), {self.real, self.dummy})
