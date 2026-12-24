"""Roster management analytics read only roster tables and history.

The endpoint is query-flat, ETag guarded and never exposes notes, pass
numbers or other personal data.
"""

import json
from datetime import date, datetime, time, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from access.service.rollout import set_rollout
from access.tests.world import World
from gamedays.models import Gameresult, Season, SeasonLeagueTeam
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from passcheck.models import PasscheckVerification
from roster.models import (
    PassNumberChangeRequest,
    PlayerBan,
    PlayerHistoryEntry,
    Playerlist,
    PlayerlistGameday,
    PlayerlistTransfer,
    SidelinePresence,
    SidelineRole,
)
from roster.service.history_service import RosterHistoryService
from roster.tests.setup_factories.factories_roster import PlayerFactory

URL = "/api/journey/roster-management-stats/"
ADOPTION_URL = "/api/journey/events/adoption/"
# Filled in with the service; keeping it in one place makes every query
# assertion a flatness guard.
EXPECTED_QUERIES = 13


def _playerlist(
    team,
    season,
    *,
    jersey=1,
    player=None,
    sideline_role=None,
    left_on=None,
    joined_on=None,
):
    player = player or PlayerFactory(pass_number="123456789")
    data = {
        "team": team,
        "player": player,
        "jersey_number": None if sideline_role else jersey,
        "sideline_role": sideline_role,
        "season": season,
        "left_on": left_on,
    }
    if joined_on is not None:
        data["joined_on"] = joined_on
    return Playerlist.objects.create(**data)


def _history(playerlist, action, *, at=None, note="", changes=None):
    entry = RosterHistoryService.record(
        actor=None,
        action=action,
        player=playerlist.player,
        playerlist=playerlist,
        changes=changes or {},
        note=note,
    )
    if at is not None:
        PlayerHistoryEntry.objects.filter(pk=entry.pk).update(created_at=at)
    return entry


def _transfer(current_team, new_team, *, season, status, at, decided_after=None):
    transfer = PlayerlistTransfer.objects.create(
        current_team=current_team,
        new_team=new_team,
        season=season,
        status=status,
    )
    approval_date = at + decided_after if decided_after is not None else None
    PlayerlistTransfer.objects.filter(pk=transfer.pk).update(
        created_at=at, approval_date=approval_date
    )
    transfer.refresh_from_db()
    return transfer


def _request(playerlist, *, kind, status, at, decided_after=None):
    fields = {
        "pass_number": {"requested_number": "654321"},
        "jersey_number": {"requested_jersey_number": 7},
        "markers": {"requested_foreigner_marker": True},
    }[kind]
    request = PassNumberChangeRequest.objects.create(
        player=playerlist.player,
        playerlist=playerlist,
        status=status,
        note="secret-request-note",
        **fields,
    )
    decided_at = at + decided_after if decided_after is not None else None
    PassNumberChangeRequest.objects.filter(pk=request.pk).update(
        created_at=at, decided_at=decided_at
    )
    request.refresh_from_db()
    return request


def _now_minus(**kwargs):
    return timezone.now() - timedelta(**kwargs)


def _adoption_zeros():
    return {
        "active_teams": 0,
        "roster_changes": 0,
        "transfers_decided": 0,
        "transfer_approval_rate": 0.0,
        "requests_decided": 0,
        "request_approval_rate": 0.0,
        "bans_recorded": 0,
        "season_carryovers": 0,
        "imports": 0,
    }


def _funnel_zeros():
    return {
        "pending": 0,
        "approved": 0,
        "rejected": 0,
        "decided": 0,
        "approval_rate": 0.0,
        "median_decision_hours": None,
    }


def _request_zeros():
    def kind_zeros():
        return {"submitted": 0, **_funnel_zeros()}

    return {
        "submitted": 0,
        "pending": 0,
        "approved": 0,
        "rejected": 0,
        "decided": 0,
        "approval_rate": 0.0,
        "median_decision_hours": None,
        "by_kind": {
            "pass_number": kind_zeros(),
            "jersey_number": kind_zeros(),
            "markers": kind_zeros(),
        },
    }


