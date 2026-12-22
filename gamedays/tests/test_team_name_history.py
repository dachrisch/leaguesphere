"""Team name history and historical name resolution (#3266)."""

from datetime import date, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db.models import Max
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from gamedays.api.tests.test_snapshot import LOC_MEM_CACHES, SNAPSHOT_URL
from gamedays.models import Team, TeamNameHistory
from gamedays.service.team_name_history import (
    find_team_by_description,
    former_name_entries,
    former_names_for,
    former_names_from_rows,
    history_by_team_ids,
    team_display_name_as_of,
    team_display_name_as_of_rows,
    team_name_as_of,
    team_name_as_of_rows,
    team_short_name_as_of,
    team_short_name_as_of_rows,
    team_short_name_matches,
    validate_effective_date,
    validate_name_history,
)
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameresultFactory,
    GameinfoFactory,
    TeamFactory,
)


def make_history(team, **kwargs):
    data = {
        "team": team,
        "description": kwargs.pop("description", "Old Name"),
        "name": kwargs.pop("name", "Old"),
        "valid_from": kwargs.pop("valid_from", None),
        "valid_until": kwargs.pop("valid_until", date(2027, 1, 1)),
    }
    data.update(kwargs)
    return TeamNameHistory.objects.create(**data)


class TeamNameHistoryResolverTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.team = TeamFactory(
            name="Team BA",
            description="Team BA",
            display_name="Team BA Brand",
        )
        make_history(
            cls.team,
            description="Team A",
            name="A",
            display_name="Team A Brand",
            valid_from=None,
            valid_until=date(2027, 1, 1),
        )

    # query-assertion-exempt: resolver truth table over fixture data
    def test_no_history_row_falls_back_to_current_fields_for_every_date(self):
        other = TeamFactory(name="No History", description="No History")
        assert team_name_as_of(other, date(1990, 1, 1)) == "No History"
        assert team_name_as_of(other, date(2030, 1, 1)) == "No History"
        assert team_display_name_as_of(other, date(2030, 1, 1)) == "No History"
        assert team_short_name_as_of(other, date(2030, 1, 1)) == "No History"

    # query-assertion-exempt: resolver truth table over fixture data
    def test_half_open_validity_window_boundaries(self):
        assert team_name_as_of(self.team, date(2026, 12, 31)) == "Team A"
        assert team_name_as_of(self.team, date(2027, 1, 1)) == "Team BA"
        assert team_name_as_of(self.team, date(1990, 1, 1)) == "Team A"
        assert team_name_as_of(self.team, date(2030, 1, 1)) == "Team BA"

    # query-assertion-exempt: resolver truth table over fixture data
    def test_display_name_and_short_name_resolve_as_of(self):
        assert team_display_name_as_of(self.team, date(2026, 6, 1)) == ("Team A Brand")
        assert team_display_name_as_of(self.team, date(2027, 6, 1)) == ("Team BA Brand")
        assert team_short_name_as_of(self.team, date(2026, 6, 1)) == "A"
        assert team_short_name_as_of(self.team, date(2027, 6, 1)) == "Team BA"

    # query-assertion-exempt: resolver truth table over fixture data
    def test_former_names_are_newest_first_and_exclude_current(self):
        assert former_names_for(self.team) == ["Team A"]
        other = TeamFactory(name="Fresh", description="Fresh")
        assert former_names_for(other) == []

    # query-assertion-exempt: one prefetch query + no per-team resolver query
    def test_prefetched_history_avoids_per_team_queries(self):
        TeamFactory(name="Other", description="Other")
        teams = list(
            Team.objects.filter(pk=self.team.pk).prefetch_related("name_history")
        )
        with self.assertNumQueries(0):
            assert team_name_as_of(teams[0], date(2026, 1, 1)) == "Team A"
            assert team_name_as_of(teams[0], date(2027, 1, 1)) == "Team BA"

    # query-assertion-exempt: single lookup contract
    def test_find_team_by_description_resolves_current_and_alias(self):
        assert find_team_by_description("Team BA") == self.team
        assert find_team_by_description("Team A") == self.team
        assert find_team_by_description("Missing") is None

    # query-assertion-exempt: single lookup contract
    def test_find_team_by_description_prefers_current_over_alias(self):
        other = TeamFactory(name="Alias Owner", description="Alias Owner")
        make_history(other, description="Team BA", valid_until=date(2026, 1, 1))
        assert find_team_by_description("Team BA") == self.team

    # query-assertion-exempt: resolver truth table over fixture data
    def test_helpers_handle_none_empty_and_missing_values(self):
        assert former_names_for(None) == []
        assert former_name_entries(None) == []
        assert team_name_as_of(None, date(2026, 1, 1)) == ""
        assert team_short_name_as_of(None, date(2026, 1, 1)) == ""
        assert team_display_name_as_of(None, date(2026, 1, 1)) == ""
        assert team_name_as_of(self.team, None) == "Team BA"
        assert history_by_team_ids([]) == {}
        assert find_team_by_description("") is None
        assert team_short_name_matches(None, "A") is False
        assert team_short_name_matches(self.team, "Team BA") is True
        assert team_short_name_matches(self.team, "") is False
        assert team_short_name_matches(self.team, "A") is True
        assert team_short_name_matches(self.team, "Missing") is False

    # query-assertion-exempt: resolver truth table over fixture data
    def test_row_helpers_cover_missing_windows_and_blank_fields(self):
        before = TeamNameHistory(
            team=self.team,
            description="Old",
            name="O",
            valid_from=date(2020, 1, 1),
            valid_until=date(2021, 1, 1),
        )
        assert team_name_as_of_rows("Current", [before], date(2019, 1, 1)) == "Current"
        blank_name = TeamNameHistory(
            team=self.team,
            description="Old",
            name="",
            valid_from=None,
            valid_until=date(2025, 1, 1),
        )
        assert (
            team_short_name_as_of_rows("Current", [blank_name], date(2024, 1, 1))
            == "Current"
        )
        named = TeamNameHistory(
            team=self.team,
            description="Old",
            name="Old",
            valid_from=None,
            valid_until=date(2025, 1, 1),
        )
        assert team_short_name_as_of_rows("Current", [named], date(2024, 1, 1)) == "Old"
        no_display = TeamNameHistory(
            team=self.team,
            description="Old Full",
            display_name="",
            valid_from=None,
            valid_until=date(2025, 1, 1),
        )
        assert (
            team_display_name_as_of_rows("", "Current", [no_display], date(2024, 1, 1))
            == "Old Full"
        )
        assert team_display_name_as_of_rows("", "Current", [], date(2024, 1, 1)) == (
            "Current"
        )
        rows = [
            TeamNameHistory(description="", valid_until=date(2024, 1, 1)),
            TeamNameHistory(description="Team A", valid_until=date(2023, 1, 1)),
            TeamNameHistory(description="Team A", valid_until=date(2022, 1, 1)),
        ]
        assert former_names_from_rows("Team A", rows) == []
        same = TeamFactory(name="Same", description="Same")
        make_history(
            same, description="Same", name="Same", valid_until=date(2025, 1, 1)
        )
        assert former_names_for(same) == []


