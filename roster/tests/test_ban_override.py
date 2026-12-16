"""Staff override and lift of a ban (plan Phase 4)."""

from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from gamedays.tests.setup_factories.db_setup import DBSetup
from roster.constants import ROSTER_BAN_LIFT, ROSTER_BAN_OVERRIDE
from roster.models import PlayerBan
from roster.service.transfer_ban_service import TransferBanService
from roster.service.transfer_service import TransferService
from roster.tests.setup_factories.ban_setup import create_ban_scenario

DAYS = [date(2030, 1, 10), date(2030, 1, 20), date(2030, 2, 1), date(2030, 2, 10)]


class BanOverrideFixture(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("staff-user", is_staff=True)
        self.scenario = create_ban_scenario(receiving_dates=DAYS)
        TransferService(
            self.scenario.roster_row, self.scenario.receiving_team, user=self.staff
        ).league_approve()
        self.ban = PlayerBan.objects.get(transfer=self.scenario.transfer)
        self.url = reverse(ROSTER_BAN_OVERRIDE, kwargs={"pk": self.ban.pk})
        # warm the per-process middleware caches (db guard + maintenance
        # config) so every exact query count below is independent of test order
        self.client.get(reverse("roster-transfer-list"))


class TestBanOverride(BanOverrideFixture):
    def test_staff_override_sets_the_end_and_the_note(self):
        self.client.force_login(self.staff)
        # the GET warms the per-process middleware caches, so the POST count is
        # the same whether this test runs alone or after its neighbours
        self.client.get(self.url)
        with self.assertNumQueries(13):
            response = self.client.post(
                self.url,
                {"end_date": "2030-01-15", "note": "Härtefall: Jugendspieler"},
            )
        assert response.status_code == 302
        self.ban.refresh_from_db()
        assert self.ban.end_date == date(2030, 1, 15)
        assert self.ban.note == "Härtefall: Jugendspieler"
        history = self.scenario.player.history.get(action="ban_overridden")
        assert history.note == "Härtefall: Jugendspieler"
        assert history.changes["end"] == "2030-01-15"

    def test_override_is_reflected_in_the_quote_and_the_badge(self):
        self.ban.end_date = date(2030, 1, 15)
        self.ban.note = "Härtefall"
        self.ban.save(update_fields=["end_date", "note"])
        quote = TransferBanService(self.scenario.transfer).quote()
        assert quote.overridden is True
        assert quote.ban_end == date(2030, 1, 15)

    def test_the_note_is_mandatory(self):
        self.client.force_login(self.staff)
        with self.assertNumQueries(11):
            response = self.client.post(
                self.url, {"end_date": "2030-01-15", "note": ""}
            )
        assert response.status_code == 200
        self.ban.refresh_from_db()
        assert self.ban.end_date is None

    def test_the_end_date_is_mandatory(self):
        self.client.force_login(self.staff)
        with self.assertNumQueries(11):
            response = self.client.post(self.url, {"end_date": "", "note": "x"})
        assert response.status_code == 200
        self.ban.refresh_from_db()
        assert self.ban.end_date is None

    def test_a_team_account_may_not_override(self):
        team = self.scenario.receiving_team
        DBSetup().create_new_user(team.name)
        team_user = User.objects.get(username=team.name)
        self.client.force_login(team_user)
        with self.assertNumQueries(7):
            response = self.client.get(self.url)
        assert response.status_code == 403

    def test_an_anonymous_user_is_redirected_to_login(self):
        with self.assertNumQueries(4):
            response = self.client.get(self.url)
        assert response.status_code == 302
        assert "/login" in response["Location"]

    def test_an_unknown_ban_is_a_404(self):
        self.client.force_login(self.staff)
        with self.assertNumQueries(4):
            response = self.client.get(
                reverse(ROSTER_BAN_OVERRIDE, kwargs={"pk": 999999})
            )
        assert response.status_code == 404

    def test_a_league_admin_may_override_with_rbac_on(self):
        from access.models import Grant, SYSTEM
        from access.service.rollout import seed_rows, set_rollout
        from core.authz import ON
        from gamedays.tests.setup_factories.request_caches import (
            pin_request_path_caches,
        )

        seed_rows()
        admin = User.objects.create_user("rbac-la")
        Grant.objects.grant(
            admin, preset="LEAGUE_ADMIN", league=self.scenario.league, by=SYSTEM
        )
        set_rollout(league="all", area="rosters", mode=ON)
        self.client.force_login(admin)
        pin_request_path_caches()
        with self.assertNumQueries(13):
            response = self.client.get(self.url)
        assert response.status_code == 200


class TestBanLift(BanOverrideFixture):
    def test_staff_lift_ends_the_ban(self):
        self.client.force_login(self.staff)
        # warm the per-process middleware caches like the override test
        self.client.get(reverse("roster-transfer-list"))
        url = reverse(ROSTER_BAN_LIFT, kwargs={"pk": self.ban.pk})
        with self.assertNumQueries(13):
            response = self.client.post(url)
        assert response.status_code == 302
        self.ban.refresh_from_db()
        assert self.ban.lifted_at is not None
        assert self.scenario.player.history.filter(action="ban_lifted").count() == 1

    def test_lift_is_idempotent(self):
        self.ban.lifted_at = timezone.now()
        self.ban.save(update_fields=["lifted_at"])
        self.client.force_login(self.staff)
        url = reverse(ROSTER_BAN_LIFT, kwargs={"pk": self.ban.pk})
        with self.assertNumQueries(9):
            self.client.post(url)
        assert self.scenario.player.history.filter(action="ban_lifted").count() == 0

    def test_lift_requires_post(self):
        self.client.force_login(self.staff)
        url = reverse(ROSTER_BAN_LIFT, kwargs={"pk": self.ban.pk})
        with self.assertNumQueries(8):
            response = self.client.get(url)
        assert response.status_code == 405

    def test_a_team_account_may_not_lift(self):
        team = self.scenario.receiving_team
        DBSetup().create_new_user(team.name)
        self.client.force_login(User.objects.get(username=team.name))
        url = reverse(ROSTER_BAN_LIFT, kwargs={"pk": self.ban.pk})
        with self.assertNumQueries(7):
            response = self.client.post(url)
        assert response.status_code == 403


class TestBanLeagueResolution(BanOverrideFixture):
    def test_a_ban_without_a_transfer_uses_the_players_team_league(self):
        ban = PlayerBan.objects.create(
            player=self.scenario.player,
            ban_type="disciplinary",
            transfer=None,
            start_date=date(2030, 1, 1),
        )
        self.client.force_login(self.staff)
        with self.assertNumQueries(11):
            response = self.client.get(
                reverse(ROSTER_BAN_OVERRIDE, kwargs={"pk": ban.pk})
            )
        assert response.status_code == 200

    def test_a_transfer_without_a_season_falls_back_to_the_current_league(self):
        transfer = self.scenario.transfer
        transfer.season = None
        transfer.save(update_fields=["season"])
        self.scenario.roster_row.season = None
        self.scenario.roster_row.save(update_fields=["season"])
        self.ban.refresh_from_db()
        self.client.force_login(self.staff)
        with self.assertNumQueries(12):
            response = self.client.get(self.url)
        assert response.status_code == 200