class RosterManagementStatsBase(TestCase):
    def setUp(self):
        pin_request_path_caches()
        self.year = date.today().year
        self.season = Season.objects.create(name=str(self.year))
        self.league = LeagueFactory(name="Roster League")
        self.other_league = LeagueFactory(name="Other League")
        self.team_a = TeamFactory(name="Roster Team A", description="Roster Team A")
        self.team_b = TeamFactory(name="Roster Team B", description="Roster Team B")
        self.team_c = TeamFactory(name="Roster Team C", description="Roster Team C")
        registration = SeasonLeagueTeam.objects.create(
            season=self.season, league=self.league
        )
        registration.teams.add(self.team_a, self.team_b)
        other_registration = SeasonLeagueTeam.objects.create(
            season=self.season, league=self.other_league
        )
        other_registration.teams.add(self.team_c)
        self.staff = User.objects.create_user("roster-staff", is_staff=True)
        self.client = APIClient()
        self.client.force_authenticate(self.staff)

    def get(self, **params):
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.client.get(URL, params)
        return response


class RosterManagementStatsZeroStateTests(RosterManagementStatsBase):
    def test_empty_data_returns_zero_filled_windows_and_readiness(self):
        SeasonLeagueTeam.objects.all().delete()
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.client.get(URL)

        assert response.status_code == 200
        data = response.json()
        assert data["season"] == str(self.year)
        assert set(data["windows"]) == {"30"}
        for window in data["windows"].values():
            assert window["adoption"] == _adoption_zeros()
            assert window["transfers"] == _funnel_zeros()
            assert window["requests"] == _request_zeros()
            assert window["bans"] == {
                "created": 0,
                "active": 0,
                "lifted": 0,
                "transfer_bans": 0,
            }
            assert window["sideline"] == {
                "selected_presences": 0,
                "gamedays_with_sideline": 0,
                "gamedays_with_passcheck": 0,
                "gameday_rate": 0.0,
            }
            assert window["by_league"] == []
        assert data["readiness"] == {
            "registered_teams": 0,
            "teams_with_active_players": 0,
            "active_player_rows": 0,
            "sideline_entries": 0,
            "teams_with_sideline_entries": 0,
            "participating_teams": 0,
            "teams_with_gameday_selection": 0,
            "player_coverage_rate": 0.0,
            "gameday_selection_rate": 0.0,
        }

    def test_registered_leagues_without_activity_are_zero_filled(self):
        empty_league = LeagueFactory(name="Empty League")
        SeasonLeagueTeam.objects.create(season=self.season, league=empty_league)

        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.client.get(URL)
        data = response.json()

        assert data["readiness"]["registered_teams"] == 3
        entries = data["windows"]["30"]["by_league"]
        assert len(entries) == 3
        for entry in entries:
            assert entry["adoption"] == _adoption_zeros()
            assert entry["transfers"] == _funnel_zeros()
            assert entry["requests"] == _request_zeros()
            assert entry["bans"]["created"] == 0
            assert entry["sideline"]["gamedays_with_sideline"] == 0
        empty_entry = next(
            entry for entry in entries if entry["league_id"] == empty_league.pk
        )
        assert empty_entry["league_name"] == "Empty League"

    def test_subset_days_and_invalid_days(self):
        response = self.get(days="30")
        assert response.status_code == 200
        assert set(response.json()["windows"]) == {"30"}

        with self.assertNumQueries(2):
            invalid = self.client.get(URL, {"days": "12"})
            invalid_alpha = self.client.get(URL, {"days": "abc"})
        assert invalid.status_code == 400
        assert "days" in invalid.json()
        assert invalid_alpha.status_code == 400


