"""Branch coverage for the R2 relocation: the paths the moved code kept.

The roster management code moved wholesale in Phase R2, which put every one of
its branches in the diff-scoped coverage gate. These are the branches a page
happy-path test does not reach: anonymous vs team accounts, the transfer
message variants, the staff variant of the pending list, the jersey fallback,
and the port's not-registered fallback in verification.
"""

from datetime import date
from http import HTTPStatus

import pytest
from django.test import TestCase, override_settings
from django.urls import reverse

from core import roster_port
from core.roster_port import RosterPortNotRegistered
from gamedays.models import Gameday
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from passcheck.models import EligibilityRule, TeamRelationship
from passcheck.service.passcheck_service import PasscheckException, PasscheckService
from passcheck.tests.setup_factories.factories_passcheck import EligibilityRuleFactory
from roster.constants import (
    ROSTER_PLAYER_CREATE,
    ROSTER_PLAYER_TRANSFER,
    ROSTER_TRANSFER_LIST,
)
from roster.models import Playerlist, PlayerlistTransfer
from roster.serializers import RosterRowSerializer
from roster.service.roster_service import RosterService
from roster.service.transfer_service import TransferService
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster
from roster.tests.setup_factories.factories_roster import PlayerlistFactory


class TestRosterServiceTeamLookup(TestCase):
    # query-assertion-exempt: two scalar lookups, the query count is not the subject
    def test_a_team_resolves_by_name_as_well_as_by_pk(self):
        team = TeamFactory(name="Lookup Team", description="Lookup Team")

        assert RosterService().get_roster(team.pk)["team"]["name"] == team.description
        assert (
            RosterService().get_roster("Lookup Team")["team"]["name"]
            == team.description
        )

    # query-assertion-exempt: asserts the error, no query budget
    def test_an_unknown_team_raises(self):
        with self.assertRaises(ValueError):
            RosterService().get_roster(999999)


class TestJerseyFallback(TestCase):
    # query-assertion-exempt: serializes an in-memory dict
    def test_without_a_gameday_jersey_the_roster_number_is_shown(self):
        serializer = RosterRowSerializer()
        row = {"gameday_jersey": None, "jersey_number": 42}
        assert serializer.get_jersey_number(row) == 42

    # query-assertion-exempt: serializes an in-memory dict
    def test_with_a_gameday_jersey_that_number_wins(self):
        serializer = RosterRowSerializer()
        row = {"gameday_jersey": 17, "jersey_number": 42}
        assert serializer.get_jersey_number(row) == 17


class TestTransferServiceUnknownStatus(TestCase):
    # query-assertion-exempt: the unknown status is refused, asserted by absence
    def test_an_unknown_status_starts_nothing(self):
        _, entry, _, _ = DbSetupRoster.create_playerlist_for_team()
        service = TransferService(entry, TeamFactory(name="Nowhere"), user=None)
        with self.assertRaises(ValueError):
            service.handle_transfer("not-a-status")
        assert PlayerlistTransfer.objects.count() == 0


class TestCreateViewPermissionBranches(TestCase):
    # query-assertion-exempt: redirects before rendering anything
    def test_an_authenticated_account_without_a_team_is_redirected(self):
        user = DBSetup().create_new_user("no-such-team", is_staff=False)
        self.client.force_login(user)
        response = self.client.get(reverse(ROSTER_PLAYER_CREATE))
        assert response.status_code == HTTPStatus.FOUND
        assert response.url == reverse("roster-team-not-existent")

    # query-assertion-exempt: the login redirect does not render a page
    def test_an_anonymous_visitor_is_sent_to_the_login(self):
        response = self.client.get(reverse(ROSTER_PLAYER_CREATE))
        assert response.status_code == HTTPStatus.FOUND
        assert "/login/" in response.url

    # query-assertion-exempt: asserts that staff is allowed, no query budget
    def test_staff_may_open_the_create_page_without_owning_a_team(self):
        user = DBSetup().create_new_user("staff-no-team", is_staff=True)
        self.client.force_login(user)
        assert (
            self.client.get(reverse(ROSTER_PLAYER_CREATE)).status_code == HTTPStatus.OK
        )


