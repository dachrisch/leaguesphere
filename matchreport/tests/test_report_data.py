from datetime import date, time
from http import HTTPStatus

from django.test import SimpleTestCase, TestCase

from gameevents.service.vocabulary import PENALTY
from gameevents.tests.api.support import login, make_game, post_events, sub_id
from gamedays.models import (
    Gameday,
    Gameinfo,
    GameOfficial,
    Gameresult,
    GameSetup,
    Person,
    Team,
    TeamLog,
)
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameOfficialFactory,
    TeamFactory,
    TeamLogFactory,
    UserFactory,
)
from league_table.models import LeagueSeasonConfig
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
)
from matchreport.service.licenses import expired_on
from matchreport.service.report_data import load_gameday_report
from matchreport.tests.report_fixtures import (
    CONDUCT,
    GROSS_CONDUCT,
    add_penalty,
    add_conduct_penalty,
    add_sideline,
    report_gameday,
    roster_player,
)
from officials.tests.setup_factories.factories_officials import (
    OfficialFactory,
    OfficialLicenseFactory,
    OfficialLicenseHistoryFactory,
)
from passcheck.models import PasscheckVerification, TeamRelationship
from roster.models import Player

# game infos, results, setups, officials, penalties + 2 for the compliance
# check of a gameday without a LeagueSeasonConfig
EXPECTED = 9
# + rosters, passchecks, team relationships
EXPECTED_WITH_ROSTERS = EXPECTED + 4


def _official_with_licence(created_at, name="F2"):
    official = OfficialFactory(team=TeamFactory(name="Refs", description="Refs e.V."))
    OfficialLicenseHistoryFactory(
        official=official,
        license=OfficialLicenseFactory(name=name),
        created_at=created_at,
    )
    return official