class RosterManagementAdoptionTests(RosterManagementStatsBase):
    def setUp(self):
        super().setUp()
        team_a_row = _playerlist(self.team_a, self.season, jersey=1)
        team_b_row = _playerlist(self.team_b, self.season, jersey=2)
        _history(team_a_row, "created", at=_now_minus(days=2), note="secret-note")
        _history(team_b_row, "updated", at=_now_minus(days=3))
        _history(team_a_row, "left", at=_now_minus(days=10))
        _history(team_b_row, "reactivated", at=_now_minus(days=40))
        _history(team_a_row, "imported", at=_now_minus(days=2))
        _history(team_a_row, "imported", at=_now_minus(days=2))
        _history(team_b_row, "season_carried_over", at=_now_minus(days=35))
        _history(team_b_row, "season_carried_over", at=_now_minus(days=35))

    def test_adoption_counts_windows_runs_and_privacy(self):
        response = self.get(days="7,30,90")
        assert response.status_code == 200
        data = response.json()

        seven = data["windows"]["7"]["adoption"]
        assert seven["active_teams"] == 2
        assert seven["roster_changes"] == 2
        assert seven["imports"] == 1
        assert seven["season_carryovers"] == 0

        thirty = data["windows"]["30"]["adoption"]
        assert thirty["roster_changes"] == 3
        assert thirty["imports"] == 1
        assert thirty["season_carryovers"] == 0

        ninety = data["windows"]["90"]["adoption"]
        assert ninety["active_teams"] == 2
        assert ninety["roster_changes"] == 4
        assert ninety["season_carryovers"] == 1
        assert ninety["imports"] == 1

        body = response.content.decode()
        assert "secret-note" not in body
        assert "123456789" not in body
        assert "Roster Team A" not in body


class RosterManagementTransferTests(RosterManagementStatsBase):
    def setUp(self):
        super().setUp()
        self.source = _playerlist(self.team_a, self.season, jersey=1)
        self.other = _playerlist(self.team_b, self.season, jersey=2)
        _transfer(
            self.source,
            self.team_b,
            season=self.season,
            status="pending",
            at=_now_minus(days=2),
        )
        _transfer(
            self.source,
            self.team_b,
            season=self.season,
            status="approved",
            at=_now_minus(days=5),
            decided_after=timedelta(hours=2),
        )
        _transfer(
            self.other,
            self.team_c,
            season=self.season,
            status="rejected",
            at=_now_minus(days=10),
            decided_after=timedelta(hours=6),
        )
        _transfer(
            self.source,
            self.team_b,
            season=self.season,
            status="approved",
            at=_now_minus(days=40),
            decided_after=timedelta(hours=10),
        )

    def test_transfer_funnel_rates_and_median_latency(self):
        data = self.get(days="7,30,90").json()

        seven = data["windows"]["7"]["transfers"]
        assert seven["pending"] == 1
        assert seven["approved"] == 1
        assert seven["rejected"] == 0
        assert seven["decided"] == 1
        assert seven["approval_rate"] == 100.0
        assert seven["median_decision_hours"] == 2.0

        thirty = data["windows"]["30"]["transfers"]
        assert thirty["pending"] == 1
        assert thirty["approved"] == 1
        assert thirty["rejected"] == 1
        assert thirty["decided"] == 2
        assert thirty["approval_rate"] == 50.0
        assert thirty["median_decision_hours"] == 4.0

        ninety = data["windows"]["90"]["transfers"]
        assert ninety["approved"] == 2
        assert ninety["rejected"] == 1
        assert ninety["decided"] == 3
        assert ninety["approval_rate"] == 66.7
        assert ninety["median_decision_hours"] == 6.0

        adoption = data["windows"]["30"]["adoption"]
        assert adoption["transfers_decided"] == 2
        assert adoption["transfer_approval_rate"] == 50.0


