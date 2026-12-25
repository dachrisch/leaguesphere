"""Tournament-day failures found by playing real league workflows (#3391)."""

import pathlib
import re
from collections import Counter
from unittest.mock import Mock

import pytest
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from gamedays.forms import (
    SCHEDULE_CHOICES,
    SCHEDULE_MAP,
    SCHEDULE_MAP_GROUPS_C,
    SCHEDULE_MAP_TEAMS_C,
)
from gamedays.management import schedule_manager
from gamedays.management.schedule_manager import (
    GroupSchedule,
    Schedule,
    ScheduleCreator,
    ScheduleTeamMismatchError,
    TeamNotExistent,
)
from gamedays.management.schedule_update import ScheduleUpdate, UpdateGameEntry
from gamedays.models import (
    Gameday,
    GamedayDesignerState,
    Gameinfo,
    Gameresult,
    Team,
)
from gamedays.tests.setup_factories.db_setup import DBSetup
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueGroupFactory,
    LeagueSeasonConfigFactory,
)

SCHEDULES = pathlib.Path(schedule_manager.__file__).parent / "schedules"
# their first games wait for the teams the organiser enters after day one
SECOND_DAYS = {"4_3_final8_day2"}
FORMATS = sorted({key for key, _label in SCHEDULE_CHOICES if key in SCHEDULE_MAP})


def _empty_gameday():
    # read back: the factory leaves the start time a string
    return Gameday.objects.get(pk=DBSetup().create_empty_gameday().pk)


def _team_count(schedule_format):
    return int(schedule_format.split("_")[0])


def _groups(schedule_format, teams, league_groups=None):
    """The wizard's groups for a format, filled with ``teams`` in order."""
    groups, start = [], 0
    for index, group in enumerate(SCHEDULE_MAP[schedule_format][SCHEDULE_MAP_GROUPS_C]):
        size = group[SCHEDULE_MAP_TEAMS_C]
        league_group = league_groups[index] if league_groups else None
        groups.append(
            GroupSchedule(
                name=league_group.name if league_group else f"Gruppe {index + 1}",
                league_group=league_group,
                teams=teams[start : start + size],
            )
        )
        start += size
    return groups


def _finish(gameinfo):
    """The home team wins; its goals grow with the pk, so no table ties."""
    results = {r.isHome: r for r in Gameresult.objects.filter(gameinfo=gameinfo)}
    home, away = results[True], results[False]
    home.fh, home.sh, home.pa = gameinfo.pk % 50 + 10, 6, 0
    away.fh, away.sh, away.pa = 0, 0, home.fh + home.sh
    home.save()
    away.save()
    gameinfo.status = Gameinfo.STATUS_COMPLETED
    gameinfo.save()


def _play(gameday, real_names):
    """Finish every game whose teams are known until none is left to play."""
    while True:
        playable = [
            game
            for game in Gameinfo.objects.filter(gameday=gameday).exclude(
                status=Gameinfo.STATUS_COMPLETED
            )
            if set(
                Gameresult.objects.filter(gameinfo=game).values_list(
                    "team__name", flat=True
                )
            )
            <= real_names
        ]
        if not playable:
            return
        for game in playable:
            _finish(game)


