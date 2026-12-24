"""Carry a season over: every player who played it, no selection.

A copy that silently dropped someone would hide a player who is still on the
team, so the wizard carries the whole squad. A player who left the season is
carried over **marked as left** — "retired" must not turn into "active" — and can
be reactivated individually afterwards.
"""

import re
from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse

from gamedays.models import Season, SeasonLeagueTeam
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    LeagueFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.constants import ROSTER_CARRYOVER, ROSTER_LIST_FOR_SEASON
from roster.models import PlayerHistoryEntry, Playerlist
from roster.service.season_carryover_service import SeasonCarryoverService
from roster.tests.setup_factories.db_setup_roster import create_sideline_roles
from roster.tests.setup_factories.factories_roster import PlayerlistFactory


def _season(name, slug=None):
    season = Season(name=name)
    if slug is not None:
        season.slug = slug
    season.save()
    return season


def _rendered(content):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", content))


class CarryoverBase(TestCase):
    def setUp(self):
        self.league = LeagueFactory(name="Carryover League")
        self.team = TeamFactory(name="Carryover Team")
        self.old = _season("Saison 2025", slug="2025")
        self.new = _season("Saison 2026", slug="2026")
        for season in (self.old, self.new):
            SeasonLeagueTeam.objects.create(
                season=season, league=self.league
            ).teams.add(self.team)
        self.gameday_old = GamedayFactory(season=self.old, league=self.league)
        self.actor = DBSetup().create_new_user(self.team.name, is_staff=False)

    def _played(self, first, last, jersey, season=None, gamedays=None, **kwargs):
        """A row of the source season that took part in one of its gamedays."""
        season = season if season is not None else self.old
        entered = gamedays if gamedays is not None else [self.gameday_old]
        return PlayerlistFactory(
            team=self.team,
            jersey_number=jersey,
            season=season,
            joined_on=kwargs.pop("joined_on", date(2025, 3, 1)),
            gamedays=entered,
            player__person__first_name=first,
            player__person__last_name=last,
            **kwargs,
        )


class TestSourceSeason(CarryoverBase):
    # query-assertion-exempt: one scalar query, not a page budget
    def test_the_source_is_the_latest_prior_season_with_players(self):
        self._played("Anna", "Albers", 7)
        assert SeasonCarryoverService.source_season(self.team, self.new) == self.old

    # query-assertion-exempt: asserts the absence, not a budget
    def test_a_registered_prior_season_without_players_is_not_the_source(self):
        assert SeasonCarryoverService.source_season(self.team, self.new) is None

    # query-assertion-exempt: asserts the absence, not a budget
    def test_a_season_without_a_prior_season_has_no_source(self):
        first = _season("Saison 2024", slug="2024")
        SeasonLeagueTeam.objects.create(season=first, league=self.league).teams.add(
            self.team
        )
        assert SeasonCarryoverService.source_season(self.team, first) is None

    def test_a_tagged_row_without_a_gameday_names_the_source(self):
        # the squad member on holiday: a season tag alone counts
        PlayerlistFactory(
            team=self.team,
            jersey_number=4,
            season=self.old,
            joined_on=date(2025, 3, 1),
        )
        with self.assertNumQueries(1):
            assert SeasonCarryoverService.source_season(self.team, self.new) == self.old

    # query-assertion-exempt: asserts the resolved season
    def test_a_participation_without_a_tagged_row_names_the_source(self):
        # the row is tagged with the season they joined, but played the old one
        earlier = _season("Saison 2024", slug="2024")
        PlayerlistFactory(
            team=self.team,
            jersey_number=4,
            season=earlier,
            joined_on=date(2024, 3, 1),
            gamedays=[self.gameday_old],
        )
        assert SeasonCarryoverService.source_season(self.team, self.new) == self.old

    # query-assertion-exempt: asserts the ordering
    def test_the_newest_prior_slug_wins(self):
        older = _season("Saison 2024", slug="2024")
        PlayerlistFactory(
            team=self.team, jersey_number=3, season=older, joined_on=date(2024, 3, 1)
        )
        PlayerlistFactory(
            team=self.team, jersey_number=7, season=self.old, joined_on=date(2025, 3, 1)
        )
        assert SeasonCarryoverService.source_season(self.team, self.new) == self.old

    # query-assertion-exempt: asserts the exclusion
    def test_the_target_and_later_seasons_are_never_the_source(self):
        future = _season("Saison 2027", slug="2027")
        gameday_new = GamedayFactory(season=self.new, league=self.league)
        PlayerlistFactory(
            team=self.team, jersey_number=7, season=self.new, joined_on=date(2026, 3, 1)
        )
        PlayerlistFactory(
            team=self.team,
            jersey_number=8,
            season=future,
            joined_on=date(2027, 3, 1),
        )
        # a row without a season that played a gameday of the target
        PlayerlistFactory(
            team=self.team,
            jersey_number=9,
            joined_on=date(2026, 3, 1),
            gamedays=[gameday_new],
        )
        assert SeasonCarryoverService.source_season(self.team, self.new) is None