class RosterManagementRequestTests(RosterManagementStatsBase):
    def setUp(self):
        super().setUp()
        rows = [
            _playerlist(self.team_a, self.season, jersey=index) for index in range(1, 6)
        ]
        _request(
            rows[0],
            kind="pass_number",
            status="approved",
            at=_now_minus(days=3),
            decided_after=timedelta(hours=1),
        )
        _request(
            rows[1],
            kind="pass_number",
            status="rejected",
            at=_now_minus(days=12),
            decided_after=timedelta(hours=3),
        )
        _request(rows[2], kind="jersey_number", status="pending", at=_now_minus(days=2))
        _request(
            rows[3],
            kind="markers",
            status="approved",
            at=_now_minus(days=1),
            decided_after=timedelta(hours=2),
        )
        _request(
            rows[4],
            kind="markers",
            status="rejected",
            at=_now_minus(days=8),
            decided_after=timedelta(hours=4),
        )

    def test_request_funnel_split_by_kind_and_latency(self):
        data = self.get(days="7,30").json()

        seven = data["windows"]["7"]["requests"]
        assert seven["submitted"] == 3
        assert seven["pending"] == 1
        assert seven["approved"] == 2
        assert seven["rejected"] == 0
        assert seven["decided"] == 2
        assert seven["approval_rate"] == 100.0
        assert seven["median_decision_hours"] == 1.5
        assert seven["by_kind"]["pass_number"]["submitted"] == 1
        assert seven["by_kind"]["pass_number"]["median_decision_hours"] == 1.0
        assert seven["by_kind"]["jersey_number"]["pending"] == 1
        assert seven["by_kind"]["jersey_number"]["median_decision_hours"] is None
        assert seven["by_kind"]["markers"]["approved"] == 1
        assert seven["by_kind"]["markers"]["median_decision_hours"] == 2.0

        thirty = data["windows"]["30"]["requests"]
        assert thirty["submitted"] == 5
        assert thirty["pending"] == 1
        assert thirty["approved"] == 2
        assert thirty["rejected"] == 2
        assert thirty["decided"] == 4
        assert thirty["approval_rate"] == 50.0
        assert thirty["median_decision_hours"] == 2.5
        assert thirty["by_kind"]["pass_number"]["approval_rate"] == 50.0
        assert thirty["by_kind"]["pass_number"]["median_decision_hours"] == 2.0
        assert thirty["by_kind"]["jersey_number"]["submitted"] == 1
        assert thirty["by_kind"]["markers"]["rejected"] == 1
        assert thirty["by_kind"]["markers"]["median_decision_hours"] == 3.0

        adoption = data["windows"]["30"]["adoption"]
        assert adoption["requests_decided"] == 4
        assert adoption["request_approval_rate"] == 50.0

    def test_request_matching_multiple_kinds_counts_in_each(self):
        PassNumberChangeRequest.objects.all().delete()
        row = _playerlist(self.team_a, self.season, jersey=20)
        request = PassNumberChangeRequest.objects.create(
            player=row.player,
            playerlist=row,
            requested_number="11111",
            requested_jersey_number=9,
            requested_foreigner_marker=True,
            note="secret-combined-note",
        )
        PassNumberChangeRequest.objects.filter(pk=request.pk).update(
            created_at=_now_minus(days=1),
            status="approved",
            decided_at=_now_minus(hours=2),
        )

        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.client.get(URL, {"days": "7"})
        body = response.content.decode()
        assert "secret-combined-note" not in body
        assert "11111" not in body
        by_kind = response.json()["windows"]["7"]["requests"]["by_kind"]
        assert by_kind["pass_number"]["submitted"] == 1
        assert by_kind["jersey_number"]["submitted"] == 1
        assert by_kind["markers"]["submitted"] == 1


