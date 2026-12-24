"""Editing a roster row belongs to the current season, not to history.

The manager may add, edit and retire players in the team's *current* season;
an older season is a record. History stays readable everywhere and a player who
left can still be reactivated in the season they left (that is the documented way
to bring someone back).
"""

from datetime import date

from django.test import TestCase
from django.urls import reverse

from gamedays.models import Season, SeasonLeagueTeam
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    LeagueFactory,
    TeamFactory,
)
from roster.constants import (
    ROSTER_LIST,
    ROSTER_LIST_FOR_SEASON,
    ROSTER_PLAYER_HISTORY,
    ROSTER_PLAYER_LEAVE,
    ROSTER_PLAYER_REACTIVATE,
    ROSTER_PLAYER_UPDATE,
)
from roster.tests.setup_factories.factories_roster import PlayerlistFactory


def team_page(team, season=None):
    if season is None:
        return reverse(
            "club-team-dashboard", kwargs={"slug": team.club.slug, "pk": team.pk}
        )
    return reverse(
        "club-team-dashboard-season",
        kwargs={"slug": team.club.slug, "pk": team.pk, "season_id": season.pk},
    )


def _season(name, slug):
    return Season.objects.create(name=name, slug=slug)


class TestActionsOnlyInTheCurrentSeason(TestCase):
    def setUp(self):
        self.league = LeagueFactory(name="Current Season League")
        self.team = TeamFactory(name="Current Season Team")
        self.old = _season("Saison 2025", "2025")
        self.new = _season("Saison 2026", "2026")
        for season in (self.old, self.new):
            SeasonLeagueTeam.objects.create(
                season=season, league=self.league
            ).teams.add(self.team)
        self.gameday = GamedayFactory(season=self.old, league=self.league)
        self.active = PlayerlistFactory(
            team=self.team,
            jersey_number=7,
            season=self.old,
            player__person__last_name="Active",
        )
        self.left = PlayerlistFactory(
            team=self.team,
            jersey_number=9,
            season=self.old,
            left_on=date(2025, 6, 30),
            left_reason="retired",
            player__person__last_name="Left",
        )
        self.current = PlayerlistFactory(
            team=self.team,
            jersey_number=11,
            season=self.new,
            player__person__last_name="Current",
        )
        user = DBSetup().create_new_user(self.team.name, is_staff=False)
        self.client.force_login(user)

    def _page(self, season):
        return self.client.get(team_page(self.team, season)).content.decode()

    def _has(self, body, name, **kwargs):
        return reverse(name, kwargs=kwargs) in body

    # query-assertion-exempt: asserts the rendered actions, not a budget
    def test_an_older_season_offers_no_edit_and_no_leave(self):
        body = self._page(self.old)
        assert not self._has(body, ROSTER_PLAYER_UPDATE, pk=self.active.pk)
        assert not self._has(body, ROSTER_PLAYER_LEAVE, pk=self.active.pk)

    # query-assertion-exempt: asserts the rendered actions, not a budget
    def test_an_older_season_still_offers_history(self):
        body = self._page(self.old)
        assert self._has(body, ROSTER_PLAYER_HISTORY, pk=self.active.pk)

    # query-assertion-exempt: asserts the rendered actions, not a budget
    def test_an_older_season_still_offers_reactivate_for_a_left_row(self):
        body = self._page(self.old)
        assert self._has(body, ROSTER_PLAYER_REACTIVATE, pk=self.left.pk)

    # query-assertion-exempt: asserts the rendered actions, not a budget
    def test_the_current_season_offers_edit_and_leave(self):
        body = self._page(self.new)
        assert self._has(body, ROSTER_PLAYER_UPDATE, pk=self.current.pk)
        assert self._has(body, ROSTER_PLAYER_LEAVE, pk=self.current.pk)

    # query-assertion-exempt: asserts the rendered actions, not a budget
    def test_the_current_season_still_offers_history(self):
        body = self._page(self.new)
        assert self._has(body, ROSTER_PLAYER_HISTORY, pk=self.current.pk)

    # query-assertion-exempt: asserts the rendered actions, not a budget
    def test_the_plain_page_counts_as_the_current_season(self):
        body = self._page(None)
        assert self._has(body, ROSTER_PLAYER_UPDATE, pk=self.current.pk)
        assert self._has(body, ROSTER_PLAYER_LEAVE, pk=self.current.pk)
