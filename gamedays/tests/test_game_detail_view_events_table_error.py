from http import HTTPStatus

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from gamedays.constants import LEAGUE_GAMEDAY_GAME_DETAIL
from gamedays.models import Gameinfo, Gameresult, TeamLog
from gamedays.tests.setup_factories.db_setup import DBSetup


class TestGamedayGameDetailEventsTableError(TestCase):
    """The detail template renders an EventsTableError as a warning alert."""

    def test_events_table_error_is_rendered_as_warning_alert(self):
        gameday = DBSetup().g62_finished()
        gameinfo = Gameinfo.objects.filter(gameday=gameday.pk).first()
        home_team = (
            Gameresult.objects.filter(gameinfo=gameinfo, isHome=True).first().team
        )
        # Events for one side only make the service return EventsTableError.
        TeamLog.objects.create(
            gameinfo=gameinfo,
            team=home_team,
            sequence=1,
            player=19,
            event="Touchdown",
            value=6,
            half=1,
            author=gameday.author,
        )

        url = reverse(
            LEAGUE_GAMEDAY_GAME_DETAIL,
            kwargs={"gameday_pk": gameday.pk, "pk": gameinfo.pk},
        )
        # Warm the process-wide caches with one unmeasured request so the
        # count below does not depend on which tests ran before this one.
        # Clear them first: the database guard caches its probe for 10 s, and an
        # entry left by an earlier test could expire between both requests.
        cache.clear()
        self.client.get(url)
        with self.assertNumQueries(11):
            resp = self.client.get(url)

        assert resp.status_code == HTTPStatus.OK
        assert resp.context_data["info"]["events_table_error"] is True
        content = resp.content.decode()
        assert 'class="alert alert-warning"' in content
        assert resp.context_data["info"]["events_table"] in content
