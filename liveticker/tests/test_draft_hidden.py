"""R0-3 (D29): the ticker never serves a DRAFT gameday or its games."""

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from gamedays.models import Gameday
from gamedays.service.draft_visibility import LEGACY_DEFAULT_AUTHOR_ID
from gamedays.tests.setup_factories.factories import GamedayFactory, GameinfoFactory
from liveticker.service.liveticker_service import resolve_gameday_ids
from liveticker.urls import LIVETICKER_V2_GAME, LIVETICKER_V2_GAMEDAY


class TestDraftHidden(TestCase):
    @classmethod
    def setUpTestData(cls):
        # pk 1 is the legacy ``Gameday.author`` default and never an author
        User.objects.create_user(pk=LEGACY_DEFAULT_AUTHOR_ID, username="legacy-default")
        cls.author = User.objects.create_user(username="ticker-author")
        cls.draft = GamedayFactory(status=Gameday.STATUS_DRAFT, author=cls.author)
        cls.published = GamedayFactory(
            status=Gameday.STATUS_PUBLISHED, author=cls.author
        )
        cls.draft_game = GameinfoFactory(gameday=cls.draft)

    def setUp(self):
        # warm process-level caches so the query counts do not depend on order
        Client().get(reverse(LIVETICKER_V2_GAMEDAY, kwargs={"gameday_id": 9999}))

    def test_explicit_ids_drop_the_draft_and_keep_the_request_order(self):
        with self.assertNumQueries(1):
            ids = resolve_gameday_ids(
                [self.published.pk, self.draft.pk, 9999], league=[]
            )
        assert ids == [self.published.pk]

    def test_todays_gamedays_drop_the_draft(self):
        with self.assertNumQueries(1):
            ids = resolve_gameday_ids([], league=[])
        assert self.draft.pk not in ids
        assert self.published.pk in ids

    def test_v2_pages_404_for_a_draft_and_the_author_sees_it(self):
        day = reverse(LIVETICKER_V2_GAMEDAY, kwargs={"gameday_id": self.draft.pk})
        game = reverse(
            LIVETICKER_V2_GAME,
            kwargs={"gameday_id": self.draft.pk, "game_id": self.draft_game.pk},
        )
        author = Client()
        author.force_login(self.author)
        with self.assertNumQueries(8):
            assert self.client.get(day).status_code == 404
            assert self.client.get(game).status_code == 404
            assert author.get(day).status_code == 200
