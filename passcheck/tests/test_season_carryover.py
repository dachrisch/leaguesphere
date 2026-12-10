"""Guided season carry-over (plan Phase 2, §5 / §6).

``SeasonCarryoverService`` previews last season's active players, preselected
and editable, and applies the selection idempotently: one target row per
selected player, a jersey collision kept by ``(last_name, first_name, pk)``
instead of renumbered, one history entry per created row, and a summary the
view renders in German.
"""

import re
from datetime import date
from http import HTTPStatus

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from gamedays.models import Season, SeasonLeagueTeam
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from passcheck.models import PlayerHistoryEntry, Playerlist
from passcheck.service.season_carryover_service import SeasonCarryoverService
from passcheck.tests.setup_factories.factories_passcheck import PlayerlistFactory
from passcheck.urls import PASSCHECK_ROSTER_CARRYOVER, PASSCHECK_ROSTER_LIST_FOR_SEASON


def _season(name, slug=None):
    season = Season(name=name)
    if slug is not None:
        season.slug = slug
    season.save()
    return season


def _rendered_text(content):
    """A page's visible text: tags stripped, whitespace collapsed.

    Asserting on this instead of the markup is the only way to catch a phrase
    the templates split with ``<strong>`` (the doubled "Saison Saison" hid
    inside one).
    """
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", content))


class CarryoverTestBase(TestCase):
    def setUp(self):
        self.old = _season("Saison 2025", slug="2025")
        self.new = _season("Saison 2026", slug="2026")
        self.league = LeagueFactory(name="Carryover League")
        self.team = TeamFactory(name="Carryover Team")
        for season in (self.old, self.new):
            SeasonLeagueTeam.objects.create(
                season=season, league=self.league
            ).teams.add(self.team)
        self.actor = DBSetup().create_new_user(self.team.name, is_staff=False)

    def _player(self, first, last, jersey, season=None, **kwargs):
        return PlayerlistFactory(
            team=self.team,
            jersey_number=jersey,
            season=season if season is not None else self.old,
            joined_on=kwargs.pop("joined_on", date(2025, 3, 1)),
            player__person__first_name=first,
            player__person__last_name=last,
            **kwargs,
        )


class TestSourceSeason(CarryoverTestBase):
    def test_the_source_is_the_latest_prior_season_of_the_team(self):
        with self.assertNumQueries(1):
            assert SeasonCarryoverService.source_season(self.team, self.new) == self.old

    def test_a_season_without_a_prior_season_has_no_source(self):
        with self.assertNumQueries(1):
            assert SeasonCarryoverService.source_season(self.team, self.old) is None

    def test_a_prior_season_the_team_is_not_in_is_not_a_source(self):
        other = _season("Saison 2024", slug="2024")
        SeasonLeagueTeam.objects.create(
            season=other, league=LeagueFactory(name="Other League")
        ).teams.add(TeamFactory(name="Other Team"))

        with self.assertNumQueries(1):
            assert SeasonCarryoverService.source_season(self.team, self.old) is None