class TestLoadGamedayReport(TestCase):
    def test_maps_a_finished_game(self):
        gameday = report_gameday()
        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        game = report.games[0]
        assert (game.number, game.home.name, game.home.total) == (1, "Adler Demo", 20)
        assert (game.away.total, game.away.penalties_fh, game.away.penalties_sh) == (
            12,
            1,
            0,
        )
        assert (game.started, game.finished) == (time(11, 2), time(11, 41))
        assert (game.home.captain, game.note) == ("Muster", "Unterbrechung")
        assert [o.position for o in game.officials] == ["Referee"]
        assert game.penalties[0].jersey == "9"

    def test_maps_the_remaining_fields(self):
        gameday = report_gameday()
        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        game = report.games[0]
        assert report.gameday == gameday
        assert (game.scheduled, game.field) == (time(10, 0), 1)
        assert game.status == Gameinfo.STATUS_COMPLETED
        assert game.officiating_team == "Falken Demo"
        assert (game.home.fh, game.home.sh, game.away.captain) == (13, 7, "Fiktiv")
        assert game.home.team_id == Gameresult.objects.get(isHome=True).team_id
        penalty = game.penalties[0]
        assert (penalty.half, penalty.time, penalty.team, penalty.penalty) == (
            1,
            time(11, 20),
            "Bären Demo",
            "Holding",
        )
        official = game.officials[0]
        assert (official.name, official.team, official.official_id) == (
            "Schmidt",
            "",
            None,
        )
        assert (official.license, official.license_expired_on) == ("", None)
        assert game.violations == []

    def test_every_team_is_shown_by_its_description(self):
        gameday = report_gameday()
        for team in Team.objects.all():
            Team.objects.filter(pk=team.pk).update(description=f"{team.name} e.V.")

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        game = report.games[0]

        assert game.officiating_team == "Falken Demo e.V."
        assert (game.home.name, game.away.name) == (
            "Adler Demo e.V.",
            "Bären Demo e.V.",
        )
        assert game.penalties[0].team == "Bären Demo e.V."

    def test_query_count_does_not_grow_with_games(self):
        gameday = report_gameday(games=6)
        with self.assertNumQueries(EXPECTED):
            assert len(load_gameday_report(gameday, rosters=False).games) == 6

    def test_games_are_numbered_by_schedule_and_field(self):
        gameday = report_gameday(games=3)
        first, second, third = Gameinfo.objects.filter(gameday=gameday).order_by("pk")
        Gameinfo.objects.filter(pk=first.pk).update(scheduled=time(13, 0), field=1)
        Gameinfo.objects.filter(pk=second.pk).update(scheduled=time(12, 0), field=2)

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)

        assert [(g.number, g.gameinfo_id) for g in report.games] == [
            (1, third.pk),
            (2, second.pk),
            (3, first.pk),
        ]

    def test_unfinished_game_has_blank_score(self):
        gameday = report_gameday()
        Gameresult.objects.update(fh=None, sh=None)
        Gameinfo.objects.update(gameStarted=None, gameFinished=None)

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        game = report.games[0]

        assert (game.home.total, game.away.total) == (None, None)
        assert (game.started, game.finished) == (None, None)

    def test_missing_half_counts_as_zero(self):
        gameday = report_gameday()
        Gameresult.objects.filter(isHome=True).update(sh=None)
        Gameresult.objects.filter(isHome=False).update(fh=None)

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        game = report.games[0]

        assert (game.home.total, game.away.total) == (13, 6)

    def test_missing_team_and_player_number_are_blank(self):
        gameday = report_gameday()
        Gameresult.objects.filter(isHome=False).update(team=None)
        TeamLog.objects.update(team=None, player=None, input=None)

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        game = report.games[0]

        assert (game.away.team_id, game.away.name) == (None, "")
        penalty = game.penalties[0]
        assert (penalty.team, penalty.jersey, penalty.penalty) == ("", "", "")
        # a penalty without a team belongs to no side, not to the teamless one
        assert (game.away.penalties_fh, game.away.penalties_sh) == (0, 0)

    def test_missing_result_and_setup_are_blank(self):
        gameday = report_gameday()
        Gameresult.objects.all().delete()
        GameSetup.objects.all().delete()

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        game = report.games[0]

        for side in (game.home, game.away):
            assert (side.team_id, side.name, side.captain) == (None, "", "")
            assert (side.fh, side.sh, side.total) == (None, None, None)
        assert game.note == ""

    def test_setup_without_note_has_blank_note(self):
        gameday = report_gameday()
        GameSetup.objects.update(note=None)

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        assert report.games[0].note == ""

    def test_penalties_are_ordered_and_counted_per_half(self):
        gameday = report_gameday()
        first = TeamLog.objects.get()
        for half, created_time, player in (
            (2, time(11, 5), 3),
            (1, time(11, 10), 2),
        ):
            TeamLogFactory(
                gameinfo=first.gameinfo,
                team=first.team,
                sequence=2,
                player=player,
                event=PENALTY,
                half=half,
                created_time=created_time,
            )

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        game = report.games[0]

        assert [p.jersey for p in game.penalties] == ["2", "9", "3"]
        assert (game.away.penalties_fh, game.away.penalties_sh) == (2, 1)
        assert (game.home.penalties_fh, game.home.penalties_sh) == (0, 0)

    def test_deleted_penalty_is_ignored(self):
        gameday = report_gameday()
        TeamLog.objects.update(isDeleted=True)

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        game = report.games[0]

        assert game.penalties == []
        assert game.away.penalties_fh == 0

    def test_officials_sorted_by_position(self):
        gameday = report_gameday()
        gameinfo = Gameinfo.objects.get()
        for position in (
            "Timekeeper",
            "Scorecard Judge",
            "Side Judge",
            "Field Judge",
            "Down Judge",
        ):
            GameOfficialFactory(gameinfo=gameinfo, name=None, position=position)

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        officials = report.games[0].officials

        assert [o.position for o in officials] == [
            "Referee",
            "Down Judge",
            "Field Judge",
            "Side Judge",
            "Scorecard Judge",
            "Timekeeper",
        ]
        assert officials[1].name == ""

    def test_valid_licence(self):
        gameday = report_gameday()
        official = _official_with_licence(date(2027, 3, 1))
        GameOfficial.objects.update(official=official)

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        row = report.games[0].officials[0]

        assert (row.official_id, row.team) == (official.pk, "Refs e.V.")
        assert (row.license, row.license_expired_on) == ("F2", None)
        assert row.game_official_id == GameOfficial.objects.get().pk

    def test_expired_licence(self):
        gameday = report_gameday()
        GameOfficial.objects.update(official=_official_with_licence(date(2026, 1, 10)))

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        row = report.games[0].officials[0]

        assert row.license == ""
        assert row.license_expired_on == date(2027, 1, 10)

    def test_violations_are_reported_per_game(self):
        gameday = report_gameday(games=2)
        LeagueSeasonConfigFactory(league=gameday.league, season=gameday.season)
        LeagueSeasonConfig.objects.update(
            check_officials_automatically=True, min_officials_per_game=1
        )
        first, second = Gameinfo.objects.order_by("scheduled")
        GameOfficial.objects.filter(gameinfo=first).update(
            official=_official_with_licence(date(2027, 3, 1))
        )

        # + excluded gamedays, game infos, officials, licence history
        with self.assertNumQueries(13):
            report = load_gameday_report(gameday, rosters=False)

        assert report.compliance.is_checked
        assert report.game(first.pk).violations == []
        assert report.game(second.pk).violations

    def test_game_returns_none_for_foreign_id(self):
        foreign_id = Gameinfo.objects.get(gameday=report_gameday()).pk
        gameday = report_gameday()
        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)

        assert report.game(foreign_id) is None
        assert report.game(report.games[0].gameinfo_id) is report.games[0]

    def test_gameday_without_games(self):
        gameday = GamedayFactory()

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        assert report.games == []


