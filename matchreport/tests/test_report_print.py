"""The print views of the Spieltagsbericht and the Spielberichtsbogen."""

from http import HTTPStatus

from django.test import TestCase
from django.urls import reverse

from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON
from gamedays.models import Gameday, Gameinfo, GameOfficial, GameSetup, Team
from gamedays.tests.setup_factories.factories import TeamFactory, UserFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from matchreport.constants import (
    MATCHREPORT_GAME_DETAIL,
    MATCHREPORT_GAME_PRINT,
    MATCHREPORT_GAMEDAY_DETAIL,
    MATCHREPORT_GAMEDAY_PRINT,
)
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
)
from matchreport.tests.report_fixtures import (
    GROSS_CONDUCT,
    add_conduct_penalty,
    add_penalty,
    add_home_passchecks,
    add_second_half_penalty,
    add_placeholder_game,
    add_sideline,
    report_gameday,
    roster_player,
)
from officials.tests.setup_factories.factories_officials import OfficialFactory
from passcheck.models import PasscheckVerification, TeamRelationship
from roster.models import Player

DENIED = "Du hast keine Berechtigung, diese Daten zu sehen."
SHEET = 'class="sheet"'
BLANK_ROW = "<tr data-blank>"

# the print views load the same report as the screen pages, so cost the same
PRINT_QUERIES = 17
# without playing teams there is nobody who could have lent a player
NO_TEAMS_PRINT_QUERIES = 16
DENIED_PRINT_QUERIES = 15
# an officials check that runs also reads the officials and their licences
CHECKED_PRINT_QUERIES = 20


def gameday_print_url(gameday, games_all=False):
    url = reverse(MATCHREPORT_GAMEDAY_PRINT, args=[gameday.pk])
    return f"{url}?games=all" if games_all else url


def game_print_url(gameday, game):
    return reverse(MATCHREPORT_GAME_PRINT, args=[gameday.pk, game.pk])


class PrintPages(TestCase):
    def setUp(self):
        self.client.force_login(UserFactory(is_staff=True))
        pin_request_path_caches()

    def get(self, url, queries=PRINT_QUERIES):
        pin_request_path_caches()
        with self.assertNumQueries(queries):
            return self.client.get(url)

    def page(self, url, queries=PRINT_QUERIES) -> str:
        resp = self.get(url, queries)
        assert resp.status_code == HTTPStatus.OK
        return resp.content.decode()


