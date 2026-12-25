"""A result corrected in the classic schedule form reaches the event log.

The feed and the liveticker serve a v2-owned game from its ``GameState``, so
the form has to record the edit like the result API does (#3423, bug 10).
"""

from datetime import time
from unittest.mock import patch

import pytest
from django.contrib.messages import get_messages
from django.core.cache import cache
from django.urls import reverse
from django.utils.translation import gettext
from webtest import TestResponse

from gameevents.models import GameEvent, GameState
from gameevents.service.append import (
    _sync_halftime,
    append_submission,
    project_game,
)
from gameevents.service.projector import GameEventValue, InvalidEnvelope
from gameevents.service.result import record_result_correction
from gameevents.tests.api.support import make_game
from gamedays.constants import LEAGUE_GAMEDAY_GAMEINFOS_UPDATE
from gamedays.forms import get_gameinfo_formset
from gamedays.models import Gameday, GamedayDesignerState, Gameinfo, Gameresult, Team
from gamedays.tests.setup_factories.factories import UserFactory
from gamedays.wizard import GAMEINFO_STEP

pytestmark = pytest.mark.django_db


@pytest.fixture
def staff(client):
    user = UserFactory(is_staff=True)
    client.force_login(user)
    return user


def url_of(game):
    return reverse(LEAGUE_GAMEDAY_GAMEINFOS_UPDATE, kwargs={"pk": game.gameday_id})


def form_data(game, scores=(None, None, None, None), index=0, **changes):
    """The schedule form as the browser posts it, with the row of one game."""
    # the form only offers the groups its games already have
    Gameinfo.objects.filter(pk=game.pk).update(standing="Gruppe 1")
    rows = {row.isHome: row for row in Gameresult.objects.filter(gameinfo=game)}
    row = {
        "id": game.pk,
        "scheduled": "10:00",
        "field": game.field,
        "stage": "Hauptrunde",
        "standing": "Gruppe 1",
        "status": "beendet",
        "officials": game.officials_id,
        "home": rows[True].team_id,
        "away": rows[False].team_id,
        **dict(zip(("fh_home", "sh_home", "fh_away", "sh_away"), scores)),
        **changes,
    }
    return {
        f"{GAMEINFO_STEP}-TOTAL_FORMS": index + 1,
        f"{GAMEINFO_STEP}-INITIAL_FORMS": index + 1,
        **{
            f"{GAMEINFO_STEP}-{index}-{name}": value
            for name, value in row.items()
            if value is not None
        },
    }


def stored_scores(game):
    return [
        (row.fh, row.sh)
        for row in Gameresult.objects.filter(gameinfo=game).order_by("-isHome")
    ]


def set_scores(game, home, away):
    for is_home, (fh, sh) in ((True, home), (False, away)):
        Gameresult.objects.filter(gameinfo=game, isHome=is_home).update(fh=fh, sh=sh)


def corrections(game):
    return GameEvent.objects.filter(game=game, type="correction", code="result")


def feed_state(client, game):
    return client.get(reverse("api-game-feed", kwargs={"game_id": game.pk})).json()[
        "state"
    ]


# query-assertion-exempt: behaviour of the whole edit; the next test pins the cost
def test_a_corrected_result_reaches_the_feed(client, staff, v2_game):
    response = client.post(url_of(v2_game), form_data(v2_game, (6, 6, 6, 12)))

    assert response.status_code == 302, response.context["form"].errors
    assert stored_scores(v2_game) == [(6, 6), (6, 12)]
    [correction] = corrections(v2_game)
    assert correction.source == GameEvent.Source.STAFF
    assert correction.author == staff
    state = feed_state(client, v2_game)
    assert (state["score_home"], state["score_away"]) == (12, 18)


def test_only_a_changed_score_records_something(
    client, staff, v2_game, django_assert_num_queries
):
    # The projection is behind on purpose: an edit that leaves the score alone
    # is not a correction, even when recording it would change the feed.
    set_scores(v2_game, (6, 6), (6, 6))
    data = form_data(v2_game, (6, 6, 6, 6), scheduled="11:30")
    # Warm the process-wide caches so the count is order-independent.
    cache.clear()
    client.get(url_of(v2_game))
    # 3 of them move the gameday's status (lock, open games, update)
    with django_assert_num_queries(48):
        client.post(url_of(v2_game), data)

    assert str(Gameinfo.objects.get(pk=v2_game.pk).scheduled) == "11:30:00"
    assert not corrections(v2_game).exists()


# query-assertion-exempt: behaviour of the whole edit, see the cost test above
def test_a_game_without_events_gets_none(client, staff):
    game, _home, _away = make_game("form-legacy")

    client.post(url_of(game), form_data(game, (6, 6, 6, 12)))

    assert stored_scores(game) == [(6, 6), (6, 12)]
    assert not GameEvent.objects.filter(game=game).exists()


