"""The roster write gates decide on the page's team (M2).

``RosterRowGate`` had no object either, so under ``rosters`` ON a team-scoped
``roster.edit``/``transfer.approve`` grant passed the view's own ``test_func``
and was then refused at league scope. These tests pin the decided object for
every row page: the team from the URL or ``playerlist.team``, the side of a
transfer the actor may act for, and the pages that stay league scope
(pass-number decision, bans).
"""

from datetime import date
from http import HTTPStatus

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import OFF, ON
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.constants import (
    ROSTER_CARRYOVER,
    ROSTER_IMPORT,
    ROSTER_PASS_NUMBER,
    ROSTER_PASS_NUMBER_DECIDE,
    ROSTER_PLAYER_CREATE,
    ROSTER_PLAYER_DELETE,
    ROSTER_PLAYER_LEAVE,
    ROSTER_PLAYER_REACTIVATE,
    ROSTER_PLAYER_TRANSFER,
    ROSTER_PLAYER_UPDATE,
)
from roster.service.pass_number_service import PassNumberService
from roster.tests.setup_factories.factories_roster import (
    PlayerlistFactory,
    PlayerlistTransferFactory,
)


@override_settings(AUTHZ_CONTEXT=True)
class RosterRowGateTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()  # league A holds X and Y, league B holds Z
        cls.entry_x = PlayerlistFactory(
            team=cls.w.x, season=cls.w.season, jersey_number=10
        )
        cls.entry_y = PlayerlistFactory(
            team=cls.w.y, season=cls.w.season, jersey_number=10
        )
        cls.team_x = cls.w.user_with(
            cls.w.x.name, preset="TEAM_ACCOUNT", team=cls.w.x
        ).user
        cls.team_y = cls.w.user_with(
            cls.w.y.name, preset="TEAM_ACCOUNT", team=cls.w.y
        ).user
        cls.la_a = cls.w.user_with("la-a", preset="LEAGUE_ADMIN", league=cls.w.a).user
        cls.system = cls.w.user_with("sys", preset="SYSTEM_ADMIN").user
        cls.outsider = User.objects.create_user("outsider")

    def setUp(self):
        set_rollout(league="all", area="rosters", mode=ON)

    def login(self, user, league=None):
        self.client.force_login(user)
        session = self.client.session
        session["active_league"] = (league or self.w.a).pk
        session.save()
        pin_request_path_caches()

    def test_player_update_decides_on_the_rows_team(self):
        self.login(self.team_x)
        with self.assertNumQueries(18):
            own = self.client.get(
                reverse(ROSTER_PLAYER_UPDATE, kwargs={"pk": self.entry_x.pk})
            )
        with self.assertNumQueries(12):
            other = self.client.get(
                reverse(ROSTER_PLAYER_UPDATE, kwargs={"pk": self.entry_y.pk})
            )
        self.login(self.la_a)
        with self.assertNumQueries(17):
            league = self.client.get(
                reverse(ROSTER_PLAYER_UPDATE, kwargs={"pk": self.entry_x.pk})
            )
        assert own.status_code == HTTPStatus.OK
        assert other.status_code == HTTPStatus.FORBIDDEN
        assert league.status_code == HTTPStatus.OK

    def test_player_create_decides_on_the_requested_team(self):
        # F10: a personal team manager adds a player to the team from ?team=
        manager = self.w.user_with("pm-x", preset="TEAM_MANAGER", team=self.w.x).user
        self.login(manager)
        url = reverse(ROSTER_PLAYER_CREATE)
        with self.assertNumQueries(11):
            own = self.client.get(url + f"?team={self.w.x.pk}")
        with self.assertNumQueries(7):
            other = self.client.get(url + f"?team={self.w.y.pk}")
        with self.assertNumQueries(23):
            created = self.client.post(
                url,
                {
                    "team": self.w.x.pk,
                    "first_name": "Neue",
                    "last_name": "Spielerin",
                    "year_of_birth": "1995",
                    "sex": "1",
                    "pass_number": "4711",
                    "jersey_number": "23",
                },
            )
        assert own.status_code == HTTPStatus.OK
        assert own.context["form"].fields["team"].initial.pk == self.w.x.pk
        assert other.status_code == HTTPStatus.FOUND
        assert other.url == reverse("roster-team-not-existent")
        assert created.status_code == HTTPStatus.FOUND
        assert (
            self.client.get(url + f"?team={self.w.x.pk}").status_code == HTTPStatus.OK
        )
        from roster.models import Playerlist

        assert Playerlist.objects.filter(
            team=self.w.x, player__person__last_name="Spielerin"
        ).exists()

    def test_player_leave_decides_on_the_rows_team(self):
        self.login(self.team_x)
        with self.assertNumQueries(11):
            own = self.client.get(
                reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": self.entry_x.pk})
            )
        with self.assertNumQueries(12):
            other = self.client.get(
                reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": self.entry_y.pk})
            )
        assert own.status_code == HTTPStatus.OK
        assert other.status_code == HTTPStatus.FORBIDDEN

    def test_player_reactivate_decides_on_the_rows_team(self):
        url_x = reverse(ROSTER_PLAYER_REACTIVATE, kwargs={"pk": self.entry_x.pk})
        url_y = reverse(ROSTER_PLAYER_REACTIVATE, kwargs={"pk": self.entry_y.pk})
        for entry in (self.entry_x, self.entry_y):
            entry.left_on = date.today()
            entry.left_reason = "other"
            entry.save(update_fields=["left_on", "left_reason"])
        self.login(self.team_x)
        with self.assertNumQueries(14):
            own = self.client.post(url_x)
        with self.assertNumQueries(12):
            other = self.client.post(url_y)
        assert own.status_code == HTTPStatus.FOUND
        assert other.status_code == HTTPStatus.FORBIDDEN

    def test_player_delete_redirects_only_for_its_team(self):
        self.login(self.team_x)
        with self.assertNumQueries(9):
            own = self.client.get(
                reverse(ROSTER_PLAYER_DELETE, kwargs={"pk": self.entry_x.pk})
            )
        with self.assertNumQueries(12):
            other = self.client.get(
                reverse(ROSTER_PLAYER_DELETE, kwargs={"pk": self.entry_y.pk})
            )
        assert own.status_code == HTTPStatus.FOUND
        assert other.status_code == HTTPStatus.FORBIDDEN

    def test_pass_number_page_decides_on_the_rows_team(self):
        self.login(self.team_x)
        with self.assertNumQueries(14):
            own = self.client.get(
                reverse(ROSTER_PASS_NUMBER, kwargs={"pk": self.entry_x.pk})
            )
        with self.assertNumQueries(12):
            other = self.client.get(
                reverse(ROSTER_PASS_NUMBER, kwargs={"pk": self.entry_y.pk})
            )
        assert own.status_code == HTTPStatus.OK
        assert other.status_code == HTTPStatus.FORBIDDEN

    def test_import_decides_on_the_team(self):
        url = lambda team: reverse(
            ROSTER_IMPORT, kwargs={"pk": team.pk, "season_id": self.w.season.pk}
        )
        self.login(self.team_x)
        with self.assertNumQueries(10):
            own = self.client.get(url(self.w.x))
        with self.assertNumQueries(13):
            other = self.client.get(url(self.w.y))
        assert own.status_code == HTTPStatus.OK
        assert other.status_code == HTTPStatus.FORBIDDEN

    def test_carryover_decides_on_the_team(self):
        url = lambda team: reverse(
            ROSTER_CARRYOVER, kwargs={"pk": team.pk, "season_id": self.w.season.pk}
        )
        self.login(self.team_x)
        with self.assertNumQueries(12):
            own = self.client.get(url(self.w.x))
        with self.assertNumQueries(13):
            other = self.client.get(url(self.w.y))
        assert own.status_code == HTTPStatus.OK
        assert other.status_code == HTTPStatus.FORBIDDEN

    def test_transfer_decides_on_the_side_the_actor_holds(self):
        PlayerlistTransferFactory(
            current_team=self.entry_x, new_team=self.w.y, season=self.w.season
        )
        url = reverse(ROSTER_PLAYER_TRANSFER, kwargs={"pk": self.entry_x.pk})
        self.login(self.team_x)
        with self.assertNumQueries(36):
            giving = self.client.get(url)
        self.login(self.team_y)
        with self.assertNumQueries(39):
            receiving = self.client.get(url)
        self.login(self.outsider)
        with self.assertNumQueries(18):
            outsider = self.client.get(url)
        assert giving.status_code == HTTPStatus.OK
        assert receiving.status_code == HTTPStatus.OK
        assert outsider.status_code == HTTPStatus.FORBIDDEN

    def test_transfer_platform_grant_keeps_the_giving_team(self):
        PlayerlistTransferFactory(
            current_team=self.entry_x, new_team=self.w.y, season=self.w.season
        )
        self.login(self.system)
        with self.assertNumQueries(37):
            response = self.client.get(
                reverse(ROSTER_PLAYER_TRANSFER, kwargs={"pk": self.entry_x.pk})
            )
        assert response.status_code == HTTPStatus.OK

    def test_transfer_without_a_pending_row_decides_on_the_giving_team(self):
        self.login(self.team_x)
        with self.assertNumQueries(20):
            response = self.client.get(
                reverse(ROSTER_PLAYER_TRANSFER, kwargs={"pk": self.entry_x.pk})
            )
        assert response.status_code == HTTPStatus.OK

    def test_create_decides_on_the_accounts_team(self):
        self.login(self.team_x)
        with self.assertNumQueries(11):
            response = self.client.get(reverse(ROSTER_PLAYER_CREATE))
        assert response.status_code == HTTPStatus.OK

    def test_create_decides_on_the_staff_team_parameter(self):
        staff = self.w.user_with("staff-admin", preset="SYSTEM_ADMIN").user
        staff.is_staff = True
        staff.save(update_fields=["is_staff"])
        self.login(staff)
        with self.assertNumQueries(12):
            response = self.client.get(
                f"{reverse(ROSTER_PLAYER_CREATE)}?team={self.w.x.pk}"
            )
        assert response.status_code == HTTPStatus.OK

    def test_the_legacy_write_stays_when_the_area_is_off(self):
        set_rollout(league="all", area="rosters", mode=OFF)
        self.login(self.team_x)
        with self.assertNumQueries(14):
            response = self.client.get(
                reverse(ROSTER_PLAYER_UPDATE, kwargs={"pk": self.entry_x.pk})
            )
        assert response.status_code == HTTPStatus.OK

    def test_delete_memoises_the_legacy_answer_when_off(self):
        set_rollout(league="all", area="rosters", mode=OFF)
        self.login(self.team_x)
        with self.assertNumQueries(6):
            response = self.client.get(
                reverse(ROSTER_PLAYER_DELETE, kwargs={"pk": self.entry_x.pk})
            )
        assert response.status_code == HTTPStatus.FOUND

    def test_pass_number_decide_stays_league_scope(self):
        request_row = PassNumberService().request_change(
            self.entry_x, number="99999", note="Wechsel", actor=self.team_x
        )
        url = reverse(ROSTER_PASS_NUMBER_DECIDE, kwargs={"pk": request_row.pk})
        self.login(self.la_a)
        with self.assertNumQueries(11):
            league = self.client.get(url)
        self.login(self.team_x)
        with self.assertNumQueries(14):
            team = self.client.get(url)
        assert league.status_code == HTTPStatus.OK
        assert team.status_code == HTTPStatus.FORBIDDEN