class TestPreview(CarryoverTestBase):
    def test_preview_preselects_the_active_source_season_players(self):
        first = self._player("Anna", "Albers", 7)
        second = self._player("Berta", "Bauer", 9)
        self._player("Carla", "Claus", 11, left_on=date(2025, 6, 1))

        with self.assertNumQueries(3):
            candidates = SeasonCarryoverService.preview(self.team, self.new)

        assert [candidate.playerlist_id for candidate in candidates] == [
            first.pk,
            second.pk,
        ]
        assert [(c.first_name, c.last_name, c.jersey_number) for c in candidates] == [
            ("Anna", "Albers", 7),
            ("Berta", "Bauer", 9),
        ]
        assert [c.player_id for c in candidates] == [first.player_id, second.player_id]
        assert [c.selected for c in candidates] == [True, True]
        assert [c.note for c in candidates] == ["", ""]

    def test_preview_excludes_another_seasons_players(self):
        self._player("Anna", "Albers", 7, season=self.new)
        PlayerlistFactory(
            team=self.team,
            jersey_number=9,
            season=None,
            joined_on=date(2025, 3, 1),
            player__person__first_name="Berta",
            player__person__last_name="Bauer",
        )

        with self.assertNumQueries(3):
            assert SeasonCarryoverService.preview(self.team, self.new) == []

    def test_preview_marks_a_player_who_is_already_in_the_target_season(self):
        anna = self._player("Anna", "Albers", 7)
        PlayerlistFactory(
            team=self.team,
            jersey_number=7,
            season=self.new,
            joined_on=date(2026, 3, 1),
            player=anna.player,
        )

        with self.assertNumQueries(3):
            candidates = SeasonCarryoverService.preview(self.team, self.new)

        assert len(candidates) == 1
        assert candidates[0].selected is False
        assert candidates[0].note == "Bereits in dieser Saison"

    def test_the_query_count_does_not_grow_with_the_source_roster(self):
        for index in range(5):
            self._player(f"Player{index}", f"Name{index}", index)
        with self.assertNumQueries(3):
            assert len(SeasonCarryoverService.preview(self.team, self.new)) == 5

    def test_preview_without_a_source_season_is_empty(self):
        with self.assertNumQueries(1):
            assert SeasonCarryoverService.preview(self.team, self.old) == []