class RosterManagementBanTests(RosterManagementStatsBase):
    def setUp(self):
        super().setUp()
        self.row = _playerlist(self.team_a, self.season, jersey=1)
        transfer = _transfer(
            self.row,
            self.team_b,
            season=self.season,
            status="approved",
            at=_now_minus(days=5),
        )
        active = PlayerBan.objects.create(
            player=self.row.player,
            ban_type="disciplinary",
            start_date=date.today(),
        )
        lifted = PlayerBan.objects.create(
            player=self.row.player,
            ban_type="disciplinary",
            start_date=date.today(),
        )
        transfer_ban = PlayerBan.objects.create(
            player=self.row.player,
            ban_type="transfer",
            transfer=transfer,
            start_date=date.today(),
        )
        old = PlayerBan.objects.create(
            player=self.row.player,
            ban_type="disciplinary",
            start_date=date.today(),
        )
        PlayerBan.objects.filter(pk=active.pk).update(created_at=_now_minus(days=2))
        PlayerBan.objects.filter(pk=lifted.pk).update(
            created_at=_now_minus(days=2),
            lifted_at=_now_minus(days=1),
        )
        PlayerBan.objects.filter(pk=transfer_ban.pk).update(
            created_at=_now_minus(days=5)
        )
        PlayerBan.objects.filter(pk=old.pk).update(
            created_at=_now_minus(days=40),
            lifted_at=_now_minus(days=35),
        )

    def test_ban_counts_and_transfer_ban_link(self):
        data = self.get(days="7,30,90").json()

        seven = data["windows"]["7"]["bans"]
        assert seven == {
            "created": 3,
            "active": 2,
            "lifted": 1,
            "transfer_bans": 1,
        }
        assert data["windows"]["30"]["bans"] == seven
        ninety = data["windows"]["90"]["bans"]
        assert ninety == {
            "created": 4,
            "active": 2,
            "lifted": 2,
            "transfer_bans": 1,
        }
        assert data["windows"]["7"]["adoption"]["bans_recorded"] == 3
        assert data["windows"]["90"]["adoption"]["bans_recorded"] == 4


class RosterManagementSidelineTests(RosterManagementStatsBase):
    def setUp(self):
        super().setUp()
        self.role, _created = SidelineRole.objects.get_or_create(name="Trainer")
        self.sideline_a = _playerlist(self.team_a, self.season, sideline_role=self.role)
        self.sideline_b = _playerlist(self.team_b, self.season, sideline_role=self.role)
        g1 = GamedayFactory(
            date=date.today() - timedelta(days=2),
            season=self.season,
            league=self.league,
        )
        g2 = GamedayFactory(
            date=date.today() - timedelta(days=3),
            season=self.season,
            league=self.league,
        )
        g3 = GamedayFactory(
            date=date.today() - timedelta(days=10),
            season=self.season,
            league=self.league,
        )
        g4 = GamedayFactory(
            date=date.today() - timedelta(days=20),
            season=self.season,
            league=self.league,
        )
        g5 = GamedayFactory(
            date=date.today() - timedelta(days=40),
            season=self.season,
            league=self.league,
        )
        for gameday, entry, present in [
            (g1, self.sideline_a, True),
            (g2, self.sideline_a, False),
            (g3, self.sideline_b, True),
            (g5, self.sideline_a, True),
        ]:
            SidelinePresence.objects.create(
                playerlist=entry, gameday=gameday, present=present
            )
        for gameday, team in [
            (g1, self.team_a),
            (g2, self.team_a),
            (g3, self.team_b),
            (g4, self.team_b),
        ]:
            PasscheckVerification.objects.create(
                user=self.staff,
                official_name="Ref",
                team=team,
                gameday=gameday,
            )

    def test_sideline_selection_compared_to_passcheck_gamedays(self):
        data = self.get(days="7,30,90").json()

        assert data["windows"]["7"]["sideline"] == {
            "selected_presences": 1,
            "gamedays_with_sideline": 1,
            "gamedays_with_passcheck": 2,
            "gameday_rate": 50.0,
        }
        assert data["windows"]["30"]["sideline"] == {
            "selected_presences": 2,
            "gamedays_with_sideline": 2,
            "gamedays_with_passcheck": 4,
            "gameday_rate": 50.0,
        }
        assert data["windows"]["90"]["sideline"] == {
            "selected_presences": 3,
            "gamedays_with_sideline": 3,
            "gamedays_with_passcheck": 4,
            "gameday_rate": 75.0,
        }


