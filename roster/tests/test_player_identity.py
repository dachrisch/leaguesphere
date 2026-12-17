"""Identity-safe create/update forms (plan Phase 1).

The defects: ``PlayerlistUpdateForm`` inherited ``PlayerlistCreateForm.save`` and
created a new ``Person``/``Player`` on every save, and ``PlayerlistCommonMixin``
saved twice on create. These tests pin the fixed contract.
"""

from django.test import TestCase

from gamedays.models import Person
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import TeamFactory
from roster.forms import PlayerlistCreateForm, PlayerlistUpdateForm
from roster.models import Player, Playerlist
from roster.tests.setup_factories.factories_roster import PlayerlistFactory


def _data(team, **overrides):
    data = {
        "team": team.pk,
        "jersey_number": 12,
        "first_name": "New",
        "last_name": "Player",
        "year_of_birth": 1990,
        "sex": Person.MALE,
        "pass_number": 55555,
    }
    data.update(overrides)
    return data


class TestPlayerlistCreateFormIdentity(TestCase):
    def test_create_writes_exactly_one_person_player_playerlist(self):
        team = TeamFactory(name="Identity Create Team")
        user = DBSetup().create_new_user("identity-create-staff", is_staff=True)
        form = PlayerlistCreateForm(data=_data(team), initial={"user": user})
        assert form.is_valid(), form.errors
        with self.assertNumQueries(3):
            playerlist = form.save()
        assert Person.objects.count() == 1
        assert Player.objects.count() == 1
        assert Playerlist.objects.count() == 1
        assert playerlist.player.person.first_name == "New"
        assert playerlist.player.pass_number == 55555

    def test_commit_false_writes_nothing(self):
        team = TeamFactory(name="Identity Commit Team")
        user = DBSetup().create_new_user("identity-commit-staff", is_staff=True)
        form = PlayerlistCreateForm(data=_data(team), initial={"user": user})
        assert form.is_valid(), form.errors
        with self.assertNumQueries(0):
            playerlist = form.save(commit=False)
        assert playerlist.pk is None
        assert Person.objects.count() == 0
        assert Player.objects.count() == 0
        assert Playerlist.objects.count() == 0


class TestPlayerlistUpdateFormIdentity(TestCase):
    def test_update_twice_keeps_person_and_player(self):
        team = TeamFactory(name="Identity Update Team")
        user = DBSetup().create_new_user("identity-update-staff", is_staff=True)
        playerlist = PlayerlistFactory(
            team=team,
            jersey_number=10,
            player__pass_number="12345",
            player__person__first_name="Old",
            player__person__last_name="Name",
            player__person__sex=Person.MALE,
            player__person__year_of_birth=1980,
        )
        person_pk = playerlist.player.person.pk
        player_pk = playerlist.player.pk

        form = PlayerlistUpdateForm(
            data=_data(team, first_name="Updated", pass_number="12345"),
            instance=playerlist,
            initial={"user": user},
        )
        assert form.is_valid(), form.errors
        with self.assertNumQueries(2):
            form.save()
        playerlist.refresh_from_db()
        assert playerlist.player.person.pk == person_pk
        assert playerlist.player.pk == player_pk
        assert playerlist.player.person.first_name == "Updated"

        form2 = PlayerlistUpdateForm(
            data=_data(team, first_name="Again", jersey_number=22, pass_number="12345"),
            instance=playerlist,
            initial={"user": user},
            can_edit_markers=True,
        )
        assert form2.is_valid(), form2.errors
        with self.assertNumQueries(3):
            form2.save()
        playerlist.refresh_from_db()
        assert playerlist.player.person.first_name == "Again"
        assert playerlist.jersey_number == 22
        assert Person.objects.count() == 1
        assert Player.objects.count() == 1
        assert Playerlist.objects.count() == 1

    def test_update_commit_false_writes_nothing(self):
        team = TeamFactory(name="Identity Update Commit Team")
        user = DBSetup().create_new_user("identity-update-commit", is_staff=True)
        playerlist = PlayerlistFactory(
            team=team,
            jersey_number=10,
            player__pass_number="12345",
            player__person__first_name="Old",
            player__person__last_name="Name",
        )
        form = PlayerlistUpdateForm(
            data=_data(team, first_name="Draft", jersey_number=21),
            instance=playerlist,
            initial={"user": user},
        )
        assert form.is_valid(), form.errors
        with self.assertNumQueries(0):
            form.save(commit=False)
        playerlist.refresh_from_db()
        assert playerlist.jersey_number == 10
        assert playerlist.player.person.first_name == "Old"
        assert Person.objects.count() == 1
        assert Player.objects.count() == 1

    def test_update_ignores_pass_number(self):
        team = TeamFactory(name="Identity Update Pass Team")
        user = DBSetup().create_new_user("identity-update-pass-staff", is_staff=True)
        playerlist = PlayerlistFactory(
            team=team,
            jersey_number=10,
            player__pass_number="12345",
            player__person__first_name="Old",
            player__person__last_name="Name",
        )
        form = PlayerlistUpdateForm(
            data=_data(team, pass_number="99999"),
            instance=playerlist,
            initial={"user": user},
        )
        assert form.is_valid(), form.errors
        with self.assertNumQueries(2):
            form.save()
        playerlist.refresh_from_db()
        assert playerlist.player.pass_number == "12345"