class TestApply(CarryoverTestBase):
    def _ids(self, *playerlists):
        return [str(playerlist.pk) for playerlist in playerlists]

    def test_apply_creates_one_target_row_per_selected_player(self):
        first = self._player("Anna", "Albers", 7)
        second = self._player("Berta", "Bauer", 9)

        with self.assertNumQueries(9):
            result = SeasonCarryoverService.apply(
                self.team,
                self.new,
                self._ids(first, second),
                self.actor,
                date(2026, 3, 1),
            )

        assert result == {
            "created": 2,
            "skipped_existing": 0,
            "skipped_conflict": 0,
            "collisions": [],
            "source_season": self.old,
        }
        rows = Playerlist.objects.filter(team=self.team, season=self.new).order_by(
            "jersey_number"
        )
        assert [
            (row.jersey_number, row.joined_on, row.left_on, row.left_reason)
            for row in rows
        ] == [(7, date(2026, 3, 1), None, ""), (9, date(2026, 3, 1), None, "")]
        assert [row.player_id for row in rows] == [first.player_id, second.player_id]
        assert Playerlist.objects.get(pk=first.pk).season_id == self.old.pk

    def test_apply_writes_one_history_entry_per_created_row(self):
        first = self._player("Anna", "Albers", 7)
        second = self._player("Berta", "Bauer", 9)

        with self.assertNumQueries(9):
            SeasonCarryoverService.apply(
                self.team,
                self.new,
                self._ids(first, second),
                self.actor,
                date(2026, 3, 1),
            )

        entries = PlayerHistoryEntry.objects.filter(action="season_carried_over")
        assert entries.count() == 2
        assert {entry.player_id for entry in entries} == {
            first.player_id,
            second.player_id,
        }
        assert {entry.note for entry in entries} == {"Saison 2025 übernommen"}
        assert {entry.actor_id for entry in entries} == {self.actor.pk}
        assert all(entry.playerlist.season_id == self.new.pk for entry in entries)

    def test_apply_skips_a_player_who_already_has_a_target_row(self):
        present = self._player("Anna", "Albers", 7)
        PlayerlistFactory(
            team=self.team,
            jersey_number=7,
            season=self.new,
            joined_on=date(2026, 3, 1),
            player=present.player,
        )
        new = self._player("Berta", "Bauer", 9)

        with self.assertNumQueries(9):
            result = SeasonCarryoverService.apply(
                self.team,
                self.new,
                self._ids(present, new),
                self.actor,
                date(2026, 3, 1),
            )

        assert result["created"] == 1
        assert result["skipped_existing"] == 1
        assert Playerlist.objects.filter(team=self.team, season=self.new).count() == 2
        assert (
            PlayerHistoryEntry.objects.filter(action="season_carried_over").count() == 1
        )

    def test_apply_is_idempotent(self):
        first = self._player("Anna", "Albers", 7)
        ids = self._ids(first)
        SeasonCarryoverService.apply(
            self.team, self.new, ids, self.actor, date(2026, 3, 1)
        )

        with self.assertNumQueries(6):
            again = SeasonCarryoverService.apply(
                self.team, self.new, ids, self.actor, date(2026, 3, 1)
            )

        assert again["created"] == 0
        assert again["skipped_existing"] == 1
        assert Playerlist.objects.filter(team=self.team, season=self.new).count() == 1
        assert (
            PlayerHistoryEntry.objects.filter(action="season_carried_over").count() == 1
        )

    def test_apply_locks_the_target_season_before_it_reads_anything(self):
        # Two in-flight POSTs for one target season would both see an empty
        # target and both insert; a row lock on the target season serialises
        # them, and ``select_for_update`` on an empty roster would lock nothing.
        anna = self._player("Anna", "Albers", 7)

        with CaptureQueriesContext(connection) as queries:
            SeasonCarryoverService.apply(
                self.team, self.new, self._ids(anna), self.actor, date(2026, 3, 1)
            )

        statements = [entry["sql"] for entry in queries.captured_queries]
        locks = [
            sql
            for sql in statements
            if "gamedays_season" in sql and "FOR UPDATE" in sql.upper()
        ]
        assert len(locks) == 1
        first_roster_read = next(
            index
            for index, sql in enumerate(statements)
            if "passcheck_playerlist" in sql
        )
        assert statements.index(locks[0]) < first_roster_read

    def test_apply_reports_a_jersey_collision_and_keeps_the_first_by_name(self):
        # Same number, and the preview order (by last name) puts "Albers" first.
        anna = self._player("Anna", "Albers", 7, player__person__sex=1)
        zoe = self._player("Zoe", "Zimmer", 7, player__person__sex=1)

        with self.assertNumQueries(9):
            result = SeasonCarryoverService.apply(
                self.team,
                self.new,
                [str(zoe.pk), str(anna.pk)],
                self.actor,
                date(2026, 3, 1),
            )

        assert result["created"] == 1
        assert result["skipped_conflict"] == 1
        assert result["collisions"] == [(7, "Zoe Zimmer")]
        rows = Playerlist.objects.filter(team=self.team, season=self.new)
        assert [row.player_id for row in rows] == [anna.player_id]

    def test_a_collision_with_an_existing_target_number_is_reported_too(self):
        PlayerlistFactory(
            team=self.team,
            jersey_number=7,
            season=self.new,
            joined_on=date(2026, 3, 1),
        )
        anna = self._player("Anna", "Albers", 7)

        with self.assertNumQueries(6):
            result = SeasonCarryoverService.apply(
                self.team, self.new, self._ids(anna), self.actor, date(2026, 3, 1)
            )

        assert result["created"] == 0
        assert result["skipped_conflict"] == 1
        assert result["collisions"] == [(7, "Anna Albers")]

    def test_players_without_a_jersey_number_never_collide(self):
        first = self._player("Anna", "Albers", None)
        second = self._player("Berta", "Bauer", None)

        with self.assertNumQueries(9):
            result = SeasonCarryoverService.apply(
                self.team,
                self.new,
                self._ids(first, second),
                self.actor,
                date(2026, 3, 1),
            )

        assert result["created"] == 2
        assert result["skipped_conflict"] == 0

    def test_a_left_target_row_frees_its_jersey_number(self):
        PlayerlistFactory(
            team=self.team,
            jersey_number=7,
            season=self.new,
            joined_on=date(2026, 3, 1),
            left_on=date(2026, 4, 1),
        )
        anna = self._player("Anna", "Albers", 7)

        with self.assertNumQueries(9):
            result = SeasonCarryoverService.apply(
                self.team, self.new, self._ids(anna), self.actor, date(2026, 3, 1)
            )

        assert result["created"] == 1
        assert result["skipped_conflict"] == 0

    def test_apply_ignores_ids_that_are_not_candidates(self):
        anna = self._player("Anna", "Albers", 7)
        stranger = PlayerlistFactory(
            team=TeamFactory(name="Other Team"), jersey_number=3
        )

        with self.assertNumQueries(9):
            result = SeasonCarryoverService.apply(
                self.team,
                self.new,
                [str(stranger.pk), "keine-nummer", str(anna.pk)],
                self.actor,
                date(2026, 3, 1),
            )

        assert result["created"] == 1
        assert result["skipped_existing"] == 0
        assert Playerlist.objects.filter(team=self.team, season=self.new).count() == 1

    def test_apply_without_a_source_season_creates_nothing(self):
        with self.assertNumQueries(4):
            result = SeasonCarryoverService.apply(
                self.team, self.old, ["1"], self.actor, date(2026, 3, 1)
            )

        assert result["created"] == 0
        assert result["source_season"] is None
        assert Playerlist.objects.filter(team=self.team, season=self.old).count() == 0

    def test_the_query_count_does_not_grow_with_the_number_of_selected_players(self):
        players = [self._player(f"P{index}", f"N{index}", index) for index in range(6)]
        with self.assertNumQueries(9):
            result = SeasonCarryoverService.apply(
                self.team, self.new, self._ids(*players), self.actor, date(2026, 3, 1)
            )
        assert result["created"] == 6