class RosterManagementReadinessTests(RosterManagementStatsBase):
    def setUp(self):
        super().setUp()
        role, _created = SidelineRole.objects.get_or_create(name="Physio")
        self.team_a_player = _playerlist(self.team_a, self.season, jersey=1)
        _playerlist(self.team_a, self.season, jersey=2)
        _playerlist(self.team_a, self.season, sideline_role=role)
        self.team_b_player = _playerlist(self.team_b, self.season, jersey=1)
        self.legacy = _playerlist(
            self.team_b,
            None,
            jersey=2,
            joined_on=date(self.year, 3, 1),
        )
        _playerlist(
            self.team_b,
            self.season,
            jersey=3,
            left_on=date.today(),
        )
        _playerlist(
            self.team_c,
            None,
            jersey=1,
            joined_on=date(self.year - 1, 3, 1),
        )
        self.gameday = GamedayFactory(
            date=date.today() - timedelta(days=1),
            season=self.season,
            league=self.league,
        )
        gameinfo = GameinfoFactory(gameday=self.gameday)
        for team in (self.team_a, self.team_b, self.team_c):
            GameresultFactory(gameinfo=gameinfo, team=team)
        PlayerlistGameday.objects.create(
            playerlist=self.team_a_player,
            gameday=self.gameday,
            gameday_jersey=1,
        )
        PlayerlistGameday.objects.create(
            playerlist=self.legacy,
            gameday=self.gameday,
            gameday_jersey=2,
        )

    def test_season_readiness_coverage_rates_and_legacy_scope(self):
        data = self.get().json()

        assert data["readiness"] == {
            "registered_teams": 3,
            "teams_with_active_players": 2,
            "active_player_rows": 4,
            "sideline_entries": 1,
            "teams_with_sideline_entries": 1,
            "participating_teams": 3,
            "teams_with_gameday_selection": 2,
            "player_coverage_rate": 66.7,
            "gameday_selection_rate": 66.7,
        }

    def test_league_filter_by_pk_or_name_and_unknown_league(self):
        by_pk = self.get(league=str(self.league.pk)).json()
        assert by_pk["readiness"]["registered_teams"] == 2
        assert by_pk["readiness"]["active_player_rows"] == 4
        assert [
            entry["league_id"] for entry in by_pk["windows"]["30"]["by_league"]
        ] == [self.league.pk]

        by_name = self.get(league="Roster League").json()
        assert by_name["windows"]["30"]["by_league"][0]["league_name"] == (
            "Roster League"
        )

        other = self.get(league="Other League").json()
        assert other["readiness"]["registered_teams"] == 1
        assert [
            entry["league_id"] for entry in other["windows"]["30"]["by_league"]
        ] == [self.other_league.pk]

        with self.assertNumQueries(3):
            response = self.client.get(URL, {"league": "does-not-exist"})
        unknown = response.json()
        assert unknown["readiness"]["registered_teams"] == 0
        assert unknown["readiness"]["active_player_rows"] == 0
        assert unknown["windows"]["30"]["by_league"] == []

    def test_season_resolution_numeric_and_contains_and_unknown(self):
        decoy = Season.objects.create(name="decoy")
        special = Season.objects.create(name="Special Season")
        Season.objects.filter(pk=decoy.pk).update(name=f"Cup {special.pk}")
        winter = Season.objects.create(name="Winter 2026")

        by_pk = self.get(season=str(special.pk)).json()
        assert by_pk["season"] == "Special Season"
        assert by_pk["readiness"]["registered_teams"] == 0

        by_contains = self.get(season="Winter").json()
        assert by_contains["season"] == winter.name

        Season.objects.create(name="Cup 9999")
        numeric_name_only = self.get(season="9999").json()
        assert numeric_name_only["season"] == "Cup 9999"

        with self.assertNumQueries(2):
            response = self.client.get(URL, {"season": "does-not-exist"})
        unknown = response.json()
        assert unknown["season"] is None
        assert unknown["readiness"]["registered_teams"] == 0
        assert unknown["windows"]["30"]["by_league"] == []

    def test_hostile_numeric_filters_never_500(self):
        # ``'²'`` is isdigit() but not isdecimal(); 5000 digits overflow int().
        with self.assertNumQueries(2):
            season = self.client.get(URL, {"season": "²"})
        assert season.status_code == 200
        assert season.json()["season"] is None
        assert season.json()["readiness"]["registered_teams"] == 0

        with self.assertNumQueries(2):
            huge_season = self.client.get(URL, {"season": "9" * 5000})
        assert huge_season.status_code == 200
        assert huge_season.json()["season"] is None

        with self.assertNumQueries(3):
            league = self.client.get(URL, {"league": "²"})
        assert league.status_code == 200
        assert league.json()["windows"]["30"]["by_league"] == []

        with self.assertNumQueries(3):
            huge_league = self.client.get(URL, {"league": "9" * 5000})
        assert huge_league.status_code == 200
        assert huge_league.json()["windows"]["30"]["by_league"] == []