class TeamNameHistoryValidationTest(TestCase):
    def setUp(self):
        self.team = TeamFactory(name="Valid Team", description="Valid Team")
        self.today = timezone.localdate()

    # query-assertion-exempt: validation outcome
    def test_rejects_future_effective_date(self):
        with pytest.raises(ValidationError):
            validate_effective_date(self.team, self.today + timedelta(days=1))
        validate_effective_date(self.team, self.today)

    # query-assertion-exempt: validation outcome
    def test_rejects_effective_date_not_after_existing_rename(self):
        previous = self.today - timedelta(days=1)
        make_history(
            self.team,
            description="Old",
            valid_until=previous,
        )
        with pytest.raises(ValidationError):
            validate_effective_date(self.team, previous)
        with pytest.raises(ValidationError):
            validate_effective_date(self.team, previous - timedelta(days=1))
        validate_effective_date(self.team, self.today)

    # query-assertion-exempt: validation outcome
    def test_rejects_overlapping_windows(self):
        rows = [
            TeamNameHistory(
                team=self.team,
                description="A",
                valid_from=date(2024, 1, 1),
                valid_until=date(2025, 1, 1),
            ),
            TeamNameHistory(
                team=self.team,
                description="B",
                valid_from=date(2024, 12, 1),
                valid_until=date(2026, 1, 1),
            ),
        ]
        with pytest.raises(ValidationError):
            validate_name_history(rows)

    # query-assertion-exempt: validation outcome
    def test_rejects_gapped_windows(self):
        rows = [
            TeamNameHistory(
                team=self.team,
                description="A",
                valid_from=None,
                valid_until=date(2025, 1, 1),
            ),
            TeamNameHistory(
                team=self.team,
                description="B",
                valid_from=date(2025, 1, 2),
                valid_until=date(2026, 1, 1),
            ),
        ]
        with pytest.raises(ValidationError):
            validate_name_history(rows)

    # query-assertion-exempt: validation outcome
    def test_rejects_inverted_or_empty_window_and_second_null_start(self):
        with pytest.raises(ValidationError):
            validate_name_history(
                [
                    TeamNameHistory(
                        team=self.team,
                        description="A",
                        valid_from=date(2025, 1, 1),
                        valid_until=date(2025, 1, 1),
                    )
                ]
            )
        with pytest.raises(ValidationError):
            validate_name_history(
                [
                    TeamNameHistory(
                        team=self.team,
                        description="A",
                        valid_from=None,
                        valid_until=date(2025, 1, 1),
                    ),
                    TeamNameHistory(
                        team=self.team,
                        description="B",
                        valid_from=None,
                        valid_until=date(2026, 1, 1),
                    ),
                ]
            )

    # query-assertion-exempt: validation outcome
    def test_accepts_contiguous_windows(self):
        validate_name_history(
            [
                TeamNameHistory(
                    team=self.team,
                    description="A",
                    valid_from=None,
                    valid_until=date(2025, 1, 1),
                ),
                TeamNameHistory(
                    team=self.team,
                    description="B",
                    valid_from=date(2025, 1, 1),
                    valid_until=date(2026, 1, 1),
                ),
            ]
        )

    # query-assertion-exempt: validation outcome
    def test_model_clean_checks_window(self):
        row = TeamNameHistory(
            team=self.team,
            description="A",
            valid_from=date(2025, 1, 1),
            valid_until=date(2024, 1, 1),
        )
        with pytest.raises(ValidationError):
            row.full_clean()

    # query-assertion-exempt: validation outcome
    def test_rejects_missing_effective_date_and_future_history_row(self):
        with pytest.raises(ValidationError):
            validate_effective_date(self.team, None)
        validate_effective_date(None, self.today)
        with pytest.raises(ValidationError):
            validate_name_history(
                [
                    TeamNameHistory(
                        team=self.team,
                        description="Future",
                        valid_until=self.today + timedelta(days=1),
                    )
                ]
            )