class TestHasCandidates(CarryoverTestBase):
    def test_a_source_with_an_active_player_offers_a_carryover(self):
        self._player("Anna", "Albers", 7)

        with self.assertNumQueries(2):
            assert SeasonCarryoverService.has_candidates(self.team, self.new) is True

    def test_a_source_without_active_players_offers_nothing(self):
        self._player("Anna", "Albers", 7, left_on=date(2025, 6, 1))

        with self.assertNumQueries(2):
            assert SeasonCarryoverService.has_candidates(self.team, self.new) is False

    def test_a_source_whose_players_are_all_carried_over_offers_nothing(self):
        anna = self._player("Anna", "Albers", 7)
        PlayerlistFactory(
            team=self.team,
            jersey_number=7,
            season=self.new,
            joined_on=date(2026, 3, 1),
            player=anna.player,
        )

        with self.assertNumQueries(2):
            assert SeasonCarryoverService.has_candidates(self.team, self.new) is False

    def test_no_source_season_offers_nothing(self):
        with self.assertNumQueries(1):
            assert SeasonCarryoverService.has_candidates(self.team, self.old) is False


class TestSeasonCarryoverView(CarryoverTestBase):
    def setUp(self):
        super().setUp()
        pin_request_path_caches()
        self.annA = self._player("Anna", "Albers", 7)
        self.bertA = self._player("Berta", "Bauer", 9)
        self.url = reverse(
            PASSCHECK_ROSTER_CARRYOVER,
            kwargs={"pk": self.team.pk, "season_id": self.new.pk},
        )

    def test_the_wizard_lists_every_source_player_preselected(self):
        self.client.force_login(self.actor)

        with self.assertNumQueries(12):
            response = self.client.get(self.url)

        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "Saison 2025" in content
        assert "Saison 2026" in content
        # The sentence users read, not the markup: "<strong>" splits the phrase
        # that used to repeat the word "Saison".
        text = _rendered_text(content)
        assert "Spieler aus der Saison 2025 nach Saison 2026 übernehmen." in text
        assert "Saison Saison" not in text
        assert 'value="{}"'.format(self.annA.pk) in content
        assert 'value="{}"'.format(self.bertA.pk) in content
        # Anchored to the player rows: `content.count("checked")` would also
        # count any unrelated checkbox the page grows later.
        assert content.count('name="player"') == 2
        for candidate in (self.annA, self.bertA):
            checkbox = re.search(
                rf'<input[^>]*name="player"[^>]*value="{candidate.pk}"[^>]*>',
                content,
                re.S,
            )
            assert checkbox is not None
            assert "checked" in checkbox.group(0)
        assert "2 von 2" in content
        assert "ausgewählt" in content
        assert "Spieler übernehmen" in content
        assert "btn-success" in content
        assert "Abbrechen" in content

    def test_the_wizard_needs_a_source_season(self):
        first = _season("Saison 2019", slug="2019")
        team = TeamFactory(name="First Season Team")
        SeasonLeagueTeam.objects.create(season=first, league=self.league).teams.add(
            team
        )
        self.client.force_login(DBSetup().create_new_user(team.name, is_staff=False))

        with self.assertNumQueries(10):
            response = self.client.get(
                reverse(
                    PASSCHECK_ROSTER_CARRYOVER,
                    kwargs={"pk": team.pk, "season_id": first.pk},
                )
            )

        assert response.status_code == HTTPStatus.OK
        assert "Keine frühere Saison" in response.content.decode()
        assert 'value="{}"'.format(self.annA.pk) not in response.content.decode()

    def test_post_carries_the_selection_over_and_reports_it(self):
        self.client.force_login(self.actor)
        url = reverse(
            PASSCHECK_ROSTER_LIST_FOR_SEASON,
            kwargs={"pk": self.team.pk, "season_id": self.new.pk},
        )
        with self.assertNumQueries(16):
            response = self.client.post(
                self.url, {"player": [str(self.annA.pk), str(self.bertA.pk)]}
            )

        assert response.status_code == HTTPStatus.FOUND
        assert response.url == url
        rows = Playerlist.objects.filter(team=self.team, season=self.new)
        assert rows.count() == 2
        assert rows.filter(joined_on=date.today()).count() == 2
        follow = self.client.get(url)
        assert "2 Spieler aus der Saison 2025 übernommen." in follow.content.decode()

    def test_post_skips_the_players_that_were_not_ticked(self):
        self.client.force_login(self.actor)

        with self.assertNumQueries(16):
            self.client.post(self.url, {"player": [str(self.annA.pk)]})

        rows = Playerlist.objects.filter(team=self.team, season=self.new)
        assert [row.player_id for row in rows] == [self.annA.player_id]

    def test_post_without_a_selection_reports_zero(self):
        self.client.force_login(self.actor)

        with self.assertNumQueries(13):
            response = self.client.post(self.url, {})

        assert response.status_code == HTTPStatus.FOUND
        assert Playerlist.objects.filter(team=self.team, season=self.new).count() == 0
        follow = self.client.get(response.url)
        assert "0 Spieler aus der Saison 2025 übernommen." in follow.content.decode()

    def test_post_reports_collisions_and_already_present_players(self):
        present = self._player("Anna", "Albers", 7)
        PlayerlistFactory(
            team=self.team,
            jersey_number=7,
            season=self.new,
            joined_on=date(2026, 3, 1),
            player=present.player,
        )
        second = self._player("Berta", "Bauer", 9)
        third = self._player("Carla", "Claus", 9)
        self.client.force_login(self.actor)

        with self.assertNumQueries(16):
            self.client.post(
                self.url,
                {
                    "player": [
                        str(present.pk),
                        str(second.pk),
                        str(third.pk),
                    ]
                },
            )

        with self.assertNumQueries(10):
            follow = self.client.get(
                reverse(
                    PASSCHECK_ROSTER_LIST_FOR_SEASON,
                    kwargs={"pk": self.team.pk, "season_id": self.new.pk},
                )
            )
        content = follow.content.decode()
        assert "1 Spieler aus der Saison 2025 übernommen" in content
        assert "1 waren bereits in dieser Saison" in content
        assert "1 wegen doppelter Trikotnummer nicht übernommen" in content
        assert "#9 Carla Claus" in content

    def test_post_without_a_source_season_reports_a_plain_zero(self):
        # The no-source branch of ``carryover_summary``: a team whose season has
        # no prior season has nothing to carry over, and the summary must not
        # invent a source season name.
        first = _season("Saison 2019", slug="2019")
        team = TeamFactory(name="First Season Team")
        SeasonLeagueTeam.objects.create(season=first, league=self.league).teams.add(
            team
        )
        self.client.force_login(DBSetup().create_new_user(team.name, is_staff=False))
        url = reverse(
            PASSCHECK_ROSTER_CARRYOVER,
            kwargs={"pk": team.pk, "season_id": first.pk},
        )

        with self.assertNumQueries(11):
            response = self.client.post(url, {})

        assert response.status_code == HTTPStatus.FOUND
        content = self.client.get(response.url).content.decode()
        assert "0 Spieler übernommen." in content
        assert "aus der Saison" not in content

    def test_the_wizard_is_denied_to_an_outsider(self):
        outsider = DBSetup().create_new_user("carryover-outsider", is_staff=False)
        self.client.force_login(outsider)

        with self.assertNumQueries(8):
            response = self.client.get(self.url)

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert Playerlist.objects.filter(team=self.team, season=self.new).count() == 0

    def test_an_outsider_cannot_post(self):
        outsider = DBSetup().create_new_user("carryover-outsider", is_staff=False)
        self.client.force_login(outsider)

        with self.assertNumQueries(8):
            response = self.client.post(self.url, {"player": [str(self.annA.pk)]})

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert Playerlist.objects.filter(team=self.team, season=self.new).count() == 0
        assert PlayerHistoryEntry.objects.count() == 0

    def test_staff_may_use_the_wizard_for_any_team(self):
        staff = DBSetup().create_new_user("carryover-staff", is_staff=True)
        self.client.force_login(staff)

        with self.assertNumQueries(11):
            response = self.client.get(self.url)

        assert response.status_code == HTTPStatus.OK