class ScheduleCreationTest(TestCase):
    # query-assertion-exempt: plays whole gamedays; no page's query count
    def setUp(self):
        self.gameday = _empty_gameday()

    def _create(self, schedule_format, league_groups=None):
        count = _team_count(schedule_format)
        self.teams = [f"A{n}" for n in range(1, count + 1)]
        DBSetup().create_teams("A", count)
        self.gameday.format = schedule_format
        self.gameday.save()
        ScheduleCreator(
            gameday=self.gameday,
            schedule=Schedule(
                schedule_format, _groups(schedule_format, self.teams, league_groups)
            ),
        ).create()

    # query-assertion-exempt: plays or creates schedules, not a page
    def test_missing_placeholder_teams_are_created(self):
        self._create("6_2")
        assert Gameinfo.objects.filter(gameday=self.gameday).count() == 11
        assert Team.objects.filter(name="P2 Gruppe 1").exists()

    # query-assertion-exempt: plays or creates schedules, not a page
    def test_errors_are_ordinary_exceptions(self):
        # a BaseException passes Django's handler: no error page, a dropped
        # connection instead
        assert issubclass(TeamNotExistent, Exception)
        assert issubclass(ScheduleTeamMismatchError, Exception)

    # query-assertion-exempt: plays or creates schedules, not a page
    def test_a_failure_keeps_the_existing_schedule(self):
        self._create("4_1")
        before = set(
            Gameinfo.objects.filter(gameday=self.gameday).values_list("pk", flat=True)
        )
        with pytest.raises(TeamNotExistent):
            ScheduleCreator(
                gameday=self.gameday,
                schedule=Schedule(
                    "4_1", [GroupSchedule("Gruppe 1", None, ["A1", "A2", "A3", "nope"])]
                ),
            ).create()
        after = set(
            Gameinfo.objects.filter(gameday=self.gameday).values_list("pk", flat=True)
        )
        assert after == before

    # query-assertion-exempt: plays or creates schedules, not a page
    def test_brackets_resolve_with_league_groups(self):
        groups = [
            LeagueGroupFactory(
                name=name, season=self.gameday.season, league=self.gameday.league
            )
            for name in ("Süd", "Nord")
        ]
        self._create("6_2", league_groups=groups)
        _play(self.gameday, set(self.teams))
        assert not Gameinfo.objects.filter(gameday=self.gameday).exclude(
            status=Gameinfo.STATUS_COMPLETED
        )


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt("creates schedules; no page's query count")
@pytest.mark.parametrize("schedule_format", FORMATS)
def test_every_offered_format_can_be_created(schedule_format):
    gameday = _empty_gameday()
    teams = [f"A{n}" for n in range(1, _team_count(schedule_format) + 1)]
    DBSetup().create_teams("A", len(teams))
    ScheduleCreator(
        gameday=gameday,
        schedule=Schedule(schedule_format, _groups(schedule_format, teams)),
    ).create()
    assert Gameinfo.objects.filter(gameday=gameday).exists()


def _schedule_groups(schedule_format):
    """The wizard's group sizes, or what a retired schedule file refers to."""
    if schedule_format in SCHEDULE_MAP:
        groups = SCHEDULE_MAP[schedule_format][SCHEDULE_MAP_GROUPS_C]
        return [group[SCHEDULE_MAP_TEAMS_C] for group in groups]
    text = (SCHEDULES / f"schedule_{schedule_format}.json").read_text("utf-8")
    slots = {(int(g), int(n)) for g, n in re.findall(r'"(\d+)_(\d+)"', text)}
    sizes = Counter(group for group, _team in slots)
    return [sizes[group] for group in sorted(sizes)]


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt("plays whole gamedays; no page's query count")
@pytest.mark.parametrize(
    "schedule_format",
    sorted(
        {path.stem.removeprefix("update_") for path in SCHEDULES.glob("update_*")}
        - SECOND_DAYS
    ),
)
def test_every_bracket_can_be_played_to_the_end(schedule_format):
    sizes = _schedule_groups(schedule_format)
    gameday = _empty_gameday()
    gameday.format = schedule_format
    gameday.save()
    teams = [f"A{n}" for n in range(1, sum(sizes) + 1)]
    DBSetup().create_teams("A", len(teams))
    groups, start = [], 0
    for index, size in enumerate(sizes, start=1):
        groups.append(
            GroupSchedule(f"Gruppe {index}", None, teams[start : start + size])
        )
        start += size
    ScheduleCreator(
        gameday=gameday, schedule=Schedule(schedule_format, groups)
    ).create()
    _play(gameday, set(teams))
    waiting = Gameinfo.objects.filter(gameday=gameday).exclude(
        status=Gameinfo.STATUS_COMPLETED
    )
    assert not list(waiting)


def test_a_first_match_without_a_match_says_so():
    side = UpdateGameEntry(
        {"standing": "PO", "points": 0, "first_match": [{"place": 1, "standing": "P"}]}
    )
    wrapper = Mock()
    wrapper.get_teams_by.return_value = ["A1"]
    wrapper.get_team_by.return_value = "A2"
    with pytest.raises(LookupError, match="PO"):
        ScheduleUpdate._team_for(wrapper, side)


