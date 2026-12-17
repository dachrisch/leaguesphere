"""Player history foundation (plan Phase 1)."""

from http import HTTPStatus
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from gamedays.models import Person
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.models import Player, PlayerHistoryEntry, Playerlist
from roster.service.history_service import RosterHistoryService
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster
from roster.constants import ROSTER_PLAYER_HISTORY


class TestRosterHistoryService(TestCase):
    def test_record_creates_an_entry(self):
        team, playerlist, _, _ = DbSetupRoster.create_playerlist_for_team()
        user = DBSetup().create_new_user("history-actor", is_staff=True)
        with self.assertNumQueries(1):
            entry = RosterHistoryService.record(
                actor=user,
                action="updated",
                player=playerlist.player,
                playerlist=playerlist,
                changes={"first_name": {"old": "Old", "new": "New"}},
            )
        assert entry.pk is not None
        assert entry.actor == user
        assert entry.action == "updated"
        assert entry.changes == {"first_name": {"old": "Old", "new": "New"}}
        assert entry.note == ""

    def test_record_defaults_changes_and_note(self):
        team, playerlist, _, _ = DbSetupRoster.create_playerlist_for_team()
        user = DBSetup().create_new_user("history-actor2", is_staff=True)
        with self.assertNumQueries(1):
            entry = RosterHistoryService.record(
                actor=user, action="created", player=playerlist.player
            )
        assert entry.changes == {}
        assert entry.note == ""
        assert entry.playerlist is None


class TestPlayerlistHistoryView(TestCase):
    def setUp(self):
        pin_request_path_caches()

    def _record(self, playerlist, actor):
        RosterHistoryService.record(
            actor=actor,
            action="created",
            player=playerlist.player,
            playerlist=playerlist,
        )
        RosterHistoryService.record(
            actor=actor,
            action="left",
            player=playerlist.player,
            playerlist=playerlist,
            note="season end",
        )

    def test_history_visible_to_team_user(self):
        team, playerlist, _, _ = DbSetupRoster.create_playerlist_for_team()
        user = DBSetup().create_new_user(team.name, is_staff=False)
        self._record(playerlist, user)
        self.client.force_login(user)
        url = reverse(ROSTER_PLAYER_HISTORY, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(10):
            response = self.client.get(url)
        assert response.status_code == HTTPStatus.OK
        # a list now (the view attaches the display rows per entry)
        assert len(response.context["entries"]) == 2
        # newest first
        assert response.context["entries"][0].action == "left"
        assert b"season end" in response.content

    def test_history_visible_to_staff(self):
        team, playerlist, _, _ = DbSetupRoster.create_playerlist_for_team()
        user = DBSetup().create_new_user("history-staff", is_staff=True)
        self._record(playerlist, user)
        self.client.force_login(user)
        url = reverse(ROSTER_PLAYER_HISTORY, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(9):
            response = self.client.get(url)
        assert response.status_code == HTTPStatus.OK

    def test_history_denied_to_outsider(self):
        team, playerlist, _, _ = DbSetupRoster.create_playerlist_for_team()
        outsider = DBSetup().create_new_user("history-outsider", is_staff=False)
        self.client.force_login(outsider)
        url = reverse(ROSTER_PLAYER_HISTORY, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(6):
            response = self.client.get(url)
        assert response.status_code == HTTPStatus.FORBIDDEN


class TestHistoryIsRecordedByViews(TestCase):
    """Create/update views append history entries."""

    def setUp(self):
        pin_request_path_caches()

    def test_create_view_records_created(self):
        from roster.constants import ROSTER_PLAYER_CREATE

        user = DBSetup().create_new_user("CreatorTeam1", is_staff=False)
        team = DBSetup().create_teams("CreatorTeam", 1)[0]
        self.client.force_login(user)
        with self.assertNumQueries(19):
            response = self.client.post(
                reverse(ROSTER_PLAYER_CREATE),
                {
                    "team": team.pk,
                    "jersey_number": 5,
                    "first_name": "Created",
                    "last_name": "Player",
                    "year_of_birth": 1990,
                    "sex": 1,
                    "pass_number": 7777777,
                },
            )
        assert response.status_code == HTTPStatus.FOUND
        playerlist = Playerlist.objects.get(team=team)
        assert PlayerHistoryEntry.objects.filter(
            player=playerlist.player, action="created"
        ).exists()

    def test_create_rolls_back_when_history_fails(self):
        from roster.constants import ROSTER_PLAYER_CREATE

        user = DBSetup().create_new_user("RollbackTeam1", is_staff=False)
        team = DBSetup().create_teams("RollbackTeam", 1)[0]
        self.client.force_login(user)
        with mock.patch(
            "roster.views.RosterHistoryService.record",
            side_effect=RuntimeError("history down"),
        ):
            with self.assertNumQueries(19):
                with self.assertRaises(RuntimeError):
                    self.client.post(
                        reverse(ROSTER_PLAYER_CREATE),
                        {
                            "team": team.pk,
                            "jersey_number": 5,
                            "first_name": "Rolled",
                            "last_name": "Back",
                            "year_of_birth": 1990,
                            "sex": 1,
                            "pass_number": 7777777,
                        },
                    )
        assert Playerlist.objects.filter(team=team).count() == 0
        assert Person.objects.count() == 0
        assert Player.objects.count() == 0

    def test_update_view_records_changed_fields_only(self):
        from roster.constants import ROSTER_PLAYER_UPDATE

        team = DBSetup().create_teams("UpdateTeam", 1)[0]
        user = DBSetup().create_new_user(team.name, is_staff=False)
        DbSetupRoster.create_playerlist_for_team(team)
        playerlist = Playerlist.objects.filter(team=team).first()
        self.client.force_login(user)
        # +2: the league lookup and marker permission decision on the update form
        with self.assertNumQueries(26):
            response = self.client.post(
                reverse(ROSTER_PLAYER_UPDATE, kwargs={"pk": playerlist.pk}),
                {
                    "team": team.pk,
                    "jersey_number": playerlist.jersey_number,
                    "first_name": "Changed",
                    "last_name": playerlist.player.person.last_name,
                    "year_of_birth": playerlist.player.person.year_of_birth,
                    "sex": playerlist.player.person.sex,
                    "pass_number": playerlist.player.pass_number,
                },
            )
        assert response.status_code == HTTPStatus.FOUND
        entry = PlayerHistoryEntry.objects.filter(
            player=playerlist.player, action="updated"
        ).get()
        assert set(entry.changes.keys()) == {"first_name"}
        assert entry.changes["first_name"]["new"] == "Changed"