class TestConductNumbers(TestCase):
    def _gameday(self, payload, player=None) -> Gameday:
        gameday = report_gameday()
        add_conduct_penalty(gameday.gameinfo_set.get(), payload, player)
        return gameday

    def _jersey(self, gameday) -> str:
        report = load_gameday_report(gameday, rosters=False)
        return report.games[0].penalties[0].jersey

    def test_numbers_come_from_the_payload(self):
        gameday = self._gameday({"unsportsmanlike": " 12, 14 "})
        with self.assertNumQueries(EXPECTED):
            assert self._jersey(gameday) == "12, 14"

    def test_the_number_on_the_row_wins(self):
        gameday = self._gameday({"unsportsmanlike": "12"}, player=9)
        with self.assertNumQueries(EXPECTED):
            assert self._jersey(gameday) == "9"

    def test_number_zero_is_shown(self):
        gameday = self._gameday({}, player=0)
        with self.assertNumQueries(EXPECTED):
            assert self._jersey(gameday) == "0"

    def test_no_payload_entry_is_blank(self):
        gameday = self._gameday({})
        with self.assertNumQueries(EXPECTED):
            assert self._jersey(gameday) == ""

    def test_a_number_instead_of_text_is_blank(self):
        gameday = self._gameday({"unsportsmanlike": 5})
        with self.assertNumQueries(EXPECTED):
            assert self._jersey(gameday) == ""

    def test_blank_text_is_blank(self):
        gameday = self._gameday({"unsportsmanlike": "  "})
        with self.assertNumQueries(EXPECTED):
            assert self._jersey(gameday) == ""

    def test_a_penalty_submitted_by_the_field_app_keeps_its_numbers(self):
        gameday = GamedayFactory()
        game, _home, _away = make_game("conduct")
        Gameinfo.objects.filter(pk=game.pk).update(gameday=gameday)
        login(self.client)
        item = {
            "type": "penalty",
            "code": "Unsportliches Verhalten Defense",
            "side": "away",
            "player": None,
            "period": 1,
            "payload": {
                "yardage": 10,
                "nextDown": "repeat",
                "unsportsmanlike": "12 14",
            },
        }
        # query-assertion-exempt: the write is the events API's, tested there
        response = post_events(
            self.client, game, {"events": [item], "client_id": sub_id(1)}
        )
        assert response.status_code == HTTPStatus.CREATED

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)

        assert [p.jersey for p in report.games[0].penalties] == ["12 14"]