class RosterManagementReadinessScopeTests(RosterManagementStatsBase):
    def test_unregistered_team_players_do_not_inflate_coverage(self):
        SeasonLeagueTeam.objects.all().delete()
        registration = SeasonLeagueTeam.objects.create(
            season=self.season, league=self.league
        )
        registration.teams.add(self.team_a)
        _playerlist(self.team_a, self.season, jersey=1)
        _playerlist(self.team_b, self.season, jersey=1)
        role, _created = SidelineRole.objects.get_or_create(name="Coach")
        _playerlist(self.team_b, self.season, sideline_role=role)

        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.client.get(URL, {"days": "30"})
        data = response.json()

        assert data["readiness"]["registered_teams"] == 1
        assert data["readiness"]["teams_with_active_players"] == 1
        assert data["readiness"]["active_player_rows"] == 1
        assert data["readiness"]["teams_with_sideline_entries"] == 0
        assert data["readiness"]["sideline_entries"] == 0
        assert data["readiness"]["player_coverage_rate"] == 100.0


class RosterManagementEtagTests(RosterManagementStatsBase):
    def test_etag_304_and_invalidation_on_roster_change(self):
        row = _playerlist(self.team_a, self.season, jersey=1)
        first = self.get()
        etag = first.headers["ETag"]
        assert first.status_code == 200
        assert etag

        with self.assertNumQueries(EXPECTED_QUERIES):
            cached = self.client.get(URL, HTTP_IF_NONE_MATCH=etag)
        assert cached.status_code == 304
        assert cached.content == b""

        _history(row, "updated", at=_now_minus(days=1))
        with self.assertNumQueries(EXPECTED_QUERIES):
            fresh = self.client.get(URL, HTTP_IF_NONE_MATCH=etag)
        assert fresh.status_code == 200
        assert fresh.headers["ETag"] != etag
        assert fresh.json()["windows"]["30"]["adoption"]["roster_changes"] == 1

    def test_weak_and_listed_validators_return_304(self):
        etag = self.get().headers["ETag"]

        for validator in (f"W/{etag}", f'"x", {etag}'):
            with self.subTest(validator=validator):
                with self.assertNumQueries(EXPECTED_QUERIES):
                    cached = self.client.get(URL, HTTP_IF_NONE_MATCH=validator)
                assert cached.status_code == 304
                assert cached.headers["ETag"] == etag
                assert cached.content == b""

    def test_weak_and_listed_validators_go_stale_on_roster_change(self):
        row = _playerlist(self.team_a, self.season, jersey=1)
        etag = self.get().headers["ETag"]
        _history(row, "updated", at=_now_minus(days=1))

        for validator in (f"W/{etag}", f'"x", {etag}'):
            with self.subTest(validator=validator):
                with self.assertNumQueries(EXPECTED_QUERIES):
                    fresh = self.client.get(URL, HTTP_IF_NONE_MATCH=validator)
                assert fresh.status_code == 200
                assert fresh.headers["ETag"] != etag


