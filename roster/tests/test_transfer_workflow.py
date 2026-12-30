"""Two-sided transfer workflow (plan Phase 3, D26; Liga-only since 2026-12-16).

The service's operations and their state machine, exercised end to end:
release -> Liga approval moves the player, reject moves nothing, a second
transfer is allowed, and the player's games/history aggregate across the old
and the new roster row.
"""

from datetime import date
from unittest import mock

from django.contrib.auth.models import User
from django.db.models import QuerySet
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueRulesetFactory,
    LeagueSeasonConfigFactory,
)
from roster.constants import ROSTER_PLAYER_HISTORY
from notifications.models import EmailDelivery, Notification
from notifications.rendering import render
from roster.models import PlayerHistoryEntry, Playerlist, PlayerlistTransfer
from roster.service.roster_service import RosterService
from roster.service.transfer_service import (
    TransferAlreadyPending,
    TransferNotPending,
    TransferReleaseNotConfirmed,
    TransferService,
    TransferSourceInactive,
)
from roster.tests.setup_factories.factories_roster import (
    PlayerlistFactory,
    PlayerlistGamedayFactory,
)


class TransferWorkflowFixture(TestCase):
    def setUp(self):
        self.league = LeagueFactory(name="Transfer League")
        self.season = SeasonFactory(name="2026")
        self.giving_team = TeamFactory(name="Giving Team", description="Giving Team")
        self.receiving_team = TeamFactory(
            name="Receiving Team", description="Receiving Team"
        )
        SeasonLeagueTeamFactory(
            season=self.season,
            league=self.league,
            teams=[self.receiving_team],
        )
        self.config = LeagueSeasonConfigFactory(
            league=self.league,
            season=self.season,
            staff_notification_email="liga@example.org",
        )
        self.entry = PlayerlistFactory(
            team=self.giving_team, season=self.season, jersey_number=7
        )
        self.sender = DBSetup().create_new_user("transfer-sender")
        self.receiver = DBSetup().create_new_user("transfer-receiver")
        self.league_admin = DBSetup().create_new_user(
            "transfer-league-admin", is_staff=True
        )

    def service(self, user=None, note=None, entry=None, new_team=None):
        return TransferService(
            entry or self.entry,
            new_team or self.receiving_team,
            user=user or self.sender,
            note=note,
        )

    def released(self, note=None):
        return self.service(note=note).initiate(confirmed=True)


class TestInitiate(TransferWorkflowFixture):
    def test_release_requires_the_landesverband_confirmation(self):
        with self.assertNumQueries(1):
            with self.assertRaises(TransferReleaseNotConfirmed):
                self.service().initiate(confirmed=False)
            assert PlayerlistTransfer.objects.count() == 0

    def test_release_stamps_the_sending_side(self):
        with self.assertNumQueries(19):
            transfer = self.released(note="LV informiert")
        assert transfer.status == "pending"
        assert transfer.team_confirmed_at is not None
        assert transfer.initiated_by == self.sender
        assert transfer.season == self.season
        assert transfer.release_note == "LV informiert"
        assert transfer.current_team == self.entry
        assert transfer.new_team == self.receiving_team

    # query-assertion-exempt: asserts the recorded side effects, not a budget
    def test_release_records_history_and_a_notification(self):
        transfer = self.released()
        history = PlayerHistoryEntry.objects.get(
            action="transfer_release_confirmed", player=self.entry.player
        )
        assert history.get_action_display() == "Transfer initialisiert"
        notification = Notification.objects.get(kind="roster.transfer_requested")
        assert notification.user_id == self.league_admin.pk
        assert notification.subject == f"playerlisttransfer:{transfer.pk}"
        assert notification.read_at is None
        assert notification.url == reverse("roster-transfer-list")
        rendered = render(notification.kind, notification.params)
        assert "Giving Team" in rendered.body
        assert "Receiving Team" in rendered.body
        delivery = EmailDelivery.objects.get(kind="roster.transfer_requested")
        assert delivery.recipient_email == "liga@example.org"
        assert delivery.status == EmailDelivery.RECORDED
        assert delivery.notification_id is None

    # query-assertion-exempt: asserts the recorded side effects, not a budget
    def test_without_a_configured_address_the_notification_is_kept_as_no_recipient(
        self,
    ):
        self.config.staff_notification_email = ""
        self.config.save(update_fields=["staff_notification_email"])
        self.released()
        assert Notification.objects.filter(kind="roster.transfer_requested").exists()
        assert not EmailDelivery.objects.filter(
            kind="roster.transfer_requested"
        ).exists()

    def test_a_second_pending_release_is_refused(self):
        self.released()
        with self.assertNumQueries(6):
            with self.assertRaises(TransferAlreadyPending):
                self.released()
            assert PlayerlistTransfer.objects.count() == 1

    def test_a_row_that_already_left_cannot_release(self):
        self.entry.left_on = date(2026, 1, 1)
        self.entry.save(update_fields=["left_on"])
        with self.assertNumQueries(5):
            with self.assertRaises(TransferSourceInactive):
                self.released()
            assert PlayerlistTransfer.objects.count() == 0