class TestTransferMessageBranches(TestCase):
    def setUp(self):
        self.user = DBSetup().create_new_user("TransferStaff", is_staff=True)
        self.client.force_login(self.user)
        self.team = TeamFactory(name="Message Team", description="Message Team")
        _, self.entry, _, _ = DbSetupRoster.create_playerlist_for_team(self.team)
        self.target = TeamFactory(name="Target Team", description="Target Team")
        PlayerlistTransfer.objects.create(current_team=self.entry, new_team=self.target)

    # query-assertion-exempt: asserts the message variant, not the query count
    def test_approving_reports_the_approval(self):
        response = self.client.post(
            reverse(ROSTER_PLAYER_TRANSFER, kwargs={"pk": self.entry.pk}),
            {"new_team": self.target.pk, "action_type": "approved"},
            follow=True,
        )
        assert "genehmigt" in response.content.decode()

    # query-assertion-exempt: asserts the message variant, not the query count
    def test_rejecting_reports_a_warning(self):
        response = self.client.post(
            reverse(ROSTER_PLAYER_TRANSFER, kwargs={"pk": self.entry.pk}),
            {"new_team": self.target.pk, "action_type": "rejected"},
            follow=True,
        )
        assert "abgelehnt" in response.content.decode()

    # query-assertion-exempt: asserts the gate, no query budget
    def test_an_approved_transfer_no_longer_blocks_the_form(self):
        # The two-sided workflow closes the row on completion; the plan
        # removes the old approved-transfer block, the row's left_on is the
        # guard now.
        PlayerlistTransfer.objects.filter(current_team=self.entry).update(
            status="approved"
        )
        response = self.client.get(
            reverse(ROSTER_PLAYER_TRANSFER, kwargs={"pk": self.entry.pk})
        )
        assert response.status_code == HTTPStatus.OK


class TestTransferFormNoteBranch(TestCase):
    # query-assertion-exempt: renders the form, asserted by the field set
    def test_a_team_account_keeps_the_decision_note_when_a_transfer_is_pending(self):
        # Two-sided (D26): the receiving team decides and needs the note too.
        transfer = DbSetupRoster.create_player_transfer(1)[0]
        entry = transfer.current_team
        team_user = DBSetup().create_new_user(entry.team.name)
        self.client.force_login(team_user)
        response = self.client.get(
            reverse(ROSTER_PLAYER_TRANSFER, kwargs={"pk": entry.pk})
        )
        assert response.status_code == HTTPStatus.OK
        assert "note" in response.context["form"].fields


class TestTransferListStaffBranch(TestCase):
    # query-assertion-exempt: renders the list, asserted by content
    def test_staff_sees_full_names_and_team_accounts_only_obfuscated_ones(self):
        transfer = DbSetupRoster.create_player_transfer(1)[0]
        team_user = DBSetup().create_new_user(transfer.current_team.team.name)
        self.client.force_login(team_user)
        body = self.client.get(reverse(ROSTER_TRANSFER_LIST)).content.decode()
        assert "****" in body

        staff = DBSetup().create_new_user("list-staff", is_staff=True)
        self.client.force_login(staff)
        body = self.client.get(reverse(ROSTER_TRANSFER_LIST)).content.decode()
        assert transfer.current_team.player.person.last_name in body


class TestRosterApiUnknownInput(TestCase):
    # query-assertion-exempt: asserts the 404 mapping only
    def test_an_unknown_gameday_is_a_404_not_a_500(self):
        user = DBSetup().create_new_user("api-user-unknown", is_staff=True)
        self.client.force_login(user)
        response = self.client.get("/api/roster/team/1/gameday/999999/")
        assert response.status_code == 404


class TestPlayerGamedaysApiBranches(TestCase):
    # query-assertion-exempt: asserts the 404 branch only
    def test_an_unknown_roster_entry_is_a_404(self):
        user = DBSetup().create_new_user("api-user", is_staff=True)
        self.client.force_login(user)
        assert self.client.get("/api/roster/player/999999/gamedays/").status_code == 404

    # query-assertion-exempt: asserts the payload for one entry
    def test_a_known_entry_lists_its_gamedays(self):
        gameday = DBSetup().create_empty_gameday()
        _, entry, _, _ = DbSetupRoster.create_playerlist_for_team(gamedays=[gameday])
        entry = Playerlist.objects.get(pk=entry.pk)
        user = DBSetup().create_new_user("api-user-2", is_staff=True)
        self.client.force_login(user)
        payload = self.client.get(f"/api/roster/player/{entry.pk}/gamedays/").json()
        assert payload["team_id"] == entry.team_id
        assert payload["entries"]


class VerificationFixture(TestCase):
    def setUp(self):
        self.league = LeagueFactory(name="Branch League")
        self.other_league = LeagueFactory(name="Other League")
        self.season = SeasonFactory(name="Branch Season")
        self.team = TeamFactory(name="BranchTeam", description="BranchTeam")
        SeasonLeagueTeamFactory(
            season=self.season, league=self.league, teams=[self.team]
        )
        self.gameday: Gameday = DBSetup().create_empty_gameday()
        self.gameday.league = self.league
        self.gameday.season = self.season
        self.gameday.save(update_fields=["league", "season"])
        home = TeamFactory(name="BranchHome", description="BranchHome")
        game = GameinfoFactory(gameday=self.gameday, officials=self.team)
        GameresultFactory(gameinfo=game, team=home, isHome=True)
        EligibilityRuleFactory(
            league=self.league,
            eligible_in=[self.league],
            max_gamedays=99,
            minimum_player_strength=0,
        )
        DbSetupRoster.create_playerlist_for_team(self.team)

    def staff(self):
        user = DBSetup().create_new_user("branch-staff", is_staff=True)
        return user