class TestRosterBanner(CarryoverTestBase):
    def setUp(self):
        super().setUp()
        pin_request_path_caches()
        self._player("Anna", "Albers", 7)
        self.client.force_login(self.actor)
        self.url = reverse(
            PASSCHECK_ROSTER_LIST_FOR_SEASON,
            kwargs={"pk": self.team.pk, "season_id": self.new.pk},
        )

    def test_an_empty_season_with_a_source_offers_the_carryover(self):
        with self.assertNumQueries(13):
            response = self.client.get(self.url)

        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "noch keine Spieler" in content
        assert "Spieler aus Saison 2025 übernehmen" in content
        assert (
            reverse(
                PASSCHECK_ROSTER_CARRYOVER,
                kwargs={"pk": self.team.pk, "season_id": self.new.pk},
            )
            in content
        )

    def test_a_season_with_players_shows_no_banner(self):
        PlayerlistFactory(
            team=self.team,
            jersey_number=11,
            season=self.new,
            joined_on=date(2026, 3, 1),
        )

        with self.assertNumQueries(10):
            response = self.client.get(self.url)

        assert "noch keine Spieler" not in response.content.decode()

    def test_a_season_without_a_source_shows_no_banner(self):
        first = _season("Saison 2019", slug="2019")
        team = TeamFactory(name="First Season Team")
        SeasonLeagueTeam.objects.create(season=first, league=self.league).teams.add(
            team
        )
        self.client.force_login(DBSetup().create_new_user(team.name, is_staff=False))

        with self.assertNumQueries(11):
            response = self.client.get(
                reverse(
                    PASSCHECK_ROSTER_LIST_FOR_SEASON,
                    kwargs={"pk": team.pk, "season_id": first.pk},
                )
            )

        assert "noch keine Spieler" not in response.content.decode()
