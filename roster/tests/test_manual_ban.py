"""Staff-set manual disciplinary bans (plan Phase 7).

The ban model, the query and the passcheck enforcement exist since Phases 4/5;
this phase adds the staff side: set a ban with a note from the roster, lift it,
and keep both in the player's history.
"""

from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core import roster_port
from gamedays.tests.setup_factories.db_setup import DBSetup
from roster.constants import (
    ROSTER_BAN_CREATE,
    ROSTER_BAN_LIFT,
    ROSTER_LIST_FOR_SEASON,
    ROSTER_TRANSFER_LIST,
)
from roster.models import PlayerBan
from roster.tests.setup_factories.ban_setup import create_ban_scenario

TODAY = timezone.localdate()
END = TODAY + timedelta(days=14)


class ManualBanFixture(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("ban-staff", is_staff=True)
        self.scenario = create_ban_scenario(season_name="2025", season_started=False)
        self.row = self.scenario.roster_row
        self.player = self.scenario.player
        self.team = self.scenario.source_team
        self.season = self.scenario.season
        self.url = reverse(ROSTER_BAN_CREATE, kwargs={"pk": self.row.pk})
        self.roster_url = reverse(
            ROSTER_LIST_FOR_SEASON,
            kwargs={"pk": self.team.pk, "season_id": self.season.pk},
        )
        # warm the per-process middleware caches (db guard + maintenance
        # config) so every exact query count below is independent of test order
        self.client.get(reverse(ROSTER_TRANSFER_LIST))

    def post(self, **overrides):
        data = {
            "start_date": TODAY.isoformat(),
            "end_date": END.isoformat(),
            "rule_reference": "§147",
            "note": "Tätlichkeit",
        }
        data.update(overrides)
        return self.client.post(self.url, data)


class TestManualBanCreate(ManualBanFixture):
    def test_staff_creates_a_ban_with_a_note_and_history(self):
        self.client.force_login(self.staff)
        self.client.get(self.roster_url)  # warm the per-process caches
        with self.assertNumQueries(12):
            response = self.post()
        assert response.status_code == 302
        assert response["Location"] == self.roster_url
        ban = PlayerBan.objects.get(player=self.player)
        assert ban.ban_type == "disciplinary"
        assert ban.transfer is None
        assert ban.start_date == TODAY
        assert ban.end_date == END
        assert ban.rule_reference == "§147"
        assert ban.note == "Tätlichkeit"
        assert ban.created_by == self.staff
        assert ban.lifted_at is None
        entry = self.player.history.get(action="ban_set")
        assert entry.playerlist_id == self.row.pk
        assert entry.note == "Tätlichkeit"
        assert entry.changes == {
            "ban_type": "disciplinary",
            "rule": "§147",
            "end": END.isoformat(),
        }

    def test_the_note_is_mandatory(self):
        self.client.force_login(self.staff)
        with self.assertNumQueries(9):
            response = self.post(note="")
        assert response.status_code == 200
        assert not PlayerBan.objects.filter(player=self.player).exists()
        assert not self.player.history.filter(action="ban_set").exists()

    def test_the_end_must_not_precede_the_start(self):
        self.client.force_login(self.staff)
        with self.assertNumQueries(9):
            response = self.post(end_date=(TODAY - timedelta(days=1)).isoformat())
        assert response.status_code == 200
        assert "end_date" in response.context["form"].errors
        assert not PlayerBan.objects.filter(player=self.player).exists()

    def test_the_start_defaults_to_today(self):
        self.client.force_login(self.staff)
        with self.assertNumQueries(9):
            response = self.client.get(self.url)
        assert response.status_code == 200
        assert response.context["form"].initial["start_date"] == TODAY

    def test_a_team_account_may_not_create(self):
        DBSetup().create_new_user(self.team.name)
        self.client.force_login(User.objects.get(username=self.team.name))
        with self.assertNumQueries(6):
            response = self.client.get(self.url)
        assert response.status_code == 403

    def test_an_anonymous_user_is_redirected_to_login(self):
        with self.assertNumQueries(3):
            response = self.client.get(self.url)
        assert response.status_code == 302
        assert "/login" in response["Location"]

    def test_an_unknown_row_is_a_404(self):
        self.client.force_login(self.staff)
        with self.assertNumQueries(4):
            response = self.client.get(
                reverse(ROSTER_BAN_CREATE, kwargs={"pk": 999999})
            )
        assert response.status_code == 404

    def test_a_league_admin_may_create_with_rbac_on(self):
        from access.models import Grant, SYSTEM
        from access.service.rollout import seed_rows, set_rollout
        from core.authz import ON
        from gamedays.tests.setup_factories.request_caches import (
            pin_request_path_caches,
        )

        seed_rows()
        admin = User.objects.create_user("rbac-ban-admin")
        Grant.objects.grant(
            admin, preset="LEAGUE_ADMIN", league=self.scenario.league, by=SYSTEM
        )
        set_rollout(league="all", area="rosters", mode=ON)
        self.client.force_login(admin)
        pin_request_path_caches()
        with self.assertNumQueries(11):
            response = self.client.get(self.url)
        assert response.status_code == 200


class TestManualBanEnforcement(ManualBanFixture):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.staff)
        self.post()

    def test_the_ban_blocks_the_player_through_the_port(self):
        with self.assertNumQueries(1):
            bans = roster_port.active_bans(
                self.team.pk, TODAY, player_ids=[self.player.pk]
            )
        assert self.player.pk in bans
        assert "§147" in bans[self.player.pk]

    def test_lift_restores_the_player_and_records_history(self):
        ban = PlayerBan.objects.get(player=self.player)
        with self.assertNumQueries(13):
            response = self.client.post(reverse(ROSTER_BAN_LIFT, kwargs={"pk": ban.pk}))
        assert response.status_code == 302
        ban.refresh_from_db()
        assert ban.lifted_at is not None
        with self.assertNumQueries(1):
            bans = roster_port.active_bans(
                self.team.pk, TODAY, player_ids=[self.player.pk]
            )
        assert bans == {}
        assert self.player.history.filter(action="ban_lifted").count() == 1


class TestManualBanOnRosterPage(ManualBanFixture):
    def test_the_row_shows_the_ban_and_the_staff_actions(self):
        self.client.force_login(self.staff)
        self.post()
        self.client.get(self.roster_url)  # warm the per-process caches
        with self.assertNumQueries(14):
            response = self.client.get(self.roster_url)
        body = response.content.decode()
        assert response.status_code == 200
        assert "Gesperrt" in body
        assert "Tätlichkeit" in body
        assert "Aufheben" in body
        assert "Anpassen" in body
        assert (
            reverse(
                ROSTER_BAN_CREATE,
                kwargs={"pk": self.row.pk, "season_id": self.season.pk},
            )
            in body
        )

    def test_the_transfer_list_still_renders(self):
        self.client.force_login(self.staff)
        self.client.get(reverse(ROSTER_TRANSFER_LIST))  # warm the caches
        with self.assertNumQueries(15):
            response = self.client.get(reverse(ROSTER_TRANSFER_LIST))
        assert response.status_code == 200
