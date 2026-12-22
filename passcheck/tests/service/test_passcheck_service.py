"""The verification PUT: participation through the port, verification in passcheck.

From Phase R2 the roster tables belong to ``roster``, so selecting players for a
gameday writes *roster's* participation rows through ``core.roster_port``;
passcheck only writes its own ``PasscheckVerification``. Phase C removed
passcheck's frozen tables entirely.
"""

from django.contrib.auth.models import User
from django.test import TestCase

from gamedays.service.team_permission import UserRequestPermission
from gamedays.tests.setup_factories.db_setup import DBSetup
from passcheck.models import PasscheckVerification
from passcheck.service.passcheck_service import (
    PasscheckService,
    PasscheckServicePlayers,
)
from roster.models import PlayerlistGameday
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster


class TestPasscheckServicePlayersParticipation(TestCase):
    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_entries_playerlist_gameday_are_created(self):
        team, female, young, _ = DbSetupRoster.create_playerlist_for_team()
        gameday = DBSetup().create_empty_gameday()
        user = User.objects.first()
        PasscheckServicePlayers().create_roster_and_passcheck_verification(
            team_id=team.pk,
            gameday_id=gameday.pk,
            user=user,
            data={
                "official_name": "",
                "roster": [
                    {"id": young.pk, "first_name": "a", "jersey_number": 4},
                    {"id": female.pk, "first_name": "Julia", "jersey_number": 7},
                ],
            },
        )
        all_rows = PlayerlistGameday.objects.filter(gameday=gameday)
        last_entry = all_rows.last()
        assert all_rows.count() == 2
        assert last_entry.gameday_id == gameday.pk
        assert last_entry.gameday_jersey == 7
        assert last_entry.playerlist_id == female.pk

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_entries_playerlist_gameday_are_replaced_not_appended(self):
        team, female, _, _ = DbSetupRoster.create_playerlist_for_team()
        gameday = DBSetup().create_empty_gameday()
        another_gameday = DBSetup().create_empty_gameday()
        user = User.objects.first()
        PlayerlistGameday.objects.create(
            playerlist=female, gameday=gameday, gameday_jersey=99
        )
        PlayerlistGameday.objects.create(
            playerlist=female, gameday=another_gameday, gameday_jersey=9
        )
        PasscheckServicePlayers().create_roster_and_passcheck_verification(
            team_id=team.pk,
            gameday_id=gameday.pk,
            user=user,
            data={
                "official_name": "",
                "roster": [{"id": female.pk, "jersey_number": 7}],
            },
        )
        # The other gameday's row survives; the same gameday's row is replaced.
        assert PlayerlistGameday.objects.filter(gameday=gameday).count() == 1
        assert PlayerlistGameday.objects.get(gameday=gameday).gameday_jersey == 7
        assert PlayerlistGameday.objects.filter(gameday=another_gameday).count() == 1

    def test_entries_are_deleted_and_created_in_one_pass(self):
        team, female, young, _ = DbSetupRoster.create_playerlist_for_team()
        gameday = DBSetup().create_empty_gameday()
        user = User.objects.first()
        PlayerlistGameday.objects.create(
            playerlist=female, gameday=gameday, gameday_jersey=99
        )
        PasscheckServicePlayers().create_roster_and_passcheck_verification(
            team_id=team.pk,
            gameday_id=gameday.pk,
            user=user,
            data={
                "official_name": "",
                "roster": [{"id": young.pk, "jersey_number": 0}],
            },
        )
        with self.assertNumQueries(1):
            assert PlayerlistGameday.objects.filter(gameday=gameday).count() == 1
        rows = PlayerlistGameday.objects.filter(gameday=gameday)
        assert rows.first().playerlist_id == young.pk


class TestPasscheckServicePlayersVerification(TestCase):
    def test_passcheck_verification_is_created(self):
        team = DBSetup().create_teams("VerifyTeam", 1)[0]
        gameday = DBSetup().create_empty_gameday()
        user = User.objects.first()
        PasscheckServicePlayers().create_roster_and_passcheck_verification(
            team_id=team.pk,
            gameday_id=gameday.pk,
            user=user,
            data={
                "official_name": "Verified Official",
                "note": "some note",
                "roster": [],
            },
        )
        with self.assertNumQueries(1):
            assert PasscheckVerification.objects.count() == 1
        verification_entry = PasscheckVerification.objects.all()
        entry: PasscheckVerification = verification_entry.first()
        assert entry.official_name == "Verified Official"
        assert entry.note == "some note"
        assert entry.created_at.strftime("%H:%M:%S") == entry.updated_at.strftime(
            "%H:%M:%S"
        )

    def test_passcheck_verification_is_updated(self):
        team = DBSetup().create_teams("VerifyTeam", 1)[0]
        gameday = DBSetup().create_empty_gameday()
        user = User.objects.first()
        PasscheckVerification.objects.create(
            team=team, gameday=gameday, user=user, official_name="Initial official name"
        )
        PasscheckServicePlayers().create_roster_and_passcheck_verification(
            team_id=team.pk,
            gameday_id=gameday.pk,
            user=user,
            data={"official_name": "Verified Official", "roster": []},
        )
        with self.assertNumQueries(1):
            entry: PasscheckVerification = PasscheckVerification.objects.get()
        assert entry.official_name == "Verified Official"
        assert entry.created_at < entry.updated_at


class TestPasscheckServiceDefaultPermission:
    """The default permission belongs to the instance, never to a shared default.

    A shared ``UserRequestPermission`` default let one test's ``is_staff``
    mutation leak into later ``PasscheckService()`` users and skip the
    today-only date guard (post-merge master CI failure).
    """

    def test_two_services_do_not_share_the_default_permission(self):
        first = PasscheckService()
        second = PasscheckService()
        assert first.user_permission is not second.user_permission
        first.user_permission.is_staff = True
        assert second.user_permission.is_staff is False

    def test_an_explicit_permission_is_used_as_given(self):
        permission = UserRequestPermission(is_staff=True)
        service = PasscheckService(user_permission=permission)
        assert service.user_permission is permission