class RosterManagementPermissionTests(RosterManagementStatsBase):
    # query-assertion-exempt: permission gating; query flatness is asserted in test_query_count_is_flat_with_data_volume
    def test_anonymous_and_regular_are_refused(self):
        self.client.force_authenticate(None)
        assert self.client.get(URL).status_code in (401, 403)

        regular = User.objects.create_user("roster-regular")
        self.client.force_authenticate(regular)
        refused = self.client.get(URL)
        assert refused.status_code == 403
        assert "detail" in refused.json()

    # query-assertion-exempt: platform rollout permission gating; query flatness is asserted in test_query_count_is_flat_with_data_volume
    def test_platform_switch_requires_analytics_read(self):
        world = World()
        sysadmin = world.user_with("roster-sysadmin", preset="SYSTEM_ADMIN").user
        reader = world.user_with("roster-reader", action="analytics.read").user
        set_rollout(league="all", area="misc", mode="on")

        assert self.client.get(URL).status_code == 403

        self.client.force_authenticate(reader)
        assert self.client.get(URL).status_code == 200

        self.client.force_authenticate(sysadmin)
        assert self.client.get(URL).status_code == 200


class RosterManagementQueryCountTests(RosterManagementStatsBase):
    def _add_data(self, start, count):
        rows = []
        for index in range(start, start + count):
            team = TeamFactory(
                name=f"Volume Team {index}", description=f"Volume Team {index}"
            )
            row = _playerlist(team, self.season, jersey=index % 90)
            rows.append(row)
            _history(row, "created", at=_now_minus(days=1))
            _request(
                row,
                kind="pass_number",
                status="pending",
                at=_now_minus(days=1),
            )
            PlayerBan.objects.create(
                player=row.player,
                ban_type="disciplinary",
                start_date=date.today(),
            )
        return rows

    def test_query_count_is_flat_with_data_volume(self):
        rows = self._add_data(0, 2)
        first = self.get(days="7,30,90")
        assert first.status_code == 200

        self._add_data(2, 30)
        second = self.get(days="7,30,90")
        assert second.status_code == 200
        assert (
            second.json()["windows"]["7"]["adoption"]["roster_changes"]
            > first.json()["windows"]["7"]["adoption"]["roster_changes"]
        )
        assert len(rows) == 2


class AdoptionRosterCardTests(RosterManagementStatsBase):
    # query-assertion-exempt: adoption endpoint integration; roster query flatness is asserted in test_query_count_is_flat_with_data_volume
    def test_adoption_does_not_duplicate_the_roster_section(self):
        response = self.client.get(ADOPTION_URL)
        assert response.status_code == 200
        assert "roster" not in response.json()

    def test_roster_adoption_has_no_fabricated_opens_metric(self):
        row = _playerlist(self.team_a, self.season, jersey=1)
        _history(row, "created", at=_now_minus(days=2))

        adoption = self.get(days="30").json()["windows"]["30"]["adoption"]

        # Page opens are an accepted v1 omission: the roster UI emits no open
        # event, so the payload reports no "opens" figure instead of faking one.
        assert "opens" not in adoption
