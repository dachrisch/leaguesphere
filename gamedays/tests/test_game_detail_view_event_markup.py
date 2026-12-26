from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from gameevents.service.vocabulary import CLOCK, GAME_START, PAT1, TIMEOUT, TOUCHDOWN
from gamedays.constants import LEAGUE_GAMEDAY_GAME_DETAIL
from gamedays.models import TeamLog
from gamedays.service.gameday_service import event_label
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import TeamFactory

XSS = "<script>alert(1)</script>"
ESCAPED_XSS = "&lt;script&gt;alert(1)&lt;/script&gt;"


class TestGameLogMarkup(TestCase):
    """The game log renders its own markup, but never markup from the data."""

    def setUp(self):
        self.home = TeamFactory(name="Home", description=f"H {XSS}")
        self.away = TeamFactory(name="Away", description="A & B")
        self.game = DBSetup().create_teamlog_home_and_away(
            home=self.home, away=self.away
        )

    def _log(self, event, team=None, **kwargs):
        TeamLog.objects.create(
            gameinfo=self.game,
            team=team,
            sequence=100,
            event=event,
            half=2,
            author=self.game.gameday.author,
            **kwargs,
        )

    def _warmed_url(self):
        url = reverse(
            LEAGUE_GAMEDAY_GAME_DETAIL,
            kwargs={"gameday_pk": self.game.gameday_id, "pk": self.game.pk},
        )
        # Warm the process-wide caches so the count is order-independent.
        cache.clear()
        self.client.get(url)
        return url

    def _events_table(self, response):
        info = response.context_data["info"]
        assert info["events_table_error"] is False
        assert info["events_table"] in response.content.decode()
        assert XSS not in info["split_score_table"]
        return info["events_table"]

    def test_period_markers_and_missed_tries_render_as_markup(self):
        self._log(GAME_START)
        self._log(
            PAT1,
            team=self.home,
            player=3,
            value=0,
            input="nicht verwandelt · Deflection #2",
        )

        url = self._warmed_url()
        with self.assertNumQueries(11):
            response = self.client.get(url)
        table = self._events_table(response)

        assert f"<b>{event_label(GAME_START)}</b>" in table
        missed_try = f"<s>{event_label(PAT1)}</s> #3 nicht verwandelt · Deflection #2"
        assert f"<td>{missed_try}</td>" in table
        assert "&lt;b&gt;" not in table
        assert "&lt;s&gt;" not in table

    def test_team_names_in_the_header_are_escaped_once(self):
        url = self._warmed_url()
        with self.assertNumQueries(11):
            response = self.client.get(url)
        table = self._events_table(response)

        assert f"<th>H {ESCAPED_XSS}</th>" in table
        assert "<th>A &amp; B</th>" in table
        assert XSS not in table

    def test_event_data_is_escaped(self):
        self._log(TOUCHDOWN, team=self.home, player=7, value=6, input=XSS)
        self._log(PAT1, team=self.home, player=7, value=0, input=XSS)
        self._log(TIMEOUT, team=self.away, input=XSS)
        self._log(CLOCK, input=XSS)
        self._log(XSS, team=self.away)

        url = self._warmed_url()
        with self.assertNumQueries(11):
            response = self.client.get(url)
        table = self._events_table(response)

        # One per event above plus the home team's column header.
        assert table.count(ESCAPED_XSS) == 6
        assert "<script" not in table
