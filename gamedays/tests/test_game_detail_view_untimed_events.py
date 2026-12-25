from http import HTTPStatus

import pandas as pd
import pytest
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from gamedays.constants import LEAGUE_GAMEDAY_GAME_DETAIL
from gamedays.models import TeamLog
from gamedays.service.gameday_service import GamedayGameService, event_label
from gamedays.tests.setup_factories.db_setup import DBSetup
from gameevents.service.vocabulary import CLOCK, TIMEOUT


@pytest.mark.parametrize("blank", [None, float("nan"), "", " "])
def test_an_event_without_a_time_is_just_its_label(blank):
    timeout = pd.Series({"event": TIMEOUT, "value": 0, "player": "", "input": blank})
    clock = pd.Series({"event": CLOCK, "input": blank})

    assert GamedayGameService._format_event_with_player(timeout) == (
        event_label(TIMEOUT).strip()
    )
    assert GamedayGameService._format_event(clock) == event_label(CLOCK)


def test_an_event_with_a_time_keeps_it():
    timeout = pd.Series({"event": TIMEOUT, "value": 0, "player": "", "input": "5:7"})
    clock = pd.Series({"event": CLOCK, "input": "5:7"})

    assert GamedayGameService._format_event_with_player(timeout).endswith(" @ 5:07")
    assert GamedayGameService._format_event(clock).endswith(": 5:07")


class TestGameDetailWithoutEventTimes(TestCase):
    """The scorecard's time is optional, so the public page must open without it."""

    def test_page_opens_with_an_untimed_timeout_and_clock_row(self):
        game = DBSetup().create_teamlog_home_and_away()
        team = game.gameresult_set.get(isHome=True).team
        for sequence, event in enumerate((TIMEOUT, CLOCK), start=100):
            TeamLog.objects.create(
                gameinfo=game,
                team=team,
                sequence=sequence,
                event=event,
                input=None,
                half=2,
                author=game.gameday.author,
            )

        url = reverse(
            LEAGUE_GAMEDAY_GAME_DETAIL,
            kwargs={"gameday_pk": game.gameday_id, "pk": game.pk},
        )
        # Warm the process-wide caches so the count is order-independent.
        cache.clear()
        self.client.get(url)
        with self.assertNumQueries(11):
            response = self.client.get(url)

        assert response.status_code == HTTPStatus.OK
        table = response.context_data["info"]["events_table"]
        assert f"<td>{event_label(TIMEOUT).strip()}</td>" in table
        assert f"<td>{event_label(CLOCK)}</td>" in table