class TestPrintPages(PrintPages):
    def test_print_all_contains_one_sheet_per_game(self):
        for games in (1, 3):
            gameday = report_gameday(games=games, with_rosters=True)

            assert self.page(gameday_print_url(gameday)).count(SHEET) == 1
            everything = self.page(gameday_print_url(gameday, games_all=True))

            assert everything.count(SHEET) == 1 + games
            for game in gameday.gameinfo_set.all():
                assert f"LeagueSphere · Spiel {game.pk}</small>" in everything

    def test_the_referee_team_is_printed_with_its_full_name(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        with self.assertNumQueries(1):
            Team.objects.filter(pk=game.officials_id).update(
                description="Falken Berlin"
            )

        overview = self.page(gameday_print_url(gameday))
        sheet = self.page(game_print_url(gameday, game))

        assert "<th>Schiedsrichter-Team</th>" in overview
        assert "<td>Falken Berlin</td>" in overview
        assert "<i>Schiedsrichter-Team</i>Falken Berlin</div>" in sheet

    def test_late_entries_have_their_own_line_above_the_initials(self):
        gameday = report_gameday(with_rosters=True)

        sheet = self.page(game_print_url(gameday, gameday.gameinfo_set.get()))

        line = '<p class="late">Nach dem Cointoss nachgetragen (Nr.):</p>'
        assert sheet.count(line) == 2
        assert sheet.index(line) < sheet.index('<div class="sigs initials">')

    def test_games_and_gameday_are_printed_with_their_ids(self):
        report_gameday(games=3)
        gameday = report_gameday(games=2)
        first, second = gameday.gameinfo_set.order_by("scheduled")

        html = self.page(gameday_print_url(gameday))

        assert f"<i>Spieltag-ID</i>{gameday.pk}</div>" in html
        assert "<th>Spiel-ID</th>" in html
        assert f"<td data-game-id>{first.pk}</td>" in html
        assert "<th>Spiel-IDs</th>" in html
        assert f"<td>{first.pk}, {second.pk}</td>" in html
        assert f"Spiel {second.pk}:" in html

    def test_a_game_print_is_one_sheet(self):
        gameday = report_gameday(games=3, with_rosters=True)
        second = gameday.gameinfo_set.order_by("scheduled")[1]

        html = self.page(game_print_url(gameday, second))

        assert html.count(SHEET) == 1
        assert f"LeagueSphere · Spiel {second.pk}</small>" in html

    def test_print_page_is_standalone_and_prints_itself(self):
        gameday = report_gameday()

        html = self.page(gameday_print_url(gameday))

        assert "window.print()" in html
        # a later display rule would put the toolbar back on paper
        assert html.count(".no-print { display") == 1
        assert ".no-print { display: none; }" in html
        assert "Drucken / Als PDF speichern" in html
        assert "@page { size: A4 portrait; margin: 10mm; }" in html
        assert 'class="site-header"' not in html
        assert "<link" not in html
        assert "src=" not in html
        detail = reverse(MATCHREPORT_GAMEDAY_DETAIL, args=[gameday.pk])
        assert f'<a href="{detail}">Zurück</a>' in html

    def test_back_link_of_a_game_print_and_extern_mode(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        detail = reverse(MATCHREPORT_GAME_DETAIL, args=[gameday.pk, game.pk])

        html = self.page(game_print_url(gameday, game))
        extern = self.page(game_print_url(gameday, game) + "?isExtern=1")

        assert f'<a href="{detail}">Zurück</a>' in html
        assert f'<a href="{detail}?isExtern=1">Zurück</a>' in extern

    def test_game_sheet_content(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()

        html = self.page(game_print_url(gameday, game))

        for text in (
            "Spielberichtsbogen",
            "01.05.2027",
            "Kader Adler Demo",
            "Kader Bären Demo",
            "<th>Nr</th><th>Name</th><th>Passnr.</th>",
            "Muster, Alex",
            "10401",
            "Holding",
            "11:20:00",
            "11:02",
            "11:41",
            "Falken Demo",
            "beendet",
            "Schmidt",
            "Unterbrechung",
            "Kapitän Heim: Muster",
            "Kapitän Gast: Fiktiv",
            "Referee: Schmidt",
        ):
            assert text in html, text
        assert '<td data-score="total-home">20</td>' in html
        assert "Zuordn" not in html
        assert "None" not in html

    def test_game_sheet_has_the_blank_fields_of_the_official_form(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()

        html = self.page(game_print_url(gameday, game))

        # once per team
        for text in (
            '<th>Passnr.</th><th class="mark">A</th>',
            "Nach dem Cointoss nachgetragen (Nr.):",
            "Kürzel Schiedsrichter",
            "Kürzel Gegner",
            "<th>Sideline-Personal</th><th>Passnr.</th><th>Funktion</th>",
        ):
            assert html.count(text) == 2, text
        for text in (
            "<h2>Beanstandungen</h2>",
            "Unterschrift Referee",
            "Unterschrift Heim",
            "Unterschrift Gast",
        ):
            assert html.count(text) == 1, text
        assert (
            '<p class="legend">A: A = Ausländer, J = Jugendpass, 2 = unteres Team</p>'
            in html
        )
        assert ".legend { font-size: 9px; }" in html
        assert "A = Ausländer, 2 = unteres Team, J = Jugendpass" not in html

    # query-assertion-exempt: asserts the rendered sideline persons, not a budget
    def test_print_sheet_lists_checked_sideline_persons(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()
        home = game.gameresult_set.get(isHome=True).team
        away = game.gameresult_set.get(isHome=False).team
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

        html = self.page(game_print_url(gameday, game))

        assert "<td>Physio, Petra</td><td>424242</td><td>Physio</td>" in html
        assert "Trainer, Tom" not in html
        assert 'class="badge"' not in html
        assert "data-player-count" not in html
        assert "data-sideline-count" not in html

    # query-assertion-exempt: asserts the printed sequence columns and no count badges, not a budget
    def test_print_sheet_has_sequence_columns_and_no_count_badges(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()

        html = self.page(game_print_url(gameday, game))

        # two player tables and two staff tables
        assert html.count('<th class="seq">#</th>') == 4
        assert "Lfd. Nr." not in html
        assert '<td class="seq">1</td>' in html
        assert '<td class="seq">2</td>' in html
        assert "<h2>Kader Adler Demo</h2>" in html
        assert 'class="badge"' not in html
        assert "data-player-count" not in html
        assert "data-sideline-count" not in html

    # query-assertion-exempt: asserts the printed sideline blank rows, not a budget
    def test_print_sheet_always_adds_two_empty_sideline_rows(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()
        home = game.gameresult_set.get(isHome=True).team
        add_sideline(
            gameday, home, role="Trainer", first_name="Tom", last_name="Trainer"
        )
        add_sideline(
            gameday, home, role="Physio", first_name="Petra", last_name="Physio"
        )

        html = self.page(game_print_url(gameday, game))

        staff_tables = html.split('<table class="staff">')[1:]
        assert len(staff_tables) == 2
        home_table = staff_tables[0].split("</table>")[0]
        assert "Trainer, Tom" in home_table
        assert "Physio, Petra" in home_table
        assert home_table.count("<tr data-sideline-blank>") == 2
        assert home_table.index("Physio, Petra") < home_table.index(
            "<tr data-sideline-blank>"
        )
        assert staff_tables[1].count("<tr data-sideline-blank>") == 2

    # query-assertion-exempt: asserts printed sideline placement and margin, not a budget
    def test_print_sheet_places_sideline_table_below_kader_with_margin(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()

        html = self.page(game_print_url(gameday, game))

        assert ".staff { margin-top: 6px; }" in html
        kader_start = html.index("<h2>Kader Adler Demo</h2>")
        kader_end = html.index("</table>", kader_start)
        staff_start = html.index('<table class="staff">', kader_start)
        passcheck_start = html.index('<p class="passcheck small', kader_start)
        assert kader_end < staff_start < passcheck_start

    def test_without_a_referee_the_signature_name_is_blank(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        GameOfficial.objects.filter(gameinfo=game).update(position="Down Judge")

        pin_request_path_caches()
        with self.assertNumQueries(PRINT_QUERIES):
            resp = self.client.get(game_print_url(gameday, game))

        assert "Referee: </div>" in resp.content.decode()

    def test_gameday_sheet_content_without_player_lists(self):
        gameday = report_gameday(with_rosters=True)

        html = self.page(gameday_print_url(gameday))

        for text in (
            "Spieltagsbericht",
            "Ergebnisse",
            "20 : 12",
            "Teams und Passcheck",
            "2 Spieler",
            "passchecker",
            "nachgereicht",
            "Offizielle",
            "Regelverstöße",
            "Keine Konfiguration",
            "Vorkommnisse",
            "Unterbrechung",
            "Bären Demo: 1",
            "Spieltagsleitung (Name, Unterschrift)",
            "Ort, Datum",
        ):
            assert text in html, text
        assert "Muster, Alex" not in html
        assert "10401" not in html

    def test_print_hides_birth_year_and_sex(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()

        for url in (
            gameday_print_url(gameday, games_all=True),
            game_print_url(gameday, game),
        ):
            resp = self.get(url)

            self.assertContains(resp, "Muster, Alex")
            self.assertNotContains(resp, "1999")
            self.assertNotContains(resp, "Geschlecht")
            self.assertNotContains(resp, "Geburtsjahr")

    def test_a_lent_player_names_the_lending_team(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()
        home = game.gameresult_set.get(isHome=True).team
        lender = lend_player(gameday, home)

        html = self.page(game_print_url(gameday, game))

        assert f"Leih, Lee (aus {lender.description})" in html

    def test_an_unchecked_gameday_has_fifteen_empty_rows_per_team(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()

        for url in (
            gameday_print_url(gameday, games_all=True),
            game_print_url(gameday, game),
        ):
            html = self.page(url)

            assert html.count(BLANK_ROW) == 30
            assert "Kein Passcheck" not in html

    def test_a_short_roster_is_padded_to_fifteen_rows(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()

        html = self.page(game_print_url(gameday, game))

        # two home players and one away player
        assert html.count(BLANK_ROW) == 13 + 14

    def test_no_passcheck_is_marked_only_at_the_team_without_a_roster(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        home = game.gameresult_set.get(isHome=True).team
        roster_player(gameday, home, 3, "Alex", "Muster", "10401")

        sheet = self.page(game_print_url(gameday, game))
        overview = self.page(gameday_print_url(gameday))

        for html in (sheet, overview):
            assert html.count("Kein Passcheck") == 1
        assert sheet.index("Kader Bären Demo") < sheet.index("Kein Passcheck")
        assert overview.index("Bären Demo</td><td>") < overview.index("Kein Passcheck")

    def test_the_results_table_marks_games_with_violations(self):
        gameday = report_gameday()
        mark = '<td class="mark"><span class="warn">!</span></td>'

        unchecked = self.page(gameday_print_url(gameday))
        LeagueSeasonConfigFactory(
            league=gameday.league,
            season=gameday.season,
            check_officials_automatically=True,
            min_officials_per_game=1,
        )
        checked = self.page(gameday_print_url(gameday), CHECKED_PRINT_QUERIES)

        assert mark not in unchecked
        assert '<th class="mark">s. 4</th>' in checked
        assert "4 · Regelverstöße" in checked
        assert checked.count(mark) == 1

    def test_a_placeholder_team_is_not_marked_before_it_plays(self):
        gameday = report_gameday(with_rosters=True)
        upcoming = add_placeholder_game(gameday)

        sheet = self.page(game_print_url(gameday, upcoming))
        overview = self.page(gameday_print_url(gameday))

        assert "Kader Gewinner HF1" in sheet
        assert "Kein Passcheck" not in sheet
        assert "Gewinner HF1</td><td></td>" in overview
        assert "Kein Passcheck" not in overview

    def test_the_referee_signature_falls_back_to_the_linked_official(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        official = OfficialFactory(
            first_name="Robin", last_name="Pfiff", team=TeamFactory()
        )
        GameOfficial.objects.filter(gameinfo=game).update(official=official, name="")

        pin_request_path_caches()
        with self.assertNumQueries(PRINT_QUERIES):
            resp = self.client.get(game_print_url(gameday, game))

        assert "Referee: Robin Pfiff</div>" in resp.content.decode()

    def test_a_long_roster_keeps_every_row(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        home = game.gameresult_set.get(isHome=True).team
        for jersey in range(1, 31):
            roster_player(gameday, home, jersey, "P", f"Nr{jersey}", f"3{jersey:04}")

        html = self.page(game_print_url(gameday, game))

        for jersey in range(1, 31):
            assert f"3{jersey:04}" in html
        assert html.count(BLANK_ROW) == 15

    def test_an_unfinished_game_has_blank_score_and_times(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        game.status = "1. Halbzeit"
        game.save()
        game.gameresult_set.update(fh=0, sh=0)
        game.teamlog_set.all().delete()

        sheet = self.page(game_print_url(gameday, game))
        overview = self.page(gameday_print_url(gameday))

        assert '<td data-score="total-home"></td>' in sheet
        assert '<td data-score="total-away"></td>' in sheet
        assert "11:02" not in sheet
        assert "11:41" not in sheet
        assert "keine Strafen" not in sheet
        assert "0 : 0" not in overview
        assert "None" not in sheet + overview

    def test_penalty_total_per_team_is_printed(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        add_second_half_penalty(game)

        html = self.page(game_print_url(gameday, game))

        assert "<th>Strafen gesamt</th>" in html
        assert '<td data-penalties="away-total">2</td>' in html
        assert '<td data-penalties="home-total">0</td>' in html

    def test_half_time_score_is_printed_for_finished_games_only(self):
        gameday = report_gameday(games=2)
        second = gameday.gameinfo_set.order_by("scheduled").last()
        second.status = "2. Halbzeit"
        second.save()

        html = self.page(gameday_print_url(gameday))

        assert "<th>Halbzeit</th>" in html
        assert html.count("<td data-halftime>13 : 6</td>") == 1
        assert html.count("<td data-halftime></td>") == 1

    def test_pass_check_entries_are_printed_under_their_roster(self):
        gameday = report_gameday(with_rosters=True)
        add_home_passchecks(gameday)
        game = gameday.gameinfo_set.get()

        html = self.page(game_print_url(gameday, game))

        first = html.index("Passcheck: 01.05.2027 09:30, Schmidt")
        later = html.index("Passcheck: 01.05.2027 12:30, Nachtrag")
        assert html.index("Kader Adler Demo") < first < later
        assert later < html.index("Kader Bären Demo")
        assert html.count("Passcheck: ") == 2
        assert html.count("Notiz: ") == 1
        assert "passchecker" not in html

    def test_the_sheet_always_has_the_ejections_section(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()

        empty = self.page(game_print_url(gameday, game))
        add_penalty(game, GROSS_CONDUCT, player=4)
        listed = self.page(game_print_url(gameday, game))

        assert "<h2>Platzverweise</h2>" in empty
        assert "<th>Begründung</th>" in empty
        assert empty.count("<tr data-no-ejection>") == 2
        assert f"<td data-ejection>{GROSS_CONDUCT}</td>" in listed
        assert "<tr data-no-ejection>" not in listed

    def test_conduct_numbers_are_printed(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        add_conduct_penalty(game, {"unsportsmanlike": "12, 14"})

        assert "<td>12, 14</td>" in self.page(game_print_url(gameday, game))

    def test_a_draft_game_reads_entwurf(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        game.status = Gameinfo.STATUS_DRAFT
        game.save()

        sheet = self.page(game_print_url(gameday, game))
        overview = self.page(gameday_print_url(gameday))

        assert "<i>Status</i>Entwurf</div>" in sheet
        assert "<td>Entwurf</td>" in overview
        assert "DRAFT" not in sheet + overview

    def test_penalty_counts_of_an_unfinished_game(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        game.status = "2. Halbzeit"
        game.save()

        running = self.page(game_print_url(gameday, game))
        game.teamlog_set.all().delete()
        untouched = self.page(game_print_url(gameday, game))

        # recorded penalties are counted; a sheet still to fill in has no zeros
        assert '<td data-penalties="away-fh">1</td>' in running
        assert '<td data-penalties="home-fh">0</td>' in running
        for cell in ("home-fh", "home-sh", "away-fh", "away-sh"):
            assert f'<td data-penalties="{cell}"></td>' in untouched

    def test_a_finished_game_without_penalties_says_so(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        game.teamlog_set.all().delete()

        html = self.page(game_print_url(gameday, game))

        assert "In diesem Spiel gab es keine Strafen" in html

    def test_a_gameday_without_games_or_passchecks(self):
        gameday = report_gameday(games=0)

        html = self.page(
            gameday_print_url(gameday, games_all=True), NO_TEAMS_PRINT_QUERIES
        )

        assert html.count(SHEET) == 1
        assert "An diesem Spieltag gibt es keine Spiele." in html
        assert "An diesem Spieltag gab es keine Passchecks" in html
        assert "Keine Offiziellen eingetragen." in html

    def test_names_are_escaped(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()
        evil = "<script>alert({})</script>"
        home = game.gameresult_set.get(isHome=True).team
        home.description = evil.format(1)
        home.save()
        roster_player(gameday, home, 1, "Eve", evil.format(2), "66666")
        GameSetup.objects.filter(gameinfo=game).update(note=evil.format(3))
        PasscheckVerification.objects.filter(gameday=gameday).update(
            official_name=evil.format(4)
        )

        pin_request_path_caches()
        with self.assertNumQueries(PRINT_QUERIES):
            resp = self.client.get(gameday_print_url(gameday, games_all=True))
        html = resp.content.decode()

        for number in (1, 2, 3, 4):
            assert evil.format(number) not in html
            assert f"&lt;script&gt;alert({number})&lt;/script&gt;" in html

    def test_a_foreign_game_is_404(self):
        first, other = report_gameday(), report_gameday()

        resp = self.get(game_print_url(first, other.gameinfo_set.get()))

        assert resp.status_code == HTTPStatus.NOT_FOUND


class TestPrintButtons(PrintPages):
    def test_screen_pages_link_the_print_views(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        detail = reverse(MATCHREPORT_GAMEDAY_DETAIL, args=[gameday.pk])
        sheet = reverse(MATCHREPORT_GAME_DETAIL, args=[gameday.pk, game.pk])

        for extern, suffix, joined in (
            ("", "", "?"),
            ("?isExtern=1", "?isExtern=1", "&"),
        ):
            overview = self.page(detail + extern, PRINT_QUERIES)
            game_page = self.page(sheet + extern, PRINT_QUERIES)

            url = gameday_print_url(gameday)
            assert f'href="{url}{suffix}">Spieltagsbericht PDF</a>' in overview
            everything = f"{url}?games=all" + ("&isExtern=1" if extern else "")
            assert f'href="{everything}">Alles als PDF</a>' in overview
            assert f'href="{game_print_url(gameday, game)}{suffix}">Als PDF</a>' in (
                game_page
            )


class TestPrintAccess(TestCase):
    def setUp(self):
        pin_request_path_caches()

    def test_anonymous_and_non_staff_are_refused(self):
        gameday = report_gameday()
        urls = (
            gameday_print_url(gameday),
            game_print_url(gameday, gameday.gameinfo_set.get()),
        )
        for url in urls:
            pin_request_path_caches()
            with self.assertNumQueries(1):
                resp = self.client.get(url)

            assert resp.status_code == HTTPStatus.FOUND
            assert "/login/?next=" in resp.url

        self.client.force_login(UserFactory(username="reader", is_staff=False))
        for url in urls:
            pin_request_path_caches()
            with self.assertNumQueries(4):
                resp = self.client.get(url)

            # a signed-in non-staff user gets the 403 page, as on the screen pages
            assert resp.status_code == HTTPStatus.FORBIDDEN

    def test_without_passcheck_read_no_player_data_is_printed(self):
        w = World()
        league_admin = w.user_with("la", preset="LEAGUE_ADMIN", league=w.a).user
        gameday = report_gameday(games=3, with_rosters=True)
        Gameday.objects.filter(pk=gameday.pk).update(league=w.a)
        game = gameday.gameinfo_set.first()
        # matchreport.read is on, passcheck.read stays staff-only
        set_rollout(league="platform", area="misc", mode=ON)
        self.client.force_login(league_admin)

        for url in (
            gameday_print_url(gameday, games_all=True),
            game_print_url(gameday, game),
        ):
            pin_request_path_caches()
            with self.assertNumQueries(DENIED_PRINT_QUERIES):
                resp = self.client.get(url)

            self.assertContains(resp, DENIED)
            for secret in (
                "Muster, Alex",
                "Fiktiv, Sascha",
                "10401",
                "20409",
                "Kein Passcheck",
                "passchecker",
                "Kürzel Gegner",
                BLANK_ROW,
            ):
                self.assertNotContains(resp, secret)


def lend_player(gameday, borrower):
    lender = TeamFactory(name="Wölfe Demo", description="Wölfe Demo")
    TeamRelationship.objects.create(
        team=borrower, league=gameday.league
    ).additional_teams.add(lender)
    roster_player(gameday, lender, 80, "Lee", "Leih", "80808")
    return lender


class TestGameMarkerPrint(PrintPages):
    # query-assertion-exempt: asserts the rendered marker column, not a budget
    def test_print_sheet_prints_markers(self):
        gameday = report_gameday(with_rosters=True)
        Player.objects.filter(pass_number="10401").update(
            foreigner_marker=True, has_youth_pass=True
        )
        game = gameday.gameinfo_set.get()

        html = self.page(game_print_url(gameday, game), PRINT_QUERIES)

        assert '<td class="mark">AJ</td>' in html