# query-assertion-exempt: behaviour of the whole edit, see the cost test above
def test_a_deleted_game_is_not_corrected(client, staff, v2_game):
    kept, _home, _away = make_game("form-kept")
    Gameinfo.objects.filter(pk=kept.pk).update(gameday=v2_game.gameday)
    data = form_data(v2_game, (6, 6, 6, 12), DELETE="on") | form_data(kept, index=1)

    response = client.post(url_of(v2_game), data)

    assert response.status_code == 302
    assert not Gameinfo.objects.filter(pk=v2_game.pk).exists()


# query-assertion-exempt: behaviour of the whole edit, see the cost test above
def test_a_failed_correction_rolls_the_edit_back(client, staff, v2_game):
    before = stored_scores(v2_game)
    with patch(
        "gamedays.service.gameday_form_service.record_result_correction",
        side_effect=InvalidEnvelope("broken log"),
    ):
        response = client.post(url_of(v2_game), form_data(v2_game, (6, 6, 6, 12)))

    assert response.status_code == 302
    assert response.url == url_of(v2_game)
    assert [str(message) for message in get_messages(response.wsgi_request)] == [
        gettext("gamedays.results.event_log_failed")
    ]
    assert stored_scores(v2_game) == before
    assert GameState.objects.get(game=v2_game).score_home == 0


def finish(game, home, away):
    """The game as the scorecard leaves it after the final whistle."""
    set_scores(game, home, away)
    record_result_correction(game)
    Gameinfo.objects.filter(pk=game.pk).update(
        status=Gameinfo.STATUS_COMPLETED,
        gameStarted=time(10, 0, 5, 123456),
        gameHalftime=time(10, 20, 7, 654321),
        gameFinished=time(10, 45, 9, 111111),
    )


def page_data(client, game):
    """The schedule form of the page, as a browser posts it unchanged."""
    response = client.get(url_of(game))
    page = TestResponse(response.content, headerlist=[("Content-Type", "text/html")])
    page.charset = "utf-8"
    form = next(
        form
        for form in page.forms.values()
        if f"{GAMEINFO_STEP}-TOTAL_FORMS" in form.fields
    )
    data = {name: value for name, value in form.submit_fields() if value}
    # a time input drops a value with more than three decimals
    times = ("gameStarted", "gameHalftime", "gameFinished")
    return {
        name: value
        for name, value in data.items()
        if not (name.endswith(times) and len(value) > len("10:00:00.000"))
    }


# query-assertion-exempt: behaviour of the whole edit; the pinned edit above has the cost
def test_a_correction_keeps_the_times_and_the_status(client, staff, v2_game):
    Gameinfo.objects.filter(pk=v2_game.pk).update(
        stage="Hauptrunde", standing="Gruppe 1"
    )
    finish(v2_game, (6, 6), (6, 6))

    data = page_data(client, v2_game)
    response = client.post(url_of(v2_game), data | {f"{GAMEINFO_STEP}-0-sh_away": 12})

    assert response.status_code == 302, response.context["form"].errors
    assert stored_scores(v2_game) == [(6, 6), (6, 12)]
    v2_game.refresh_from_db()
    assert v2_game.status == Gameinfo.STATUS_COMPLETED
    assert v2_game.gameStarted == time(10, 0, 5)
    assert v2_game.gameHalftime == time(10, 20, 7)
    assert v2_game.gameFinished == time(10, 45, 9)


# query-assertion-exempt: behaviour of the whole edit; the pinned edit above has the cost
def test_a_correction_without_a_half_time_keeps_a_finished_game_finished(
    client, staff, v2_game
):
    half_time = GameEventValue(
        type=GameEvent.Type.PERIOD, code="half_time", period=2, client_id="h"
    )
    append_submission(
        v2_game,
        [half_time],
        client_id="h",
        source=GameEvent.Source.V2,
        write_rows=True,
    )

    client.post(url_of(v2_game), form_data(v2_game, (6, 6, 6, 12)))

    v2_game.refresh_from_db()
    assert v2_game.status == Gameinfo.STATUS_COMPLETED
    assert v2_game.gameHalftime is None


# query-assertion-exempt: behaviour of the whole edit; the pinned edit above has the cost
def test_the_bracket_follows_the_corrected_score(client, staff, v2_game):
    seen = []

    def resolve(game):
        seen.append(stored_scores(game))

    with patch("gamedays.service.schedule_strategies.resolve", resolve):
        client.post(url_of(v2_game), form_data(v2_game, (6, 6, 6, 12)))

    assert seen[-1] == [(6, 6), (6, 12)]