class TestVerificationBranches(VerificationFixture):
    # query-assertion-exempt: asserts the permission error, not a query budget
    def test_a_team_account_may_only_check_today(self):
        DBSetup().create_new_user(self.team.name, is_staff=False)
        service = PasscheckService()
        service.user_permission.is_user = True
        wrong_day = DBSetup().create_empty_gameday()
        wrong_day.date = date(2020, 1, 1)
        wrong_day.league = self.league
        wrong_day.save(update_fields=["date", "league"])
        with override_settings(DEBUG=False):
            with self.assertRaises(PasscheckException):
                service.get_roster_with_validation(self.team.pk, wrong_day.pk)

    # query-assertion-exempt: asserts that the debug date is honoured
    def test_debug_date_is_used_when_debug_is_on(
        self,
    ):
        from django.test import override_settings

        user = DBSetup().create_new_user(self.team.name, is_staff=False)
        service = PasscheckService()
        service.user_permission.is_user = True
        with override_settings(DEBUG=True, DEBUG_DATE=self.gameday.date):
            payload = service.get_roster_with_validation(self.team.pk, self.gameday.pk)
        assert payload["team"]["name"] == self.team.description

    # query-assertion-exempt: asserts the additional-team wiring, not a budget
    def test_an_additional_team_in_another_league_is_attached(self):
        other_team = TeamFactory(name="OtherTeam", description="OtherTeam")
        relationship = TeamRelationship.objects.create(
            team=self.team, league=self.league
        )
        relationship.additional_teams.add(other_team)
        TeamRelationship.objects.create(team=other_team, league=self.other_league)
        EligibilityRuleFactory(
            league=self.other_league,
            eligible_in=[self.league],
            max_gamedays=2,
            minimum_player_strength=0,
        )
        DbSetupRoster.create_playerlist_for_team(other_team)
        payload = PasscheckService().get_roster_with_validation(
            self.team.pk, self.gameday.pk
        )
        assert [team["name"] for team in payload["additionalTeams"]] == [
            other_team.description
        ]

    # query-assertion-exempt: asserts the missing-relationship message
    def test_an_additional_team_without_its_relationship_is_reported(self):
        other_team = TeamFactory(name="NoRelTeam", description="NoRelTeam")
        relationship = TeamRelationship.objects.create(
            team=self.team, league=self.league
        )
        relationship.additional_teams.add(other_team)
        payload = PasscheckService().get_roster_with_validation(
            self.team.pk, self.gameday.pk
        )
        assert "fehlt als Relationship Team" in payload["additionalTeams"][0]["name"]

    # query-assertion-exempt: asserts that a same-league team is skipped
    def test_an_additional_team_in_the_same_league_is_skipped(self):
        same_league_team = TeamFactory(name="SameLeague", description="SameLeague")
        relationship = TeamRelationship.objects.create(
            team=self.team, league=self.league
        )
        relationship.additional_teams.add(same_league_team)
        TeamRelationship.objects.create(team=same_league_team, league=self.league)
        payload = PasscheckService().get_roster_with_validation(
            self.team.pk, self.gameday.pk
        )
        assert payload["additionalTeams"] == []

    # query-assertion-exempt: asserts that an empty roster is skipped
    def test_an_additional_team_without_rows_is_skipped(self):
        empty_team = TeamFactory(name="EmptyTeam", description="EmptyTeam")
        relationship = TeamRelationship.objects.create(
            team=self.team, league=self.league
        )
        relationship.additional_teams.add(empty_team)
        TeamRelationship.objects.create(team=empty_team, league=self.other_league)
        EligibilityRuleFactory(
            league=self.other_league,
            eligible_in=[self.league],
            max_gamedays=2,
            minimum_player_strength=0,
        )
        payload = PasscheckService().get_roster_with_validation(
            self.team.pk, self.gameday.pk
        )
        assert payload["additionalTeams"] == []

    # query-assertion-exempt: asserts the missing-rule message
    def test_an_additional_team_without_a_rule_is_reported(self):
        other_team = TeamFactory(name="NoRuleTeam", description="NoRuleTeam")
        relationship = TeamRelationship.objects.create(
            team=self.team, league=self.league
        )
        relationship.additional_teams.add(other_team)
        TeamRelationship.objects.create(team=other_team, league=self.other_league)
        DbSetupRoster.create_playerlist_for_team(other_team)
        payload = PasscheckService().get_roster_with_validation(
            self.team.pk, self.gameday.pk
        )
        assert "darf nicht in der Liga spielen" in payload["additionalTeams"][0]["name"]

    # query-assertion-exempt: asserts the port's fail-loud contract, no row read
    def test_an_unwired_port_fails_loud_instead_of_serving_a_stale_copy(self):
        # Capture before unregistering: _reader is None afterwards, and the
        # cleanup would otherwise leave the port unwired for this worker.
        saved_reader = roster_port._reader
        roster_port.unregister_roster_reader()
        self.addCleanup(roster_port.register_roster_reader, saved_reader)

        with self.assertRaises(RosterPortNotRegistered):
            PasscheckService().get_roster_with_validation(self.team.pk, self.gameday.pk)