class TestEjections(TestCase):
    def setUp(self):
        self.gameday = report_gameday()
        self.game = self.gameday.gameinfo_set.get()

    def _ejections(self) -> list[tuple[str, str, str]]:
        report = load_gameday_report(self.gameday, rosters=False)
        return [(e.team, e.jersey, e.reason) for e in report.games[0].ejections]

    def test_a_disqualification_ejects(self):
        add_penalty(self.game, GROSS_CONDUCT, player=4)

        with self.assertNumQueries(EXPECTED):
            assert self._ejections() == [("Bären Demo", "4", GROSS_CONDUCT)]

    def test_the_second_conduct_call_ejects_once(self):
        add_penalty(self.game, CONDUCT, player=12)
        add_penalty(self.game, CONDUCT, player=12)
        add_penalty(self.game, CONDUCT, player=12)

        with self.assertNumQueries(EXPECTED):
            assert self._ejections() == [
                ("Bären Demo", "12", "Zweites Unsportliches Verhalten")
            ]

    def test_numbers_of_the_free_text_count(self):
        add_conduct_penalty(self.game, {"unsportsmanlike": "12, 7"})
        TeamLog.objects.filter(gameinfo=self.game).update(input=CONDUCT)
        add_penalty(self.game, CONDUCT, player=7)

        with self.assertNumQueries(EXPECTED):
            assert self._ejections() == [
                ("Bären Demo", "7", "Zweites Unsportliches Verhalten")
            ]

    def test_a_number_twice_in_one_call_counts_once(self):
        add_conduct_penalty(self.game, {"unsportsmanlike": "12 und 12"})
        TeamLog.objects.filter(gameinfo=self.game).update(input=CONDUCT)

        with self.assertNumQueries(EXPECTED):
            assert self._ejections() == []

    def test_the_same_number_on_both_teams_does_not_add_up(self):
        add_penalty(self.game, CONDUCT, player=12)
        add_penalty(self.game, CONDUCT, player=12, team="Adler Demo")

        with self.assertNumQueries(EXPECTED):
            assert self._ejections() == []

    def test_text_that_is_no_jersey_number_is_ignored(self):
        # 120 is no jersey number
        add_conduct_penalty(self.game, {"unsportsmanlike": "120"})
        TeamLog.objects.filter(gameinfo=self.game).update(input=CONDUCT)
        add_penalty(self.game, CONDUCT)
        add_penalty(self.game, CONDUCT)
        with self.assertNumQueries(EXPECTED):
            assert self._ejections() == []

    def test_an_endless_digit_string_is_ignored(self):
        # Python refuses to convert more than 4300 digits
        add_conduct_penalty(self.game, {"unsportsmanlike": "1" * 5000})
        TeamLog.objects.filter(gameinfo=self.game).update(input=CONDUCT)

        with self.assertNumQueries(EXPECTED):
            assert self._ejections() == []

    def test_leading_zeros_count_and_other_scripts_do_not(self):
        add_conduct_penalty(self.game, {"unsportsmanlike": "007, \u0661\u0662"})
        TeamLog.objects.filter(gameinfo=self.game).update(input=CONDUCT)
        add_penalty(self.game, CONDUCT, player=7)
        add_penalty(self.game, CONDUCT, player=12)

        with self.assertNumQueries(EXPECTED):
            assert self._ejections() == [
                ("Bären Demo", "7", "Zweites Unsportliches Verhalten")
            ]

    def test_an_unknown_penalty_name_is_ignored(self):
        for _ in range(2):
            add_penalty(self.game, "Alte Strafe", player=12)

        with self.assertNumQueries(EXPECTED):
            assert self._ejections() == []


class TestOfficialNames(TestCase):
    def _linked(self, name):
        gameday = report_gameday()
        official = OfficialFactory(
            first_name="Robin", last_name="Pfiff", team=TeamFactory()
        )
        GameOfficial.objects.filter(gameinfo__gameday=gameday).update(
            official=official, name=name
        )
        return gameday

    def test_empty_name_falls_back_to_the_linked_official(self):
        for empty in ("", None):
            gameday = self._linked(empty)
            with self.assertNumQueries(EXPECTED):
                report = load_gameday_report(gameday, rosters=False, names=True)
            assert report.games[0].officials[0].name == "Robin Pfiff"

    def test_no_fallback_unless_names_may_be_read(self):
        gameday = self._linked("")

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        assert report.games[0].officials[0].name == ""

    def test_a_recorded_name_wins(self):
        gameday = self._linked("R. P.")

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False, names=True)
        assert report.games[0].officials[0].name == "R. P."

    def test_an_unlinked_entry_without_a_name_stays_blank(self):
        gameday = report_gameday()
        GameOfficial.objects.filter(gameinfo__gameday=gameday).update(name=None)

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False, names=True)
        assert report.games[0].officials[0].name == ""


