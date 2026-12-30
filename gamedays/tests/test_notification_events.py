"""Notification events for team leave/rename and team applications."""

import datetime

import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from access.tests.world import World
from gamedays.models import Gameday
from gamedays.service import team_application_service as service
from gamedays.service.team_leave_rename_service import (
    approve_team_leave_rename_request,
    create_team_leave_rename_request,
    reject_team_leave_rename_request,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from league_table.models import LeagueSeasonConfig
from notifications.models import EmailDelivery, EmailPreference, Notification


@pytest.fixture(autouse=True)
def _pin_caches(db):
    pin_request_path_caches()


def _open_window(world):
    LeagueSeasonConfig.objects.create(
        league=world.a, season=world.season, allow_teams_to_apply=True
    )
    now = timezone.now()
    Gameday.objects.filter(pk=world.gd.pk).update(
        application_opens_at=now - datetime.timedelta(hours=1),
        application_closes_at=now + datetime.timedelta(hours=1),
    )
    return Gameday.objects.select_related("league", "season").get(pk=world.gd.pk)


class TestTeamLeaveRenameNotifications:
    @pytest.mark.django_db
    def test_request_and_approval_flow(self, django_assert_num_queries):
        world = World()
        admin = User.objects.create_user(
            "team-admin", email="admin@example.org", is_staff=True
        )
        requester = User.objects.create_user("requester", email="req@example.org")
        today = timezone.localdate()
        with django_assert_num_queries(12):
            row = create_team_leave_rename_request(
                world.x,
                requester,
                new_name="X New",
                new_description="X New",
                reason="rename",
                effective_date=today,
            )
        notifications = Notification.objects.filter(
            kind="team.leave_rename_requested",
            subject=f"teamleaverenamerequest:{row.pk}",
        )
        assert [n.user for n in notifications] == [admin]
        assert notifications.get().url == f"/teammanager/team-leave/{row.pk}/"
        assert EmailDelivery.objects.filter(
            kind="team.leave_rename_requested",
            recipient_email="admin@example.org",
            status=EmailDelivery.RECORDED,
        ).exists()

        with django_assert_num_queries(21):
            approve_team_leave_rename_request(row, admin)
        notifications.get().refresh_from_db()
        assert notifications.get().read_at is not None
        result = Notification.objects.get(
            kind="team.leave_rename_approved", user=requester
        )
        assert result.read_at is None
        assert result.params == {"team": "X"}

    @pytest.mark.django_db
    def test_rejection_notifies_the_requester(self, django_assert_num_queries):
        world = World()
        admin = User.objects.create_user("team-admin", is_staff=True)
        requester = User.objects.create_user("requester")
        row = create_team_leave_rename_request(
            world.x,
            requester,
            new_name="X New",
            new_description="X New",
            reason="rename",
            effective_date=timezone.localdate(),
        )
        with django_assert_num_queries(11):
            reject_team_leave_rename_request(row, admin, note="no")
        assert Notification.objects.filter(
            kind="team.leave_rename_rejected", user=requester
        ).exists()
        assert not Notification.objects.filter(
            kind="team.leave_rename_requested", read_at__isnull=True
        ).exists()


class TestTeamApplicationNotifications:
    @pytest.mark.django_db
    def test_apply_notifies_organisers_and_withdraw_resolves(
        self, django_assert_num_queries
    ):
        world = World()
        window = _open_window(world)
        admin = User.objects.create_user("organiser", email="orga@example.org")
        Grant.objects.grant(admin, preset="LEAGUE_ADMIN", league=world.a, by=SYSTEM)
        set_rollout(league=world.a, area="gamedays", mode="on")
        actor = User.objects.create_user("team-manager")

        with django_assert_num_queries(12):
            application = service.apply(window, world.x, user=actor)
        notification = Notification.objects.get(
            kind="gameday.team_application_created",
            subject=f"teamapplication:{application.pk}",
        )
        assert notification.user == admin
        assert notification.read_at is None
        assert notification.url == (f"/gamedays/gameday/{window.pk}/applications/")
        assert notification.params == {"team": "X", "gameday": "gd"}
        assert (
            Notification.objects.filter(kind="gameday.team_application_created").count()
            == 1
        )
        assert not EmailDelivery.objects.exists()

        with django_assert_num_queries(8):
            assert service.withdraw(window, world.x) == 1
        notification.refresh_from_db()
        assert notification.read_at is not None

        EmailPreference.objects.create(user=admin, category="gameday", enabled=True)
        (EmailPreference.objects.get(user=admin)).enabled = True
        (EmailPreference.objects.get(user=admin)).save(update_fields=["enabled"])
        with django_assert_num_queries(13):
            service.apply(window, world.y)
        delivery = EmailDelivery.objects.get(kind="gameday.team_application_created")
        assert delivery.recipient_email == "orga@example.org"

    @pytest.mark.django_db
    def test_duplicate_application_is_refused_without_second_notification(
        self, django_assert_num_queries
    ):
        world = World()
        window = _open_window(world)
        admin = User.objects.create_user("organiser")
        Grant.objects.grant(admin, preset="LEAGUE_ADMIN", league=world.a, by=SYSTEM)
        set_rollout(league=world.a, area="gamedays", mode="on")
        service.apply(window, world.x)
        with django_assert_num_queries(9):
            with pytest.raises(service.DuplicateApplicationError):
                service.apply(window, world.x)
        assert (
            Notification.objects.filter(kind="gameday.team_application_created").count()
            == 1
        )