class TestLeagueApprove(TransferWorkflowFixture):
    def test_league_override_completes_without_acceptance(self):
        self.released()
        # 25: the history payload records the status change, not team names,
        # so the two lazy team lookups are gone.
        with self.assertNumQueries(30):
            decided = self.service(user=self.league_admin).league_approve(
                note="Override"
            )
        assert decided.status == "approved"
        assert decided.accepted_by is None
        assert decided.approved_by == self.league_admin
        assert decided.note == "Override"
        self.entry.refresh_from_db()
        assert self.entry.left_on == timezone.localdate()
        assert Playerlist.objects.filter(team=self.receiving_team).exists()

    # query-assertion-exempt: asserts the recorded side effects, not a budget
    def test_league_override_works_on_an_unreleased_row(self):
        PlayerlistTransfer.objects.create(
            current_team=self.entry, new_team=self.receiving_team
        )
        decided = self.service(user=self.league_admin).league_approve()
        assert decided.status == "approved"
        assert Playerlist.objects.filter(team=self.receiving_team).exists()

    # query-assertion-exempt: asserts the recorded hardship note, not a budget
    def test_league_override_records_a_hardship_note(self):
        self.released()
        decided = self.service(user=self.league_admin).league_approve(
            hardship_note="Härtefall nach §60b"
        )
        assert decided.hardship_note == "Härtefall nach §60b"

    # query-assertion-exempt: asserts the recorded side effects, not a budget
    def test_league_approval_records_history(self):
        self.released()
        self.service(user=self.league_admin).league_approve()
        assert PlayerHistoryEntry.objects.filter(
            action="transferred", player=self.entry.player
        ).exists()

    # query-assertion-exempt: asserts the recorded wording, not a budget
    def test_league_approval_notification_says_genehmigt(self):
        self.released()
        self.service(user=self.league_admin).league_approve()
        delivery = EmailDelivery.objects.get(kind="roster.transfer_approved")
        assert delivery.recipient_email == "liga@example.org"
        rendered = render(delivery.kind, delivery.params)
        assert "genehmigt" in rendered.title
        assert "wurde genehmigt." in rendered.body
        assert "angenommen" not in rendered.title
        assert (
            Notification.objects.filter(kind="roster.transfer_requested").get().read_at
            is not None
        )

    # query-assertion-exempt: asserts the rendered history payload, not a budget
    def test_league_approval_history_reads_as_a_status_change(self):
        from roster.views import history_changes

        self.released()
        self.service(user=self.league_admin).league_approve()
        entry = PlayerHistoryEntry.objects.get(
            action="transferred", player=self.entry.player
        )
        assert entry.changes == {"status": {"old": "offen", "new": "genehmigt"}}
        assert history_changes(entry) == [("Status", "offen", "genehmigt")]

    def test_a_stale_league_approval_after_a_reject_does_not_move(self):
        self.released()
        self.service(user=self.sender).reject("Nein")
        with self.assertNumQueries(5):
            with self.assertRaises(TransferNotPending):
                self.service(user=self.league_admin).league_approve()
            assert Playerlist.objects.filter(team=self.receiving_team).count() == 0

    def test_a_second_league_approval_does_not_move_twice(self):
        self.released()
        self.service(user=self.league_admin).league_approve()
        with self.assertNumQueries(5):
            with self.assertRaises(TransferNotPending):
                self.service(user=self.league_admin).league_approve()
            assert (
                Playerlist.objects.filter(
                    team=self.receiving_team, player=self.entry.player
                ).count()
                == 1
            )

    def test_league_approval_locks_the_transfer_and_the_source_row(self):
        self.released()
        locked = []
        original = QuerySet.select_for_update

        def spy(queryset, *args, **kwargs):
            locked.append(queryset.model)
            return original(queryset, *args, **kwargs)

        with mock.patch.object(QuerySet, "select_for_update", spy):
            self.service(user=self.league_admin).league_approve()
        assert locked == [PlayerlistTransfer, Playerlist]