class DesignerReadTest(TestCase):
    def setUp(self):
        self.gameday = _empty_gameday()
        DBSetup().create_teams("A", 6)
        self.teams = [f"A{n}" for n in range(1, 7)]
        self.gameday.format = "6_2"
        self.gameday.status = Gameday.STATUS_PUBLISHED
        self.gameday.save()
        ScheduleCreator(
            gameday=self.gameday,
            schedule=Schedule("6_2", _groups("6_2", self.teams)),
        ).create()
        self.url = reverse("gameday-designer-state", kwargs={"pk": self.gameday.pk})

    def _unfinished(self):
        return Gameinfo.objects.filter(gameday=self.gameday).exclude(
            status=Gameinfo.STATUS_COMPLETED
        )

    def test_reading_the_state_of_a_published_gameday_writes_nothing(self):
        self.client.get(self.url)  # warm the content type and rollout caches
        with self.assertNumQueries(5):  # all of them reads
            response = self.client.get(self.url)
        assert response.status_code == 200
        assert response.json()["state_data"]["metadata"]["name"] == self.gameday.name
        assert not GamedayDesignerState.objects.exists()
        _play(self.gameday, set(self.teams))
        assert not self._unfinished().exists()

    # query-assertion-exempt: plays a whole gameday
    def test_an_empty_state_from_an_earlier_read_does_not_stop_the_bracket(self):
        for state_data in ({}, {"nodes": [], "edges": []}):
            GamedayDesignerState.objects.update_or_create(
                gameday=self.gameday, defaults={"state_data": state_data}
            )
            Gameinfo.objects.filter(gameday=self.gameday).delete()
            ScheduleCreator(
                gameday=self.gameday,
                schedule=Schedule("6_2", _groups("6_2", self.teams)),
            ).create()
            _play(self.gameday, set(self.teams))
            assert not self._unfinished().exists(), state_data

    # query-assertion-exempt: the guard, not a page
    def test_an_empty_state_does_not_block_the_migration(self):
        GamedayDesignerState.objects.create(gameday=self.gameday, state_data={})
        self.client.force_login(User.objects.create_superuser("migrate"))
        response = self.client.put(
            self.url,
            {"state_data": {"nodes": [{"id": "1", "type": "field"}], "edges": []}},
            content_type="application/json",
        )
        assert response.status_code == 200


class ScheduleWizardTest(TestCase):
    def setUp(self):
        self.gameday = _empty_gameday()
        self.client.force_login(User.objects.create_superuser("wizard"))
        self.url = reverse(
            "league-gameday-gameinfos-wizard", kwargs={"pk": self.gameday.pk}
        )

    def _first_step(self, **fields):
        return self.client.post(
            self.url,
            {
                "gameinfo_wizard-current_step": "field-group-step",
                "field-group-step-number_groups": "2",
                "field-group-step-number_fields": "2",
                "field-group-step-format": "6_2",
                **{f"field-group-step-{key}": value for key, value in fields.items()},
            },
        )

    # query-assertion-exempt: a form error, not a page's query count
    def test_wrong_number_of_league_groups_is_a_form_error(self):
        group = LeagueGroupFactory(
            name="Süd", season=self.gameday.season, league=self.gameday.league
        )
        response = self._first_step(group_names=[group.pk])
        assert response.status_code == 200
        assert "group_names" in response.context["form"].errors

    # query-assertion-exempt: a form error, not a page's query count
    def test_one_team_in_two_groups_is_a_form_error(self):
        teams = DBSetup().create_teams("A", 5)
        assert self._first_step().status_code == 200
        ids = [team.pk for team in teams]
        response = self.client.post(
            self.url,
            {
                "gameinfo_wizard-current_step": "gameday-format",
                "gameday-format-TOTAL_FORMS": "2",
                "gameday-format-INITIAL_FORMS": "0",
                "gameday-format-0-group": ids[:3],
                "gameday-format-0-group_name": "Gruppe 1",
                "gameday-format-1-group": ids[2:],
                "gameday-format-1-group_name": "Gruppe 2",
            },
        )
        assert response.status_code == 200
        assert response.context["form"].non_form_errors()
        assert not Gameinfo.objects.filter(gameday=self.gameday).exists()


class GamedayWithoutTeamsTest(TestCase):
    # query-assertion-exempt: the page must render; its count is pinned elsewhere
    def test_public_page_of_a_schedule_without_teams(self):
        gameday = _empty_gameday()
        LeagueSeasonConfigFactory(league=gameday.league, season=gameday.season)
        gameday.status = Gameday.STATUS_PUBLISHED
        gameday.save()
        game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled="10:00",
            field=1,
            stage="Vorrunde",
            standing="Gruppe 1",
            officials=DBSetup().create_teams("A", 1)[0],
        )
        Gameresult.objects.create(gameinfo=game, team=None, isHome=True)
        Gameresult.objects.create(gameinfo=game, team=None, isHome=False)
        response = self.client.get(
            reverse("league-gameday-detail", kwargs={"pk": gameday.pk})
        )
        assert response.status_code == 200
