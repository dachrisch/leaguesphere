"""F2.2: the game milestones and the push outbox they feed."""

import datetime as dt

from django.test import TestCase, override_settings
from django.utils import timezone

from gamedays.models import Gameday, Gameinfo, TeamLog
from gamedays.service.game_service import GameService
from gamedays.service.gamelog import GameLog
from gamedays.signals import game_milestone
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    TeamFactory,
    UserFactory,
)
from liveticker.models import PushOutbox
from liveticker.service.push_outbox import TOUCHDOWN_DELAY_SECONDS

TOUCHDOWN_EVENT = [{"name": "Touchdown", "input": None, "player": "12"}]


class PushTriggerFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = UserFactory(username="push-ref")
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

    def send(self, kind, ref="", game_id=None):
        game_milestone.send(
            sender=None, kind=kind, game_id=game_id or self.game.pk, ref=ref
        )


@override_settings(LIVETICKER_PUSH_ENABLED=True)
class TestOutboxReceiver(PushTriggerFixture):
    def test_a_kickoff_enqueues_once(self):
        with self.assertNumQueries(2):
            self.send("kickoff")

        entry = PushOutbox.objects.get()
        assert entry.dedupe_key == f"game:{self.game.pk}:kickoff"
        assert entry.kind == PushOutbox.KIND_KICKOFF
        assert entry.game == self.game
        assert entry.gameday == self.gameday
        assert entry.status == PushOutbox.STATUS_PENDING

        # The second signal (marker get_or_create hits) finds the row: no new.
        with self.assertNumQueries(2):
            self.send("kickoff")
        assert PushOutbox.objects.count() == 1

    def test_a_final_enqueues_once(self):
        with self.assertNumQueries(2):
            self.send("final")

        assert PushOutbox.objects.get().dedupe_key == f"game:{self.game.pk}:final"

    def test_a_touchdown_waits_45_seconds(self):
        before = timezone.now()

        with self.assertNumQueries(2):
            self.send("touchdown", ref=4)

        entry = PushOutbox.objects.get()
        assert entry.dedupe_key == f"game:{self.game.pk}:td:4"
        assert entry.ref == "4"
        assert entry.available_at >= before + dt.timedelta(
            seconds=TOUCHDOWN_DELAY_SECONDS
        )
        assert entry.available_at <= timezone.now() + dt.timedelta(
            seconds=TOUCHDOWN_DELAY_SECONDS
        )

    def test_a_draft_status_game_never_enqueues(self):
        draft_game = GameinfoFactory(gameday=self.gameday, status=Gameinfo.STATUS_DRAFT)

        with self.assertNumQueries(1):
            self.send("kickoff", game_id=draft_game.pk)

        assert PushOutbox.objects.count() == 0

    def test_a_draft_game_never_enqueues(self):
        draft = GamedayFactory(status=Gameday.STATUS_DRAFT)
        draft_game = GameinfoFactory(gameday=draft)

        with self.assertNumQueries(1):
            self.send("kickoff", game_id=draft_game.pk)

        assert PushOutbox.objects.count() == 0

    def test_an_unknown_game_is_ignored(self):
        with self.assertNumQueries(1):
            self.send("kickoff", game_id=999999)

        assert PushOutbox.objects.count() == 0


class TestOutboxReceiverDisabled(PushTriggerFixture):
    def test_nothing_is_written_while_push_is_disabled(self):
        # The worker sends nothing while the feature is off, so a queued row
        # would only wait and go out as a stale alert when it is turned on.
        with self.assertNumQueries(0):
            self.send("kickoff")

        assert PushOutbox.objects.count() == 0


@override_settings(LIVETICKER_PUSH_ENABLED=True)
class TestServiceSeams(PushTriggerFixture):
    def test_a_kickoff_write_emits_the_milestone(self):
        # 3 of them move the gameday's status (lock, open games, update)
        with self.assertNumQueries(13):
            GameService(self.game.pk).update_gamestart(self.user)

        assert PushOutbox.objects.filter(
            dedupe_key=f"game:{self.game.pk}:kickoff"
        ).exists()

    def test_a_final_write_emits_the_milestone(self):
        # The end is only allowed from a running game.
        Gameinfo.objects.filter(pk=self.game.pk).update(status="1. Halbzeit")

        # 3 of them move the gameday's status (lock, open games, update)
        with self.assertNumQueries(21):
            GameService(self.game.pk).update_game_finished(self.user)

        assert PushOutbox.objects.filter(
            dedupe_key=f"game:{self.game.pk}:final"
        ).exists()

    def test_a_touchdown_write_enqueues_one_row(self):
        with self.assertNumQueries(35):
            GameService(self.game.pk).create_gamelog(
                self.home.pk, TOUCHDOWN_EVENT, self.user, 1
            )

        entry = PushOutbox.objects.get()
        assert entry.kind == PushOutbox.KIND_TOUCHDOWN
        assert entry.ref != ""

    def test_a_projected_touchdown_write_enqueues_one_row(self):
        service = GameService(self.game.pk)

        def write():
            TeamLog.objects.create(
                gameinfo=self.game,
                team=self.home,
                sequence=1,
                event="Touchdown",
                half=1,
            )
            return GameLog(self.game)

        with self.assertNumQueries(29):
            service.write_projected_gamelog(write)

        assert PushOutbox.objects.filter(kind=PushOutbox.KIND_TOUCHDOWN).count() == 1

    def test_deleting_a_touchdown_enqueues_nothing_new(self):
        service = GameService(self.game.pk)
        service.create_gamelog(self.home.pk, TOUCHDOWN_EVENT, self.user, 1)
        before = PushOutbox.objects.count()

        with self.assertNumQueries(27):
            service.delete_gamelog(1)

        assert PushOutbox.objects.count() == before

    def test_a_repeated_submission_enqueues_once(self):
        service = GameService(self.game.pk)
        with self.assertNumQueries(37):
            service.create_gamelog_once(
                self.home.pk,
                TOUCHDOWN_EVENT,
                self.user,
                1,
                client_id="00000000-0000-0000-0000-000000000001",
            )

        # The claim hit answers the current log and writes nothing, so no
        # second milestone is emitted.
        with self.assertNumQueries(12):
            service.create_gamelog_once(
                self.home.pk,
                TOUCHDOWN_EVENT,
                self.user,
                1,
                client_id="00000000-0000-0000-0000-000000000001",
            )

        assert PushOutbox.objects.filter(kind=PushOutbox.KIND_TOUCHDOWN).count() == 1