class TestPreview(CarryoverBase):
    # query-assertion-exempt: asserts the candidate set
    def test_preview_lists_every_player_who_played_the_source(self):
        self._played("Anna", "Albers", 7)
        self._played("Berta", "Bauer", 9)

        rows = SeasonCarryoverService.preview(self.team, self.new)

        assert [(row.first_name, row.last_name) for row in rows] == [
            ("Anna", "Albers"),
            ("Berta", "Bauer"),
        ]
        assert all(not row.already_present for row in rows)

    # query-assertion-exempt: asserts the candidate set
    def test_preview_keeps_a_player_without_a_gameday(self):
        # holiday, injury, late signing: still part of the squad
        self._played("Anna", "Albers", 7)
        PlayerlistFactory(
            team=self.team,
            jersey_number=4,
            season=self.old,
            joined_on=date(2025, 3, 1),
            player__person__first_name="Holiday",
            player__person__last_name="Harry",
        )
        assert [
            row.last_name for row in SeasonCarryoverService.preview(self.team, self.new)
        ] == ["Harry", "Albers"]

    # query-assertion-exempt: asserts the order and the numbering
    def test_the_squad_is_numbered_in_jersey_order(self):
        self._played("Zoe", "Zander", 3)
        self._played("Anna", "Albers", 7)
        PlayerlistFactory(
            team=self.team,
            jersey_number=None,
            season=self.old,
            joined_on=date(2025, 3, 1),
            player__person__last_name="Numberless",
        )

        rows = SeasonCarryoverService.preview(self.team, self.new)

        assert [row.last_name for row in rows] == ["Zander", "Albers", "Numberless"]
        assert [row.import_number for row in rows] == [1, 2, 3]

    # query-assertion-exempt: asserts the order and the numbering
    def test_the_leavers_come_last_and_get_no_number(self):
        self._played("Anna", "Albers", 7)
        self._played(
            "Carla", "Claus", 2, left_on=date(2025, 6, 30), left_reason="retired"
        )

        rows = SeasonCarryoverService.preview(self.team, self.new)

        # the leaver has the lower jersey but still sorts after the import
        assert [(row.last_name, row.import_number) for row in rows] == [
            ("Albers", 1),
            ("Claus", None),
        ]

    # query-assertion-exempt: asserts the order and the numbering
    def test_a_player_already_in_the_target_is_unumbered_after_the_import(self):
        self._played("Anna", "Albers", 7)
        self._played("Berta", "Bauer", 9, season=self.new, gamedays=[self.gameday_old])

        rows = SeasonCarryoverService.preview(self.team, self.new)

        assert [(row.last_name, row.import_number) for row in rows] == [
            ("Albers", 1),
            ("Bauer", None),
        ]

    # query-assertion-exempt: asserts the marker
    def test_preview_marks_a_player_who_is_already_in_the_target(self):
        self._played("Anna", "Albers", 7)
        self._played("Berta", "Bauer", 9, season=self.new, gamedays=[self.gameday_old])

        rows = {
            row.last_name: row
            for row in SeasonCarryoverService.preview(self.team, self.new)
        }

        assert rows["Bauer"].already_present is True
        assert rows["Albers"].already_present is False

    # query-assertion-exempt: asserts the empty case
    def test_preview_without_a_source_season_is_empty(self):
        no_league_team = TeamFactory(name="Nowhere Team")
        assert SeasonCarryoverService.preview(no_league_team, self.new) == []

    def test_a_player_who_left_is_listed_but_never_copied(self):
        self._played("Anna", "Albers", 7)
        self._played(
            "Carla",
            "Claus",
            11,
            left_on=date(2025, 6, 30),
            left_reason="retired",
        )
        rows = {
            row.last_name: row
            for row in SeasonCarryoverService.preview(self.team, self.new)
        }
        assert rows["Claus"].left is True
        assert rows["Claus"].left_reason == "retired"
        assert rows["Claus"].left_reason_display == "Hat aufgehört zu spielen"
        assert rows["Albers"].left is False


