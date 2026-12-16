"""Phase 6: sideline presence per gameday, written through the roster service.

Presence is a roster row (``SidelinePresence``) replaced on every PUT, never a
participation row: a sideline entry has no jersey and no ``PlayerlistGameday``.
A ban covers the sideline too -- a banned entry cannot be ticked.
"""

from datetime import date, timedelta

from django.test import TestCase
from rest_framework.test import APIClient

from core.roster_port import BannedPlayerSelected
from gamedays.models import Gameday
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import TeamFactory
from roster.models import PlayerBan, SidelinePresence, SidelineRole
from roster.service.roster_service import RosterService
from roster.tests.setup_factories.db_setup_roster import create_sideline_roles


class SidelinePresenceFixture(TestCase):
    def setUp(self):
        # --nomigrations skips 0007's role seed in CI, so seed it here.
        create_sideline_roles()
        self.team = TeamFactory(name="PresenceTeam", description="PresenceTeam")
        self.other_team = TeamFactory(name="PresenceOther", description="PresenceOther")
        self.gameday: Gameday = DBSetup().create_empty_gameday()
        self.physio = SidelineRole.objects.get(name="Physio")
        self.trainer = SidelineRole.objects.get(name="Trainer")
        from roster.tests.setup_factories.factories_roster import PlayerlistFactory

        self.physio_row = PlayerlistFactory(
            team=self.team, jersey_number=None, sideline_role=self.physio
        )
        self.trainer_row = PlayerlistFactory(
            team=self.team, jersey_number=None, sideline_role=self.trainer
        )
        self.other_row = PlayerlistFactory(
            team=self.other_team, jersey_number=None, sideline_role=self.physio
        )
        self.player_row = PlayerlistFactory(team=self.team, jersey_number=5)

    def service(self):
        return RosterService()

    def presence(self):
        return {
            row.playerlist_id: row.present
            for row in SidelinePresence.objects.filter(gameday=self.gameday)
        }

    def ban(self, row):
        return PlayerBan.objects.create(
            player=row.player,
            ban_type="disciplinary",
            start_date=self.gameday.date - timedelta(days=1),
            end_date=self.gameday.date + timedelta(days=1),
            rule_reference="§147",
        )


class TestSetSidelinePresence(SidelinePresenceFixture):
    def test_it_stores_the_present_flags(self):
        with self.assertNumQueries(6):
            self.service().set_sideline_presence(
                [self.team.pk],
                self.gameday.pk,
                [
                    {"id": self.physio_row.pk, "present": True},
                    {"id": self.trainer_row.pk, "present": False},
                ],
            )
        assert self.presence() == {
            self.physio_row.pk: True,
            self.trainer_row.pk: False,
        }

    def test_a_second_put_replaces_the_first(self):
        self.service().set_sideline_presence(
            [self.team.pk],
            self.gameday.pk,
            [
                {"id": self.physio_row.pk, "present": True},
                {"id": self.trainer_row.pk, "present": True},
            ],
        )
        with self.assertNumQueries(3):
            self.service().set_sideline_presence(
                [self.team.pk],
                self.gameday.pk,
                [{"id": self.trainer_row.pk, "present": False}],
            )
        assert self.presence() == {self.trainer_row.pk: False}

    def test_a_banned_sideline_cannot_be_ticked(self):
        self.ban(self.physio_row)
        with self.assertRaises(BannedPlayerSelected) as refused:
            self.service().set_sideline_presence(
                [self.team.pk],
                self.gameday.pk,
                [{"id": self.physio_row.pk, "present": True}],
            )
        assert "§147" in str(refused.exception)
        assert self.presence() == {}

    def test_a_banned_sideline_can_be_unticked(self):
        self.ban(self.physio_row)
        with self.assertNumQueries(3):
            self.service().set_sideline_presence(
                [self.team.pk],
                self.gameday.pk,
                [{"id": self.physio_row.pk, "present": False}],
            )
        assert self.presence() == {self.physio_row.pk: False}

    def test_another_teams_row_is_ignored(self):
        with self.assertNumQueries(2):
            self.service().set_sideline_presence(
                [self.team.pk],
                self.gameday.pk,
                [{"id": self.other_row.pk, "present": True}],
            )
        assert self.presence() == {}

    def test_a_player_row_is_not_a_sideline_entry(self):
        with self.assertNumQueries(2):
            self.service().set_sideline_presence(
                [self.team.pk],
                self.gameday.pk,
                [{"id": self.player_row.pk, "present": True}],
            )
        assert self.presence() == {}

    def test_an_empty_put_clears_the_presence(self):
        SidelinePresence.objects.create(
            playerlist=self.physio_row, gameday=self.gameday, present=True
        )
        with self.assertNumQueries(1):
            self.service().set_sideline_presence([self.team.pk], self.gameday.pk, [])
        assert self.presence() == {}

    def test_a_duplicate_id_in_the_payload_keeps_the_last_entry(self):
        # (d) a crafted payload with one id twice must not hit the unique
        # constraint; the last answer wins.
        with self.assertNumQueries(3):
            self.service().set_sideline_presence(
                [self.team.pk],
                self.gameday.pk,
                [
                    {"id": self.physio_row.pk, "present": True},
                    {"id": self.physio_row.pk, "present": False},
                ],
            )
        assert self.presence() == {self.physio_row.pk: False}


class TestGamedayReadsPresence(SidelinePresenceFixture):
    def test_the_port_row_reports_the_presence(self):
        SidelinePresence.objects.create(
            playerlist=self.physio_row, gameday=self.gameday, present=True
        )
        with self.assertNumQueries(1):
            rows = {
                row["id"]: row
                for row in self.service().roster_for_gameday(
                    self.team.pk, self.gameday.pk, on_date=self.gameday.date
                )
            }
        assert rows[self.physio_row.pk]["sideline_present"] is True
        assert rows[self.trainer_row.pk]["sideline_present"] is False

    def test_an_unticked_entry_reads_back_unticked(self):
        # B1: the row exists with present=False; the read must not report it
        # as ticked just because the row exists.
        SidelinePresence.objects.create(
            playerlist=self.physio_row, gameday=self.gameday, present=False
        )
        with self.assertNumQueries(1):
            rows = {
                row["id"]: row
                for row in self.service().roster_for_gameday(
                    self.team.pk, self.gameday.pk, on_date=self.gameday.date
                )
            }
        assert rows[self.physio_row.pk]["sideline_present"] is False

    def test_the_rest_api_serves_the_sideline_fields(self):
        from gamedays.tests.setup_factories.request_caches import (
            pin_request_path_caches,
        )

        pin_request_path_caches()
        SidelinePresence.objects.create(
            playerlist=self.physio_row, gameday=self.gameday, present=True
        )
        client = APIClient()
        client.force_authenticate(
            user=DBSetup().create_new_user("presence-staff", is_staff=True)
        )
        from django.urls import reverse

        with self.assertNumQueries(3):
            response = client.get(
                reverse(
                    "roster-api-gameday",
                    kwargs={"team_id": self.team.pk, "gameday_id": self.gameday.pk},
                )
            )
        assert response.status_code == 200
        rows = {row["id"]: row for row in response.json()}
        assert rows[self.physio_row.pk]["sideline_role_name"] == "Physio"
        assert rows[self.physio_row.pk]["sideline_present"] is True
        assert rows[self.player_row.pk]["sideline_role"] is None
