from datetime import date, time

from django.test import SimpleTestCase, TestCase

from gameevents.service.vocabulary import PENALTY
from gamedays.models import (
    Gameinfo,
    GameOfficial,
    Gameresult,
    GameSetup,
    Team,
    TeamLog,
)
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameOfficialFactory,
    TeamFactory,
    TeamLogFactory,
)
from league_table.models import LeagueSeasonConfig
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
)
from matchreport.service.licenses import expired_on
from matchreport.service.report_data import load_gameday_report
from matchreport.tests.report_fixtures import report_gameday
from officials.tests.setup_factories.factories_officials import (
    OfficialFactory,
    OfficialLicenseFactory,
    OfficialLicenseHistoryFactory,
)

# game infos, results, setups, officials, penalties + 2 for the compliance
# check of a gameday without a LeagueSeasonConfig
EXPECTED = 7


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
        assert game.penalties[0].player == 9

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

    def test_officiating_team_uses_name_and_other_teams_description(self):
        gameday = report_gameday()
        for team in Team.objects.all():
            Team.objects.filter(pk=team.pk).update(description=f"{team.name} e.V.")

        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        game = report.games[0]

        assert game.officiating_team == "Falken Demo"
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
        assert (penalty.team, penalty.player, penalty.penalty) == ("", None, "")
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

        assert [p.player for p in game.penalties] == [2, 9, 3]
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
        with self.assertNumQueries(11):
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


class TestExpiredOn(SimpleTestCase):
    def test_a_year_after_the_start(self):
        assert expired_on(date(2026, 1, 10)) == date(2027, 1, 10)

    def test_none_without_a_licence(self):
        assert expired_on(None) is None