@pytest.fixture
def final(v2_game):
    """The final behind ``v2_game``, a tied semi-final without a winner."""
    game, _home, _away = make_game("form-final")
    Gameinfo.objects.filter(pk=game.pk).update(
        gameday=v2_game.gameday, stage="Finalrunde", standing="Finale"
    )
    open_slot = Team.objects.create(name="Gewinner HF2", description="Gewinner HF2")
    Gameresult.objects.filter(gameinfo=game).update(fh=None, sh=None, pa=None)
    Gameresult.objects.filter(gameinfo=game, isHome=False).update(team=open_slot)
    Gameinfo.objects.filter(pk=v2_game.pk).update(stage="Finalrunde", standing="HF2")
    winner = {"type": "winner", "matchName": "HF2"}
    nodes = [
        {"id": "hf2", "type": "game", "data": {"standing": "HF2"}},
        {
            "id": "final",
            "type": "game",
            "data": {"standing": "Finale", "awayTeamDynamic": winner},
        },
    ]
    GamedayDesignerState.objects.create(
        gameday=v2_game.gameday, state_data={"nodes": nodes, "edges": []}
    )
    finish(v2_game, (6, 6), (6, 6))
    return game


@pytest.mark.parametrize("final_time", [None, "18:30"])
# query-assertion-exempt: behaviour of the whole edit; the pinned edit above has the cost
def test_a_corrected_tie_sends_the_winner_to_the_final(
    client, staff, v2_game, final, final_time
):
    data = page_data(client, v2_game)
    row = {
        int(value): name.removesuffix("id")
        for name, value in data.items()
        if name.endswith("-id")
    }
    data[f"{row[v2_game.pk]}sh_away"] = "12"
    if final_time:
        data[f"{row[final.pk]}scheduled"] = final_time

    response = client.post(url_of(v2_game), data)

    assert response.status_code == 302, response.context["form"].errors
    winner = Gameresult.objects.get(gameinfo=v2_game, isHome=False).team
    assert Gameresult.objects.get(gameinfo=final, isHome=False).team == winner


# query-assertion-exempt: compares the posted form with the stored games only
def test_an_untouched_row_is_not_changed(v2_game, final, client, staff):
    data = page_data(client, v2_game)
    formset = get_gameinfo_formset()(
        data,
        queryset=Gameinfo.objects.filter(gameday=v2_game.gameday),
        prefix=GAMEINFO_STEP,
        form_kwargs={
            "group_choices": [("HF2", "HF2"), ("Finale", "Finale")],
            "field_choices": [("1", "Feld 1")],
        },
    )

    assert [form.changed_data for form in formset] == [[], []]


# query-assertion-exempt: behaviour of the whole edit; the pinned edit above has the cost
def test_a_new_game_with_a_result_moves_the_bracket_on(client, staff, v2_game):
    row = f"{GAMEINFO_STEP}-0-"
    first = form_data(v2_game)
    second = {
        name.replace(row, f"{GAMEINFO_STEP}-1-"): value
        for name, value in form_data(v2_game, (6, 0, 0, 0)).items()
        if name.startswith(row) and name != f"{row}id"
    }

    with patch("gamedays.service.schedule_strategies.resolve") as resolve:
        response = client.post(
            url_of(v2_game),
            {**second, **first, f"{GAMEINFO_STEP}-TOTAL_FORMS": 2},
        )

    assert response.status_code == 302, response.context["form"].errors
    created = Gameinfo.objects.exclude(pk=v2_game.pk).get()
    assert stored_scores(created) == [(6, 0), (0, 0)]
    assert resolve.call_args.args == (created,)
    assert not corrections(created).exists()


def test_an_undone_half_time_keeps_a_finished_game_finished(
    v2_game, django_assert_num_queries
):
    v2_game.status = Gameinfo.STATUS_COMPLETED
    v2_game.gameHalftime = time(10, 20)
    state = project_game(v2_game).state

    # the save of a finished game resolves the bracket again
    with django_assert_num_queries(8):
        _sync_halftime(v2_game, state, undo_half=True)

    assert v2_game.gameHalftime is None
    assert v2_game.status == Gameinfo.STATUS_COMPLETED


@pytest.mark.parametrize(
    "scores, after",
    [
        ((6, 6, 6, 12), Gameday.STATUS_COMPLETED),
        ((None,) * 4, Gameday.STATUS_DRAFT),
    ],
)
# query-assertion-exempt: outcome; the pinned edit above includes the status check
def test_an_entered_score_moves_a_draft(client, staff, v2_game, scores, after):
    Gameday.objects.filter(pk=v2_game.gameday_id).update(status=Gameday.STATUS_DRAFT)

    response = client.post(
        url_of(v2_game), form_data(v2_game, scores, scheduled="11:30")
    )

    assert response.status_code == 302, response.context["form"].errors
    assert Gameday.objects.get(pk=v2_game.gameday_id).status == after
