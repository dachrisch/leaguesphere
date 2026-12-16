"""`PlayerlistTransferForm.save` honours `commit` (LSP, architecture scan N1)."""

from datetime import date
from unittest.mock import patch

from django.test import TestCase

from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import TeamFactory
from roster.forms import PlayerlistTransferForm
from roster.models import Playerlist, PlayerlistTransfer
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster


class TestPlayerlistTransferFormSave(TestCase):
    def _form(self):
        user = DBSetup().create_new_user("CommitTeam1", is_staff=False)
        team = DBSetup().create_teams("CommitTeam", 1)[0]
        receiving_team = TeamFactory(name="Commit Receiving Team")
        DbSetupRoster.create_playerlist_for_team(team)
        player = Playerlist.objects.first()
        form = PlayerlistTransferForm(
            data={
                "new_team": receiving_team.pk,
                "confirm_landesverband": True,
            },
            instance=player,
            initial={"user": user},
            action_type="pending",
        )
        assert form.is_valid(), form.errors
        return form, player

    def test_commit_false_starts_no_transfer(self):
        form, player = self._form()
        with patch("roster.forms.TransferService") as service:
            assert form.save(commit=False) is player
        service.assert_not_called()
        with self.assertNumQueries(1):
            assert PlayerlistTransfer.objects.count() == 0

    def test_commit_true_starts_the_transfer(self):
        form, player = self._form()
        assert form.save() is player
        with self.assertNumQueries(1):
            assert PlayerlistTransfer.objects.count() == 1


class TestPlayerlistTransferFormBranches(TestCase):
    """The release/decision validation in ``PlayerlistTransferForm.clean``."""

    def setUp(self):
        self.user = DBSetup().create_new_user("BranchFormUser", is_staff=False)
        self.team = DBSetup().create_teams("BranchFormTeam", 1)[0]
        _, self.player, _, _ = DbSetupRoster.create_playerlist_for_team(self.team)
        self.receiving = TeamFactory(name="BranchFormReceiving")

    def form(self, action_type, data=None):
        return PlayerlistTransferForm(
            data=data or {"new_team": self.receiving.pk},
            instance=self.player,
            initial={"user": self.user},
            action_type=action_type,
        )

    # query-assertion-exempt: form validation only, asserted by the errors
    def test_an_unknown_action_is_left_to_the_dispatcher(self):
        form = self.form("unknown")
        assert form.is_valid(), form.errors

    # query-assertion-exempt: form validation only, asserted by the errors
    def test_a_release_with_an_open_transfer_is_refused(self):
        PlayerlistTransfer.objects.create(
            current_team=self.player, new_team=self.receiving
        )
        form = self.form(
            "pending",
            {"new_team": self.receiving.pk, "confirm_landesverband": True},
        )
        assert not form.is_valid()
        assert "bereits ein Transfer offen" in str(form.non_field_errors())

    # query-assertion-exempt: form validation only, asserted by the errors
    def test_a_decision_without_a_pending_transfer_is_refused(self):
        form = self.form("accept")
        assert not form.is_valid()
        assert "kein offener Transfer" in str(form.non_field_errors())

    # query-assertion-exempt: form validation only, asserted by the errors
    def test_accept_before_the_release_is_refused(self):
        PlayerlistTransfer.objects.create(
            current_team=self.player, new_team=self.receiving
        )
        form = self.form("accept")
        assert not form.is_valid()
        assert "noch nicht freigegeben" in str(form.non_field_errors())

    # query-assertion-exempt: form validation only, asserted by the errors
    def test_a_row_that_already_left_is_refused(self):
        self.player.left_on = date(2026, 1, 1)
        self.player.save(update_fields=["left_on"])
        form = self.form(
            "pending",
            {"new_team": self.receiving.pk, "confirm_landesverband": True},
        )
        assert not form.is_valid()
        assert "bereits verlassen" in str(form.non_field_errors())