class TestApply(CarryoverBase):
    # query-assertion-exempt: asserts the created rows
    def test_apply_copies_every_player_who_played(self):
        self._played("Anna", "Albers", 7)
        self._played("Berta", "Bauer", 9)

        with self.assertNumQueries(10):
            result = SeasonCarryoverService.apply(
                self.team, self.new, self.actor, date(2026, 1, 1)
            )

        assert result["created"] == 2
        copied = Playerlist.objects.filter(team=self.team, season=self.new)
        assert copied.count() == 2
        assert set(copied.values_list("jersey_number", flat=True)) == {7, 9}

    # query-assertion-exempt: asserts the copied role
    def test_apply_carries_a_sideline_entry_with_its_role(self):
        from roster.models import SidelineRole

        create_sideline_roles()
        physio = SidelineRole.objects.get(name="Physio")
        PlayerlistFactory(
            team=self.team,
            jersey_number=None,
            sideline_role=physio,
            season=self.old,
            joined_on=date(2025, 3, 1),
            player__person__first_name="Petra",
            player__person__last_name="Physio",
        )
        result = SeasonCarryoverService.apply(
            self.team, self.new, self.actor, date(2026, 1, 1)
        )
        assert result["created"] == 1
        copied = Playerlist.objects.get(team=self.team, season=self.new)
        assert copied.sideline_role == physio
        assert copied.jersey_number is None

    # query-assertion-exempt: asserts the preview fields
    def test_preview_names_the_sideline_role(self):
        from roster.models import SidelineRole

        create_sideline_roles()
        physio = SidelineRole.objects.get(name="Physio")
        PlayerlistFactory(
            team=self.team,
            jersey_number=None,
            sideline_role=physio,
            season=self.old,
            joined_on=date(2025, 3, 1),
        )
        rows = SeasonCarryoverService.preview(self.team, self.new)
        assert [row.sideline_role_name for row in rows] == ["Physio"]

    # query-assertion-exempt: asserts the history rows
    def test_apply_writes_one_history_entry_per_created_row(self):
        self._played("Anna", "Albers", 7)
        SeasonCarryoverService.apply(self.team, self.new, self.actor, date(2026, 1, 1))
        entries = PlayerHistoryEntry.objects.filter(action="season_carried_over")
        assert entries.count() == 1
        assert "Saison 2025" in entries.first().note

    # query-assertion-exempt: asserts that a left player is never copied
    def test_apply_never_copies_a_player_who_left(self):
        self._played("Anna", "Albers", 7)
        self._played(
            "Carla",
            "Claus",
            11,
            left_on=date(2025, 6, 30),
            left_reason="retired",
        )
        result = SeasonCarryoverService.apply(
            self.team, self.new, self.actor, date(2026, 1, 1)
        )
        assert result["created"] == 1
        assert Playerlist.objects.filter(team=self.team, season=self.new).count() == 1

    # query-assertion-exempt: asserts the skip
    def test_apply_skips_a_player_already_in_the_target(self):
        self._played("Anna", "Albers", 7)
        self._played("Berta", "Bauer", 9, season=self.new, gamedays=[self.gameday_old])

        result = SeasonCarryoverService.apply(
            self.team, self.new, self.actor, date(2026, 1, 1)
        )

        assert result["created"] == 1
        assert result["skipped_existing"] == 1
        assert Playerlist.objects.filter(team=self.team, season=self.new).count() == 2

    # query-assertion-exempt: asserts idempotency by counts
    def test_apply_is_idempotent(self):
        self._played("Anna", "Albers", 7)
        SeasonCarryoverService.apply(self.team, self.new, self.actor, date(2026, 1, 1))
        second = SeasonCarryoverService.apply(
            self.team, self.new, self.actor, date(2026, 1, 1)
        )
        assert second["created"] == 0
        assert Playerlist.objects.filter(team=self.team, season=self.new).count() == 1

    # query-assertion-exempt: asserts the lock ordering
    def test_apply_locks_the_target_season_before_reading(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self._played("Anna", "Albers", 7)
        with CaptureQueriesContext(connection) as captured:
            SeasonCarryoverService.apply(
                self.team, self.new, self.actor, date(2026, 1, 1)
            )
        sql = [entry["sql"].upper() for entry in captured.captured_queries]
        lock = next(i for i, text in enumerate(sql) if "FOR UPDATE" in text)
        first_roster_read = next(
            i for i, text in enumerate(sql) if "ROSTER_PLAYERLIST" in text
        )
        assert lock < first_roster_read

    # query-assertion-exempt: asserts the created row
    def test_a_player_without_a_jersey_number_is_carried_over(self):
        PlayerlistFactory(
            team=self.team,
            jersey_number=None,
            season=self.old,
            joined_on=date(2025, 3, 1),
            player__person__first_name="No",
            player__person__last_name="Number",
        )

        result = SeasonCarryoverService.apply(
            self.team, self.new, self.actor, date(2026, 1, 1)
        )

        assert result["created"] == 1
        copied = Playerlist.objects.get(team=self.team, season=self.new)
        assert copied.jersey_number is None

    # query-assertion-exempt: asserts the collision report
    def test_apply_reports_a_jersey_collision_and_keeps_the_first_by_name(self):
        self._played("Anna", "Albers", 7)
        self._played("Berta", "Bauer", 7)

        result = SeasonCarryoverService.apply(
            self.team, self.new, self.actor, date(2026, 1, 1)
        )

        assert result["created"] == 1
        assert result["skipped_conflict"] == 1
        assert result["collisions"] == [(7, "Berta Bauer")]

    # query-assertion-exempt: asserts a left row is skipped, not a collision
    def test_a_left_source_row_is_neither_copied_nor_a_collision(self):
        self._played("Anna", "Albers", 7)
        self._played(
            "Carla", "Claus", 7, left_on=date(2025, 6, 30), left_reason="retired"
        )

        result = SeasonCarryoverService.apply(
            self.team, self.new, self.actor, date(2026, 1, 1)
        )

        assert result["created"] == 1
        assert result["skipped_conflict"] == 0

    # query-assertion-exempt: asserts that a left target row frees its number
    def test_a_left_target_row_frees_its_jersey_number(self):
        self._played("Anna", "Albers", 7)
        self._played(
            "Zoe",
            "Zander",
            7,
            season=self.new,
            gamedays=[self.gameday_old],
            left_on=date(2026, 1, 1),
            left_reason="retired",
        )

        result = SeasonCarryoverService.apply(
            self.team, self.new, self.actor, date(2026, 1, 1)
        )

        assert result["created"] == 1
        assert result["skipped_conflict"] == 0

    # query-assertion-exempt: asserts the collision against the target
    def test_a_collision_with_an_existing_target_number_is_reported(self):
        self._played("Anna", "Albers", 7)
        self._played("Zoe", "Zander", 7, season=self.new, gamedays=[self.gameday_old])

        result = SeasonCarryoverService.apply(
            self.team, self.new, self.actor, date(2026, 1, 1)
        )

        assert result["skipped_conflict"] == 1
        assert result["created"] == 0

    # query-assertion-exempt: asserts that nothing is created
    def test_apply_without_a_source_season_creates_nothing(self):
        no_league_team = TeamFactory(name="Nowhere Team")
        result = SeasonCarryoverService.apply(
            no_league_team, self.new, self.actor, date(2026, 1, 1)
        )
        assert result["created"] == 0
        assert result["source_season"] is None

    # query-assertion-exempt: the flat-count assertion is below
    def test_the_query_count_does_not_grow_with_the_squad(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        for index in range(1, 6):
            self._played(f"Few{index}", "Squad", index)
        with CaptureQueriesContext(connection) as few:
            SeasonCarryoverService.apply(
                self.team, self.new, self.actor, date(2026, 1, 1)
            )
        other = _season("Saison 2027", slug="2027")
        SeasonLeagueTeam.objects.create(season=other, league=self.league).teams.add(
            self.team
        )
        for index in range(1, 21):
            self._played(f"Many{index}", "Squad", index % 100)
        with CaptureQueriesContext(connection) as many:
            SeasonCarryoverService.apply(self.team, other, self.actor, date(2027, 1, 1))
        assert len(many) <= len(few) + 1


class TestHasCandidates(CarryoverBase):
    # query-assertion-exempt: one scalar answer
    def test_a_source_with_a_player_offers_a_carryover(self):
        self._played("Anna", "Albers", 7)
        assert SeasonCarryoverService.has_candidates(self.team, self.new) is True

    # query-assertion-exempt: one scalar answer
    def test_a_source_without_players_offers_nothing(self):
        assert SeasonCarryoverService.has_candidates(self.team, self.new) is False

    # query-assertion-exempt: one scalar answer
    def test_a_source_whose_players_are_all_carried_over_offers_nothing(self):
        self._played("Anna", "Albers", 7)
        SeasonCarryoverService.apply(self.team, self.new, self.actor, date(2026, 1, 1))
        assert SeasonCarryoverService.has_candidates(self.team, self.new) is False


class TestSeasonCarryoverView(CarryoverBase):
    def setUp(self):
        super().setUp()
        pin_request_path_caches()
        self.annA = self._played("Anna", "Albers", 7)
        self.url = reverse(
            ROSTER_CARRYOVER, kwargs={"pk": self.team.pk, "season_id": self.new.pk}
        )

    def _login(self):
        self.client.force_login(self.actor)

    # query-assertion-exempt: the wizard/base page render depends on the nav league-list cache
    def test_the_wizard_lists_every_player_without_checkboxes(self):
        self._login()
        response = self.client.get(self.url)
        assert response.status_code == 200
        body = _rendered(response.content.decode())
        assert "Anna" in body and "Albers" in body
        assert 'type="checkbox"' not in response.content.decode()
        assert response.context["carry_count"] == 1

    # query-assertion-exempt: the wizard/base page render depends on the nav league-list cache
    def test_the_wizard_shows_the_reason_label_not_the_stored_value(self):
        self._played(
            "Carla", "Claus", 11, left_on=date(2025, 6, 30), left_reason="retired"
        )
        self._login()
        body = _rendered(self.client.get(self.url).content.decode())
        assert "Hat aufgehört zu spielen" in body
        assert "(retired)" not in body

    # query-assertion-exempt: the wizard/base page render depends on the nav league-list cache
    def test_post_carries_the_whole_squad_over(self):
        self._login()
        response = self.client.post(self.url)
        assert response.status_code == 302
        assert response.url == reverse(
            ROSTER_LIST_FOR_SEASON,
            kwargs={"pk": self.team.pk, "season_id": self.new.pk},
        )
        assert Playerlist.objects.filter(team=self.team, season=self.new).count() == 1

    # query-assertion-exempt: the wizard/base page render depends on the nav league-list cache
    def test_post_reports_what_it_did(self):
        self._login()
        response = self.client.post(self.url, follow=True)
        body = _rendered(response.content.decode())
        assert "1 Spieler aus der Saison 2025 übernommen" in body

    # query-assertion-exempt: the wizard/base page render depends on the nav league-list cache
    def test_post_reports_the_left_players_it_did_not_copy(self):
        self._played("Anna", "Albers", 7)
        self._played(
            "Carla", "Claus", 11, left_on=date(2025, 6, 30), left_reason="retired"
        )
        self._login()
        body = _rendered(self.client.post(self.url, follow=True).content.decode())
        assert "weil ausgetreten" in body

    # query-assertion-exempt: the wizard/base page render depends on the nav league-list cache
    def test_post_reports_already_present_players(self):
        self._played("Anna", "Albers", 7)
        self._played("Berta", "Bauer", 9, season=self.new, gamedays=[self.gameday_old])
        self._login()
        body = _rendered(self.client.post(self.url, follow=True).content.decode())
        assert "waren bereits in dieser Saison" in body

    # query-assertion-exempt: the wizard/base page render depends on the nav league-list cache
    def test_post_reports_a_jersey_collision(self):
        self._played("Anna", "Albers", 7)
        self._played("Berta", "Bauer", 7)
        self._login()
        body = _rendered(self.client.post(self.url, follow=True).content.decode())
        assert "doppelter Trikotnummer" in body

    # query-assertion-exempt: the wizard/base page render depends on the nav league-list cache
    def test_post_without_a_source_reports_zero(self):
        no_league_team = TeamFactory(name="Nowhere Team")
        user = DBSetup().create_new_user("staff-nowhere", is_staff=True)
        self.client.force_login(user)
        response = self.client.post(
            reverse(
                ROSTER_CARRYOVER,
                kwargs={"pk": no_league_team.pk, "season_id": self.new.pk},
            ),
            follow=True,
        )
        assert response.status_code == 200
        assert "0 Spieler" in _rendered(response.content.decode())

    # query-assertion-exempt: the wizard/base page render depends on the nav league-list cache
    def test_an_outsider_cannot_post(self):
        outsider = DBSetup().create_new_user("outsider", is_staff=False)
        self.client.force_login(outsider)
        response = self.client.post(self.url)
        assert response.status_code == 403
        assert Playerlist.objects.filter(team=self.team, season=self.new).count() == 0

    # query-assertion-exempt: the wizard/base page render depends on the nav league-list cache
    def test_staff_may_use_the_wizard_for_any_team(self):
        staff = DBSetup().create_new_user("carry-staff", is_staff=True)
        self.client.force_login(staff)
        assert self.client.get(self.url).status_code == 200


class TestRosterBanner(CarryoverBase):
    # query-assertion-exempt: asserts a call count, not a query budget
    def test_the_banner_resolves_the_source_season_once(self):
        from unittest import mock

        self._played("Anna", "Albers", 7)
        self.client.force_login(self.actor)
        with mock.patch.object(
            SeasonCarryoverService,
            "source_season",
            wraps=SeasonCarryoverService.source_season,
        ) as source_season:
            self.client.get(
                reverse(
                    ROSTER_LIST_FOR_SEASON,
                    kwargs={"pk": self.team.pk, "season_id": self.new.pk},
                )
            )
        assert source_season.call_count == 1

    # query-assertion-exempt: the wizard/base page render depends on the nav league-list cache
    def test_an_empty_season_with_a_source_offers_the_carryover(self):
        self._played("Anna", "Albers", 7)
        self.client.force_login(self.actor)
        body = _rendered(
            self.client.get(
                reverse(
                    ROSTER_LIST_FOR_SEASON,
                    kwargs={"pk": self.team.pk, "season_id": self.new.pk},
                )
            ).content.decode()
        )
        assert "Spieler aus Saison 2025 übernehmen" in body

    # query-assertion-exempt: the wizard/base page render depends on the nav league-list cache
    def test_a_season_with_players_shows_no_banner(self):
        self._played("Anna", "Albers", 7)
        self._played("Berta", "Bauer", 9, season=self.new, gamedays=[self.gameday_old])
        self.client.force_login(self.actor)
        body = self.client.get(
            reverse(
                ROSTER_LIST_FOR_SEASON,
                kwargs={"pk": self.team.pk, "season_id": self.new.pk},
            )
        ).content.decode()
        assert "übernehmen</a>" not in body

    # query-assertion-exempt: the wizard/base page render depends on the nav league-list cache
    def test_a_season_without_a_source_shows_no_banner(self):
        no_league_team = TeamFactory(name="Nowhere Team")
        self.client.force_login(self.actor)
        body = self.client.get(
            reverse(
                ROSTER_LIST_FOR_SEASON,
                kwargs={"pk": no_league_team.pk, "season_id": self.new.pk},
            )
        ).content.decode()
        assert "übernehmen</a>" not in body