class TestHasBegun(TestCase):
    def test_only_a_started_or_finished_game_has_begun(self):
        gameday = report_gameday()

        for status, begun in (
            (Gameinfo.STATUS_DRAFT, False),
            (Gameinfo.STATUS_PUBLISHED, False),
            (Gameinfo.STATUS_IN_PROGRESS, True),
            ("1. Halbzeit", True),
            (Gameinfo.STATUS_COMPLETED, True),
        ):
            Gameinfo.objects.filter(gameday=gameday).update(status=status)
            with self.assertNumQueries(EXPECTED):
                report = load_gameday_report(gameday, rosters=False)

            assert report.games[0].has_begun is begun, status


def _team(name: str) -> Team:
    return TeamFactory(name=name, description=name)


def _relationship(gameday, team_name: str, *additional: Team) -> None:
    relationship = TeamRelationship.objects.create(
        team=Team.objects.get(name=team_name), league=gameday.league
    )
    relationship.additional_teams.add(*additional)


class TestRosters(TestCase):
    def _team_id(self, name):
        return Team.objects.get(name=name).pk

    def _lent_player(self, gameday):
        lender = _team("Luchse Demo")
        roster_player(gameday, lender, 5, "Robin", "Leih", "30405")
        return lender

    def test_rosters_and_passchecks(self):
        gameday = report_gameday(with_rosters=True)

        with self.assertNumQueries(EXPECTED_WITH_ROSTERS):
            report = load_gameday_report(gameday, rosters=True)

        assert report.rosters_visible
        assert [t.name for t in report.teams] == ["Adler Demo", "Bären Demo"]
        adler = report.teams[0]
        assert adler.team_id == self._team_id("Adler Demo")
        assert [p.jersey for p in adler.players] == [3, 7]
        first, second = adler.players
        assert (first.name, first.pass_number) == ("Muster, Alex", "10401")
        assert (first.year_of_birth, first.sex) == (1999, "Männlich")
        assert (second.sex, first.lent_from) == ("Weiblich", "")
        assert report.players_of(adler.team_id) == adler.players
        passcheck = report.passchecks[0]
        assert (passcheck.team, passcheck.official_name, passcheck.note) == (
            "Adler Demo",
            "Schmidt",
            "nachgereicht",
        )
        assert passcheck.account == "passchecker"
        assert passcheck.created_at == PasscheckVerification.objects.get().created_at
        assert report.has_any_roster

    def test_without_permission_nothing_about_players_is_loaded(self):
        gameday = report_gameday(with_rosters=True)

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)

        assert not report.rosters_visible
        assert report.passchecks == []
        assert [(t.name, t.players) for t in report.teams] == [
            ("Adler Demo", []),
            ("Bären Demo", []),
        ]
        assert not report.has_any_roster

    # query-assertion-exempt: asserts the checked sideline rows, not a budget
    def test_checked_sideline_is_loaded_per_team(self):
        gameday = report_gameday(with_rosters=True)
        home = Team.objects.get(name="Adler Demo")
        away = Team.objects.get(name="Bären Demo")
        add_sideline(
            gameday, home, role="Physio", first_name="Petra", last_name="Physio"
        )
        add_sideline(
            gameday,
            away,
            role="Trainer",
            first_name="Tom",
            last_name="Trainer",
            present=False,
        )

        with self.assertNumQueries(EXPECTED_WITH_ROSTERS):
            report = load_gameday_report(gameday, rosters=True)

        adler = next(team for team in report.teams if team.name == "Adler Demo")
        assert [(row.role, row.name, row.pass_number) for row in adler.sideline] == [
            ("Physio", "Physio, Petra", "424242")
        ]
        assert report.sideline_of(adler.team_id)[0].name == "Physio, Petra"
        assert report.sideline_of(adler.team_id)[0].pass_number == "424242"
        assert report.sideline_of(away.pk) == []

    # query-assertion-exempt: asserts a non-playing sideline team is ignored, not a budget
    def test_a_checked_sideline_of_a_team_not_in_the_games_is_ignored(self):
        gameday = report_gameday(with_rosters=True)
        outsider = TeamFactory(name="Outsider", description="Outsider")
        add_sideline(
            gameday,
            outsider,
            role="Physio",
            first_name="Petra",
            last_name="Physio",
        )

        with self.assertNumQueries(EXPECTED_WITH_ROSTERS):
            report = load_gameday_report(gameday, rosters=True)

        assert [team.name for team in report.teams] == ["Adler Demo", "Bären Demo"]
        assert report.sideline_of(outsider.pk) == []

    # query-assertion-exempt: asserts the permission gate, not a budget
    def test_without_permission_the_sideline_is_not_loaded(self):
        gameday = report_gameday(with_rosters=True)
        home = Team.objects.get(name="Adler Demo")
        add_sideline(gameday, home)

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)

        assert all(team.sideline == [] for team in report.teams)
        assert report.sideline_of(home.pk) == []

    def test_query_count_does_not_grow_with_games(self):
        gameday = report_gameday(games=6, with_rosters=True)

        with self.assertNumQueries(EXPECTED_WITH_ROSTERS):
            report = load_gameday_report(gameday, rosters=True)

        assert len(report.games) == 6
        assert len(report.teams[0].players) == 2

    def test_no_roster_at_all(self):
        gameday = report_gameday()

        with self.assertNumQueries(EXPECTED_WITH_ROSTERS):
            report = load_gameday_report(gameday, rosters=True)

        assert report.has_any_roster is False
        assert report.passchecks == []
        assert [t.name for t in report.teams] == ["Adler Demo", "Bären Demo"]

    def test_players_of_no_or_unknown_team(self):
        gameday = report_gameday(with_rosters=True)

        with self.assertNumQueries(EXPECTED_WITH_ROSTERS):
            report = load_gameday_report(gameday, rosters=True)

        assert report.players_of(None) == []
        assert report.players_of(self._team_id("Falken Demo")) == []

    def test_unknown_person_data_is_blank(self):
        gameday = report_gameday()
        roster_player(
            gameday,
            Team.objects.get(name="Adler Demo"),
            1,
            "Toni",
            "Ohne",
            "10499",
            sex=None,
            year_of_birth=None,
        )

        with self.assertNumQueries(EXPECTED_WITH_ROSTERS):
            report = load_gameday_report(gameday, rosters=True)
        player = report.teams[0].players[0]

        assert (player.sex, player.year_of_birth) == ("", None)

    def test_passcheck_uses_team_name_and_rosters_the_description(self):
        gameday = report_gameday(with_rosters=True)
        for team in Team.objects.all():
            Team.objects.filter(pk=team.pk).update(description=f"{team.name} e.V.")

        with self.assertNumQueries(EXPECTED_WITH_ROSTERS):
            report = load_gameday_report(gameday, rosters=True)

        assert report.passchecks[0].team == "Adler Demo"
        assert report.teams[0].name == "Adler Demo e.V."

    def test_passcheck_without_user_and_note_is_blank(self):
        gameday = report_gameday(with_rosters=True)
        PasscheckVerification.objects.update(user=None, note=None)

        with self.assertNumQueries(EXPECTED_WITH_ROSTERS):
            report = load_gameday_report(gameday, rosters=True)
        passcheck = report.passchecks[0]

        assert (passcheck.account, passcheck.note) == ("", "")

    def test_passchecks_are_in_time_order(self):
        gameday = report_gameday(with_rosters=True)
        PasscheckVerification.objects.create(
            gameday=gameday,
            team=Team.objects.get(name="Bären Demo"),
            user=UserFactory(username="passchecker"),
            official_name="Meier",
        )
        PasscheckVerification.objects.filter(official_name="Meier").update(
            created_at="2027-05-01T08:00:00Z"
        )
        PasscheckVerification.objects.filter(official_name="Schmidt").update(
            created_at="2027-05-01T09:00:00Z"
        )

        with self.assertNumQueries(EXPECTED_WITH_ROSTERS):
            report = load_gameday_report(gameday, rosters=True)

        assert [p.official_name for p in report.passchecks] == ["Meier", "Schmidt"]

    def test_non_playing_team_with_a_roster_is_listed_by_name(self):
        gameday = report_gameday(with_rosters=True)
        lender = self._lent_player(gameday)

        with self.assertNumQueries(EXPECTED_WITH_ROSTERS):
            report = load_gameday_report(gameday, rosters=True)

        assert [t.name for t in report.teams] == [
            "Adler Demo",
            "Bären Demo",
            "Luchse Demo",
        ]
        assert [p.lent_from for p in report.players_of(lender.pk)] == [""]

    def test_borrowed_player_is_listed_under_the_borrowing_team(self):
        gameday = report_gameday(with_rosters=True)
        _relationship(gameday, "Adler Demo", self._lent_player(gameday))

        with self.assertNumQueries(EXPECTED_WITH_ROSTERS):
            report = load_gameday_report(gameday, rosters=True)

        assert [t.name for t in report.teams] == ["Adler Demo", "Bären Demo"]
        adler = report.players_of(self._team_id("Adler Demo"))
        assert [(p.jersey, p.lent_from) for p in adler] == [
            (3, ""),
            (5, "Luchse Demo"),
            (7, ""),
        ]
        assert [p.jersey for p in report.players_of(self._team_id("Bären Demo"))] == [9]

    # query-assertion-exempt: asserts the sheet markers, not a query budget
    def test_sheet_markers_a_j_and_explicit_lower_team_2(self):
        gameday = report_gameday(with_rosters=True)
        Player.objects.filter(pass_number="10401").update(foreigner_marker=True)
        Player.objects.filter(pass_number="10402").update(has_youth_pass=True)
        lender = self._lent_player(gameday)
        Player.objects.filter(pass_number="30405").update(
            foreigner_marker=True, has_youth_pass=True
        )
        relationship = TeamRelationship.objects.create(
            team=Team.objects.get(name="Adler Demo"), league=gameday.league
        )
        relationship.additional_teams.add(lender)
        relationship.lower_teams.add(lender)

        report = load_gameday_report(gameday, rosters=True)

        adler = report.players_of(self._team_id("Adler Demo"))
        assert [(p.jersey, p.markers) for p in adler] == [
            (3, "A"),
            (5, "AJ2"),
            (7, "J"),
        ]

    # query-assertion-exempt: asserts a borrowed player without the lower flag has no 2
    def test_a_borrowed_player_without_the_lower_team_flag_has_no_2(self):
        gameday = report_gameday()
        lender = self._lent_player(gameday)
        _relationship(gameday, "Adler Demo", lender)

        report = load_gameday_report(gameday, rosters=True)

        borrowed = report.players_of(self._team_id("Adler Demo"))[0]
        assert borrowed.lent_from == "Luchse Demo"
        assert borrowed.markers == ""

    # query-assertion-exempt: asserts markers are hidden without roster permission
    def test_markers_are_not_loaded_without_roster_permission(self):
        gameday = report_gameday(with_rosters=True)
        Player.objects.filter(pass_number="10401").update(foreigner_marker=True)

        report = load_gameday_report(gameday, rosters=False)

        assert all(team.players == [] for team in report.teams)
        assert report.players_of(self._team_id("Adler Demo")) == []

    def test_borrowed_player_is_listed_under_every_borrowing_team(self):
        gameday = report_gameday()
        lender = self._lent_player(gameday)
        _relationship(gameday, "Adler Demo", lender)
        _relationship(gameday, "Bären Demo", lender)

        with self.assertNumQueries(EXPECTED_WITH_ROSTERS):
            report = load_gameday_report(gameday, rosters=True)

        assert [(t.name, [p.lent_from for p in t.players]) for t in report.teams] == [
            ("Adler Demo", ["Luchse Demo"]),
            ("Bären Demo", ["Luchse Demo"]),
        ]

    def test_playing_lender_keeps_its_players(self):
        gameday = report_gameday(with_rosters=True)
        _relationship(gameday, "Adler Demo", Team.objects.get(name="Bären Demo"))

        with self.assertNumQueries(EXPECTED_WITH_ROSTERS):
            report = load_gameday_report(gameday, rosters=True)

        assert [p.jersey for p in report.players_of(self._team_id("Adler Demo"))] == [
            3,
            7,
        ]
        assert [p.jersey for p in report.players_of(self._team_id("Bären Demo"))] == [9]

    def test_relationship_without_additional_teams_lends_nothing(self):
        gameday = report_gameday()
        lender = self._lent_player(gameday)
        _relationship(gameday, "Adler Demo")

        with self.assertNumQueries(EXPECTED_WITH_ROSTERS):
            report = load_gameday_report(gameday, rosters=True)

        assert [p.jersey for p in report.players_of(lender.pk)] == [5]

    def test_gameday_without_games(self):
        gameday = GamedayFactory()

        # no playing team, so there are no relationships to look up
        with self.assertNumQueries(EXPECTED_WITH_ROSTERS - 1):
            report = load_gameday_report(gameday, rosters=True)

        assert (report.teams, report.passchecks, report.officials) == ([], [], [])
        assert report.penalty_totals == []


