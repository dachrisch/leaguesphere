"""The ``game_milestone`` signal contract at the GameService seams (F2.2)."""

import datetime as dt
from unittest.mock import Mock

from django.test import TestCase, override_settings

from gameevents.service.vocabulary import GAME_START, TOUCHDOWN
from gamedays.models import Gameday, Gameinfo, TeamLog
from gamedays.service.game_service import GameService
from gamedays.signals import game_milestone
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    TeamFactory,
    UserFactory,
)

TOUCHDOWN_EVENT = [{"name": "Touchdown", "input": None, "player": "12"}]
RECEIVER_ID = "test.game_milestones"


@override_settings(LIVETICKER_PUSH_ENABLED=True)
class TestGameMilestones(TestCase):
    """The counts include the connected outbox receiver, so push is on."""

    @classmethod
    def setUpTestData(cls):
        cls.user = UserFactory(username="milestone-author")
        cls.gameday = GamedayFactory(status=Gameday.STATUS_PUBLISHED)
        cls.home = TeamFactory(name="BBS")
        cls.away = TeamFactory(name="VAN")
        cls.game = GameinfoFactory(
            gameday=cls.gameday,
            scheduled=dt.time(15, 0),
            status=Gameinfo.STATUS_PUBLISHED,
        )
        GameresultFactory(gameinfo=cls.game, team=cls.home, isHome=True)
        GameresultFactory(gameinfo=cls.game, team=cls.away, isHome=False)

    def setUp(self):
        self.received = Mock()
        game_milestone.connect(self.received, dispatch_uid=RECEIVER_ID)

    def tearDown(self):
        game_milestone.disconnect(self.received, dispatch_uid=RECEIVER_ID)

    def milestones(self, kind=None):
        calls = [call.kwargs for call in self.received.call_args_list]
        return [call for call in calls if kind is None or call["kind"] == kind]

    def test_kickoff_carries_kind_game_and_an_empty_ref(self):
        # 3 of them move the gameday's status (lock, open games, update)
        with self.assertNumQueries(13):
            GameService(self.game.pk).update_gamestart(self.user)

        (milestone,) = self.milestones("kickoff")
        assert milestone["game_id"] == self.game.pk
        # The marker row's ref carries no information; only its existence does.
        assert milestone["ref"] == ""
        assert TeamLog.objects.filter(gameinfo=self.game, event=GAME_START).exists()

    @override_settings(LIVETICKER_PUSH_ENABLED=False)
    def test_push_disabled_keeps_the_signal_but_skips_the_outbox(self):
        # The signal still fires; the connected outbox receiver returns
        # before its game lookup and insert, i.e. two queries less than the
        # enabled kickoff pin above.
        with self.assertNumQueries(11):
            GameService(self.game.pk).update_gamestart(self.user)

        (milestone,) = self.milestones("kickoff")
        assert milestone["game_id"] == self.game.pk

    def test_a_touchdown_carries_its_teamlog_sequence(self):
        with self.assertNumQueries(35):
            GameService(self.game.pk).create_gamelog(
                self.home.pk, TOUCHDOWN_EVENT, self.user, 1
            )

        (milestone,) = self.milestones("touchdown")
        sequence = TeamLog.objects.get(gameinfo=self.game, event=TOUCHDOWN).sequence
        assert milestone["ref"] == sequence

    def test_deleting_a_touchdown_emits_no_new_milestone(self):
        service = GameService(self.game.pk)
        service.create_gamelog(self.home.pk, TOUCHDOWN_EVENT, self.user, 1)
        self.received.reset_mock()

        with self.assertNumQueries(27):
            service.delete_gamelog(1)

        assert self.milestones("touchdown") == []
