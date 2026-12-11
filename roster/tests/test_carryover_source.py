"""The carry-over may copy from any prior season, not just the newest (D53).

A team whose last season holds a single row still carries its real squad over
from the season before: the wizard lists the prior seasons and defaults to the
newest, the manager picks another by URL.
"""

from datetime import date

from django.test import TestCase

from gamedays.models import SeasonLeagueTeam
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import LeagueFactory, TeamFactory
from roster.constants import ROSTER_CARRYOVER
from roster.models import PlayerHistoryEntry, Playerlist
from roster.service.season_carryover_service import SeasonCarryoverService
from roster.tests.setup_factories.factories_roster import PlayerlistFactory


def _season(name, slug):
    from gamedays.models import Season

    return Season.objects.create(name=name, slug=slug)


class SourceSeasonTestBase(TestCase):
    def setUp(self):
        self.league = LeagueFactory(name="Source League")
        self.team = TeamFactory(name="Source Team")
        self.s2024 = _season("Saison 2024", "2024")
        self.s2025 = _season("Saison 2025", "2025")
        self.s2026 = _season("Saison 2026", "2026")
        for season in (self.s2024, self.s2025, self.s2026):
            SeasonLeagueTeam.objects.create(
                season=season, league=self.league
            ).teams.add(self.team)
        self.actor = DBSetup().create_new_user(self.team.name, is_staff=False)

    def _player(self, first, last, jersey, season):
        return PlayerlistFactory(
            team=self.team,
            jersey_number=jersey,
            season=season,
            player__person__first_name=first,
            player__person__last_name=last,
        )


class TestSourceSeasons(SourceSeasonTestBase):
    # query-assertion-exempt: one scalar query, not a page budget
    def test_the_prior_seasons_are_listed_newest_first(self):
        seasons = list(SeasonCarryoverService.source_seasons(self.team, self.s2026))
        assert [season.slug for season in seasons] == ["2025", "2024"]

    # query-assertion-exempt: one scalar query, not a page budget
    def test_a_season_only_the_rows_know_is_offered_too(self):
        # 2024 is not registered for this team (decision 1A hides it on the
        # roster page), but its squad must still be reachable as a source 2C.
        SeasonLeagueTeam.objects.filter(season=self.s2024).delete()
        self._player("Anna", "Albers", 7, self.s2024)

        seasons = list(SeasonCarryoverService.source_seasons(self.team, self.s2026))

        assert [season.slug for season in seasons] == ["2025", "2024"]
        assert [
            candidate.last_name
            for candidate in SeasonCarryoverService.preview(
                self.team, self.s2026, self.s2024
            )
        ] == ["Albers"]

    # query-assertion-exempt: asserts the candidate set, not a budget
    def test_preview_uses_the_chosen_source(self):
        self._player("Anna", "Albers", 7, self.s2024)
        self._player("Berta", "Bauer", 9, self.s2025)

        default = SeasonCarryoverService.preview(self.team, self.s2026)
        older = SeasonCarryoverService.preview(self.team, self.s2026, self.s2024)

        assert [(c.first_name, c.last_name) for c in default] == [("Berta", "Bauer")]
        assert [(c.first_name, c.last_name) for c in older] == [("Anna", "Albers")]

    # query-assertion-exempt: asserts the fallback, not a budget
    def test_a_source_that_is_not_prior_falls_back_to_the_newest_prior(self):
        self._player("Anna", "Albers", 7, self.s2024)
        self._player("Berta", "Bauer", 9, self.s2025)
        # target 2025: a later season (2026) may not be a source, so 2024 answers
        candidates = SeasonCarryoverService.preview(self.team, self.s2025, self.s2026)
        assert [(c.first_name, c.last_name) for c in candidates] == [("Anna", "Albers")]


class TestApplyFromAChosenSource(SourceSeasonTestBase):
    # query-assertion-exempt: asserts the created rows; budgets live in the move's tests
    def test_apply_copies_from_the_chosen_season_and_names_it(self):
        anna = self._player("Anna", "Albers", 7, self.s2024)
        self._player("Berta", "Bauer", 9, self.s2025)

        result = SeasonCarryoverService.apply(
            self.team,
            self.s2026,
            [str(anna.pk)],
            self.actor,
            date(2026, 1, 1),
            source=self.s2024,
        )

        assert result["created"] == 1
        assert result["source_season"] == self.s2024
        copied = Playerlist.objects.get(team=self.team, season=self.s2026)
        assert copied.player_id == anna.player_id
        history = PlayerHistoryEntry.objects.get(playerlist=copied)
        assert "Saison 2024" in history.note


class TestCarryoverViewUrl(SourceSeasonTestBase):
    def setUp(self):
        super().setUp()
        self._player("Anna", "Albers", 7, self.s2024)
        self._player("Berta", "Bauer", 9, self.s2025)
        self.client.force_login(self.actor)

    # query-assertion-exempt: asserts the source seasons offered in the page
    def test_the_wizard_offers_every_prior_season(self):
        from django.urls import reverse

        response = self.client.get(
            reverse(
                ROSTER_CARRYOVER,
                kwargs={"pk": self.team.pk, "season_id": self.s2026.pk},
            )
        )
        assert response.status_code == 200
        labels = [season.name for season in response.context["source_seasons"]]
        assert labels == ["Saison 2025", "Saison 2024"]
        assert response.context["source_season"] == self.s2025

    # query-assertion-exempt: asserts the chosen source's candidates
    def test_the_path_names_the_source_season(self):
        from django.urls import reverse

        response = self.client.get(
            reverse(
                ROSTER_CARRYOVER,
                kwargs={
                    "pk": self.team.pk,
                    "season_id": self.s2026.pk,
                    "source_id": self.s2024.pk,
                },
            )
        )
        assert response.status_code == 200
        assert response.context["source_season"] == self.s2024
        assert [
            candidate.last_name for candidate in response.context["candidates"]
        ] == ["Albers"]

    # query-assertion-exempt: asserts the created row from the posted source
    def test_posting_carries_the_posted_source_over(self):
        from django.urls import reverse

        from django.urls import reverse

        anna = Playerlist.objects.get(team=self.team, season=self.s2024)
        response = self.client.post(
            reverse(
                ROSTER_CARRYOVER,
                kwargs={
                    "pk": self.team.pk,
                    "season_id": self.s2026.pk,
                    "source_id": self.s2024.pk,
                },
            ),
            {"player": [str(anna.pk)], "source": self.s2024.pk},
        )
        assert response.status_code == 302
        copied = Playerlist.objects.filter(team=self.team, season=self.s2026)
        assert copied.count() == 1
        assert copied.first().player_id == anna.player_id