class TestSummaries(TestCase):
    def test_officials_summary_lists_games(self):
        report_gameday(games=3)  # keeps the game ids apart from 1 and 2
        gameday = report_gameday(games=2)

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)

        assert [(o.name, o.official_id, o.games) for o in report.officials] == [
            ("Schmidt", None, [game.gameinfo_id for game in report.games])
        ]

    def test_officials_are_grouped_by_id_and_sorted_by_name(self):
        report_gameday(games=3)  # keeps the game ids apart from 1 and 2
        gameday = report_gameday(games=2)
        official = _official_with_licence(date(2027, 3, 1))
        first, second = gameday.gameinfo_set.order_by("scheduled")
        # the first row has no name, a later one fills it in
        for gameinfo, name in ((first, None), (second, "Zander, Z.")):
            GameOfficialFactory(
                gameinfo=gameinfo,
                official=official,
                name=name,
                position="Down Judge",
            )
        # a second position in the same game counts the game once
        GameOfficialFactory(
            gameinfo=first, official=official, name="Zander", position="Side Judge"
        )

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)

        assert [o.name for o in report.officials] == ["Schmidt", "Zander"]
        summary = report.officials[1]
        assert (summary.official_id, summary.games) == (
            official.pk,
            [first.pk, second.pk],
        )
        assert (summary.license, summary.license_expired_on) == ("F2", None)

    def test_unnamed_unassigned_position_is_no_official(self):
        gameday = report_gameday()
        GameOfficial.objects.update(name=None)

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)

        assert report.officials == []

    def test_expired_licence_is_summarised(self):
        gameday = report_gameday()
        GameOfficial.objects.update(official=_official_with_licence(date(2026, 1, 10)))

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        summary = report.officials[0]

        assert (summary.license, summary.license_expired_on) == (
            "",
            date(2027, 1, 10),
        )

    def test_penalty_totals(self):
        gameday = report_gameday()

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)

        assert report.penalty_totals == [("Adler Demo", 0), ("Bären Demo", 1)]

    def test_penalty_totals_add_up_games_and_skip_missing_teams(self):
        gameday = report_gameday(games=2)
        first = Gameinfo.objects.order_by("scheduled").first()
        Gameresult.objects.filter(gameinfo=first, isHome=True).update(team=None)

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)

        assert report.penalty_totals == [("Adler Demo", 0), ("Bären Demo", 2)]


class TestExpiredOn(SimpleTestCase):
    def test_a_year_after_the_start(self):
        assert expired_on(date(2026, 1, 10)) == date(2027, 1, 10)

    def test_none_without_a_licence(self):
        assert expired_on(None) is None