@override_settings(CACHES=LOC_MEM_CACHES)
class TeamNameHistorySnapshotTest(APITestCase):
    def setUp(self):
        from django.core.cache import caches

        caches["snapshot"].clear()
        caches["default"].clear()
        self.team = TeamFactory(name="Team BA", description="Team BA")
        self.other = TeamFactory(name="Other", description="Other")
        gameday = GamedayFactory()
        game = GameinfoFactory(gameday=gameday, officials=self.team)
        GameresultFactory(gameinfo=game, team=self.team, isHome=True, fh=6, sh=0)
        GameresultFactory(gameinfo=game, team=self.other, isHome=False, fh=0, sh=0)

    # query-assertion-exempt: snapshot contract; query budget pinned below
    def test_teams_map_exposes_former_names_additively(self):
        history = make_history(
            self.team,
            description="Team A",
            name="A",
            display_name="Team A Brand",
            valid_from=date(2020, 1, 1),
            valid_until=date(2027, 1, 1),
        )
        response = self.client.get(SNAPSHOT_URL, {"include": "teams"})
        assert response.status_code == status.HTTP_200_OK
        team = response.data["teams"][str(self.team.pk)]
        # existing fields stay unchanged
        assert team["description"] == "Team BA"
        assert team["name"] == "Team BA"
        assert "display_name" in team
        assert team["former_names"] == [
            {
                "description": "Team A",
                "name": "A",
                "display_name": "Team A Brand",
                "valid_from": "2020-01-01",
                "valid_until": "2027-01-01",
            }
        ]
        assert response.data["teams"][str(self.other.pk)]["former_names"] == []

    # query-assertion-exempt: ETag freshness contract
    def test_history_change_changes_teams_etag_even_without_team_edit(self):
        from django.core.cache import caches

        etag = self.client.get(SNAPSHOT_URL, {"include": "teams"})["ETag"]
        history = make_history(
            self.team, description="Team A", valid_until=date(2027, 1, 1)
        )
        TeamNameHistory.objects.filter(pk=history.pk).update(
            updated_at=timezone.now() + timedelta(seconds=5)
        )
        caches["snapshot"].clear()
        response = self.client.get(
            SNAPSHOT_URL,
            {"include": "teams"},
            HTTP_IF_NONE_MATCH=etag,
        )
        assert response.status_code == status.HTTP_200_OK
        assert TeamNameHistory.objects.aggregate(latest=Max("updated_at"))["latest"]

    # query-assertion-exempt: snapshot contract; query budget pinned below
    def test_build_game_log_handles_game_without_results(self):
        from gamedays.api.snapshot import build_game_log

        gameday = GamedayFactory()
        game = GameinfoFactory(gameday=gameday, officials=self.team)
        payload = build_game_log(game)
        assert payload["home"]["id"] is None
        assert payload["away"]["id"] is None

    # query-assertion-exempt: flat query count is asserted against a growing scope
    def test_teams_map_query_count_is_flat_with_history(self):
        from django.core.cache import caches
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from gamedays.tests.setup_factories.request_caches import (
            pin_request_path_caches,
        )

        def count_queries():
            caches["snapshot"].clear()
            with CaptureQueriesContext(connection) as ctx:
                response = self.client.get(SNAPSHOT_URL, {"include": "games,teams"})
            assert response.status_code == status.HTTP_200_OK
            return len(ctx)

        make_history(self.team, description="Team A", valid_until=date(2027, 1, 1))
        pin_request_path_caches()
        small = count_queries()
        for index in range(3):
            extra = TeamFactory(name=f"Extra {index}", description=f"Extra {index}")
            make_history(
                extra,
                description=f"Former Extra {index}",
                valid_until=date(2027, 1, 1),
            )
            gameday = GamedayFactory()
            game = GameinfoFactory(gameday=gameday, officials=self.team)
            GameresultFactory(gameinfo=game, team=extra, isHome=True, fh=1, sh=0)
            GameresultFactory(gameinfo=game, team=self.other, isHome=False, fh=0, sh=0)
        assert count_queries() == small