class TestReject(TransferWorkflowFixture):
    def test_reject_records_the_decider_and_the_note(self):
        self.released()
        with self.assertNumQueries(15):
            decided = self.service(user=self.receiver).reject("Passt nicht")
        assert decided.status == "rejected"
        assert decided.approved_by == self.receiver
        assert decided.approval_date is not None
        assert decided.note == "Passt nicht"
        delivery = EmailDelivery.objects.get(kind="roster.transfer_rejected")
        assert "abgelehnt" in render(delivery.kind, delivery.params).title
        self.entry.refresh_from_db()
        assert self.entry.left_on is None
        assert not Playerlist.objects.filter(team=self.receiving_team).exists()

    # query-assertion-exempt: asserts the recorded side effects, not a budget
    def test_reject_records_history(self):
        self.released()
        self.service(user=self.receiver).reject("Nein")
        assert PlayerHistoryEntry.objects.filter(
            action="transfer_rejected", player=self.entry.player
        ).exists()


class TestSecondTransfer(TransferWorkflowFixture):
    # query-assertion-exempt: asserts the recorded side effects, not a budget
    def test_a_second_transfer_after_the_first_is_allowed(self):
        self.released()
        self.service(user=self.league_admin).league_approve()
        moved = Playerlist.objects.get(team=self.receiving_team)
        third_team = TeamFactory(name="Third Team", description="Third Team")
        second = TransferService(moved, third_team, user=self.receiver).initiate(
            confirmed=True
        )
        decided = TransferService(
            moved, third_team, user=self.league_admin
        ).league_approve()
        assert second.current_team == moved
        assert PlayerlistTransfer.objects.filter(current_team=moved).count() == 1
        assert decided.status == "approved"
        assert Playerlist.objects.filter(team=third_team, player=moved.player).exists()


class TestStatsAndHistoryAcrossRows(TransferWorkflowFixture):
    # query-assertion-exempt: asserts the recorded side effects, not a budget
    def test_gamedays_aggregate_across_the_old_and_the_new_row(self):
        for _ in range(3):
            PlayerlistGamedayFactory(playerlist=self.entry, gameday=GamedayFactory())
        self.released()
        self.service(user=self.league_admin).league_approve()
        moved = Playerlist.objects.get(team=self.receiving_team)
        PlayerlistGamedayFactory(playerlist=moved, gameday=GamedayFactory())
        payload = RosterService().player_gamedays(moved.pk)
        total = sum(len(entry["gamedays"]) for entry in payload["entries"])
        assert total == 4

    # query-assertion-exempt: asserts the aggregated history entries, not a budget
    def test_history_is_readable_from_either_row(self):
        self.released()
        self.service(user=self.league_admin).league_approve()
        moved = Playerlist.objects.get(team=self.receiving_team)
        self.client.force_login(self.league_admin)
        pin_request_path_caches()
        for entry in (self.entry, moved):
            response = self.client.get(
                reverse(ROSTER_PLAYER_HISTORY, kwargs={"pk": entry.pk})
            )
            action_names = [row.action for row in response.context["entries"]]
            assert "transfer_release_confirmed" in action_names
            assert "transferred" in action_names


class TestNotificationRecipient(TransferWorkflowFixture):
    # query-assertion-exempt: asserts the recorded recipient, not a budget
    def test_an_older_season_transfer_reaches_that_seasons_league(self):
        # Both teams only have rows in 2025 (the 2026 league row is removed so
        # the receiving team's current season stays 2025); the transfer
        # belongs to 2025, where another league configured an address.
        from gamedays.models import SeasonLeagueTeam

        self.season.slug = "2026"
        self.season.save(update_fields=["slug"])
        old_season = SeasonFactory(name="2025")
        old_season.slug = "2025"
        old_season.save(update_fields=["slug"])
        old_league = LeagueFactory(name="Old League")
        SeasonLeagueTeamFactory(
            season=old_season, league=old_league, teams=[self.receiving_team]
        )
        SeasonLeagueTeam.objects.get(
            season=self.season, league=self.league
        ).teams.remove(self.receiving_team)
        SeasonLeagueTeam.objects.get(season=old_season, league=old_league).teams.add(
            self.giving_team
        )
        LeagueSeasonConfigFactory(
            league=old_league,
            season=old_season,
            staff_notification_email="old@example.org",
            ruleset=LeagueRulesetFactory(name="Old League RuleSet"),
        )
        self.entry.season = old_season
        self.entry.save(update_fields=["season"])
        self.released()
        delivery = EmailDelivery.objects.get(kind="roster.transfer_requested")
        assert delivery.recipient_email == "old@example.org"


class TestLegacyPendingRelease(TestCase):
    # query-assertion-exempt: one UPDATE, asserted by its effect on three rows
    def test_a_legacy_pending_transfer_is_stamped_released_from_created_at(self):
        import importlib

        from django.apps import apps as django_apps

        migration = importlib.import_module(
            "roster.migrations.0005_release_legacy_pending_transfers"
        )
        entry = PlayerlistFactory(team=TeamFactory(name="Legacy Team"))
        receiving = TeamFactory(name="Legacy Receiving")
        legacy = PlayerlistTransfer.objects.create(
            current_team=entry, new_team=receiving
        )
        released = PlayerlistTransfer.objects.create(
            current_team=entry, new_team=receiving, team_confirmed_at=timezone.now()
        )
        decided = PlayerlistTransfer.objects.create(
            current_team=entry, new_team=receiving, status="approved"
        )
        released_at = released.team_confirmed_at

        with self.assertNumQueries(1):
            migration.release_legacy_pending(django_apps, None)

        legacy.refresh_from_db()
        released.refresh_from_db()
        decided.refresh_from_db()
        assert legacy.team_confirmed_at is not None
        assert abs((legacy.team_confirmed_at - legacy.created_at).total_seconds()) < 1
        assert released.team_confirmed_at == released_at
        assert decided.team_confirmed_at is None


class TestTransferSeasonTarget(TestCase):
    """A transfer lands in the current season, not a legacy row's old one."""

    def setUp(self):
        self.league = LeagueFactory(name="Season Target League")
        self.old = SeasonFactory(name="2024")
        self.old.slug = "2024"
        self.old.save(update_fields=["slug"])
        self.current = SeasonFactory(name="2026")
        self.current.slug = "2026"
        self.current.save(update_fields=["slug"])
        self.giving = TeamFactory(name="Season Giving")
        self.receiving = TeamFactory(name="Season Receiving")
        for season in (self.old, self.current):
            SeasonLeagueTeamFactory(
                season=season,
                league=self.league,
                teams=[self.giving, self.receiving],
            )
        self.row = PlayerlistFactory(
            team=self.giving,
            season=self.old,
            jersey_number=4,
        )
        self.staff = DBSetup().create_new_user("season-staff", is_staff=True)

    # query-assertion-exempt: asserts the destination season, not a budget
    def test_a_legacy_row_moves_into_the_source_teams_current_season(self):
        TransferService(self.row, self.receiving, user=self.staff).initiate(
            confirmed=True
        )
        TransferService(self.row, self.receiving, user=self.staff).league_approve()
        moved = Playerlist.objects.get(team=self.receiving, player=self.row.player)
        assert moved.season == self.current
        assert moved.left_on is None
        self.row.refresh_from_db()
        assert self.row.left_on is not None

    # query-assertion-exempt: asserts the receiving team's newer season wins
    def test_a_receiving_team_with_a_newer_season_gets_the_player_there(self):
        # The giving team only appears in 2024; the receiving team is in 2026.
        from gamedays.models import SeasonLeagueTeam

        SeasonLeagueTeam.objects.get(
            season=self.current, league=self.league
        ).teams.remove(self.giving)
        TransferService(self.row, self.receiving, user=self.staff).initiate(
            confirmed=True
        )
        TransferService(self.row, self.receiving, user=self.staff).league_approve()
        moved = Playerlist.objects.get(team=self.receiving, player=self.row.player)
        assert moved.season == self.current