class TeamDirectoryFormerNamesTest(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.team = TeamFactory(name="Team BA", description="Team BA")
        make_history(
            cls.team, description="Team A", name="Team A", valid_until=date(2027, 1, 1)
        )
        cls.other = TeamFactory(name="Other", description="Other")

    # query-assertion-exempt: payload contract
    def test_team_payload_exposes_former_names_and_keeps_existing_fields(self):
        response = self.client.get("/api/teams/")
        item = next(
            row for row in response.json()["results"] if row["id"] == self.team.pk
        )
        assert item["description"] == "Team BA"
        assert item["former_names"] == [
            {
                "description": "Team A",
                "name": "Team A",
                "display_name": "",
                "valid_from": None,
                "valid_until": "2027-01-01",
            }
        ]

    # query-assertion-exempt: search contract
    def test_team_search_matches_former_name(self):
        response = self.client.get("/api/teams/", {"search": "Team A"})
        ids = [row["id"] for row in response.json()["results"]]
        assert self.team.pk in ids
        assert self.other.pk not in ids

    # query-assertion-exempt: search contract
    def test_team_search_still_matches_current_name_and_description(self):
        assert self.client.get("/api/teams/", {"search": "Team BA"}).json()["results"]

    # query-assertion-exempt: snapshot contract
    def test_snapshot_game_result_uses_short_name_valid_on_gameday(self):
        from datetime import date

        from django.core.cache import caches
        from gamedays.api.tests.test_snapshot import LOC_MEM_CACHES

        gameday = GamedayFactory(date=date(2026, 5, 1))
        game = GameinfoFactory(gameday=gameday, officials=self.team)
        GameresultFactory(gameinfo=game, team=self.team, isHome=True)
        GameresultFactory(gameinfo=game, team=self.other, isHome=False)
        caches["snapshot"].clear()
        with override_settings(CACHES=LOC_MEM_CACHES):
            response = self.client.get(SNAPSHOT_URL, {"include": "games"})
        results = response.data["gamedays"][0]["games"][0]["results"]
        names = {row["team_id"]: row["team_name"] for row in results}
        assert names[self.team.pk] == "Team A"

    # query-assertion-exempt: admin search contract
    def test_admin_team_search_matches_former_name(self):
        from django.contrib.auth.models import User

        admin = User.objects.create_superuser("former-admin", password="x")
        self.client.force_login(admin)
        response = self.client.get("/admin/gamedays/team/", {"q": "Team A"})
        assert response.status_code == 200
        content = response.content.decode()
        assert "Team BA" in content
        assert "Other" not in content

    # query-assertion-exempt: search field configuration contract
    def test_league_admin_team_search_includes_history(self):
        from access.league_admin import TeamAdmin as LeagueTeamAdmin

        assert "name_history__description" in LeagueTeamAdmin.search_fields
        assert "name_history__name" in LeagueTeamAdmin.search_fields
