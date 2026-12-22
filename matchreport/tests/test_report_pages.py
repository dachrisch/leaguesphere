"""The Spieltagsbericht and Spielberichtsbogen screen pages."""

import re
from datetime import date
from http import HTTPStatus

from django.test import TestCase
from django.urls import reverse

from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON
from gamedays.models import Gameday, Gameinfo, GameOfficial, GameSetup, Team
from gamedays.tests.setup_factories.factories import (
    GameOfficialFactory,
    TeamFactory,
    UserFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
)
from matchreport.constants import (
    MATCHREPORT_GAME_DETAIL,
    MATCHREPORT_GAMEDAY_DETAIL,
    MATCHREPORT_GAMEDAY_PASSCHECK_DOWNLOAD,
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
from officials.tests.setup_factories.factories_officials import (
    OfficialFactory,
    OfficialLicenseFactory,
    OfficialLicenseHistoryFactory,
)
from passcheck.models import PasscheckVerification
from roster.models import Player

DENIED = "Du hast keine Berechtigung, diese Daten zu sehen."
SITE_HEADER = 'class="site-header"'
CLAIM = "view-officials-selfservice-claim"
UNASSIGN = "view-officials-selfservice-unassign"

# both pages load the whole gameday, so they cost the same
GAMEDAY_QUERIES = 18
GAME_QUERIES = 18
# without playing teams there is nobody who could have lent a player
NO_TEAMS_QUERIES = 17
# an officials check that runs also reads the officials and their licences
CHECKED_QUERIES = 21
DENIED_GAMEDAY_QUERIES = 16
DENIED_GAME_QUERIES = 16


def gameday_url(gameday):
    return reverse(MATCHREPORT_GAMEDAY_DETAIL, args=[gameday.pk])


def game_url(gameday, game):
    return reverse(MATCHREPORT_GAME_DETAIL, args=[gameday.pk, game.pk])


def cells(html, attribute=""):
    """The inner HTML of the table cells, without the link around a game cell."""
    return [
        re.sub(r"</?a\b[^>]*>|&nbsp;", "", inner).strip()
        for inner in re.findall(rf"<td[^>]*{attribute}[^>]*>(.*?)</td>", html, re.S)
    ]


class StaffPages(TestCase):
    def setUp(self):
        self.client.force_login(UserFactory(is_staff=True))
        pin_request_path_caches()

    def get(self, url, queries, data=None):
        pin_request_path_caches()
        with self.assertNumQueries(queries):
            return self.client.get(url, data)


class TestGamePage(StaffPages):
    def test_game_page_shows_the_sheet(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()

        resp = self.get(game_url(gameday, game), GAME_QUERIES)

        self.assertContains(resp, "Spielberichtsbogen")
        self.assertContains(resp, "10401")
        self.assertContains(resp, "Holding")
        self.assertContains(resp, "Muster, Alex")
        self.assertContains(resp, "Unterbrechung")
        self.assertContains(resp, "Falken Demo")
        self.assertContains(resp, "11:02")
        self.assertContains(resp, "11:41")
        self.assertContains(resp, "11:20:00")
        self.assertContains(resp, "Zuordnungen können hier direkt angepasst werden.")
        self.assertNotContains(resp, DENIED)
        assert resp.context["report"].game(game.pk) is resp.context["game"]
        assert resp.context["permissions"].passchecks is True
        assert resp.context["previous_game"] is None
        assert resp.context["next_game"] is None

    def test_game_page_has_the_blank_fields(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()

        html = self.get(game_url(gameday, game), GAME_QUERIES).content.decode()
        overview = self.get(gameday_url(gameday), GAMEDAY_QUERIES).content.decode()

        assert html.count('<th data-column="a">A</th>') == 2
        assert "Sideline-Personal" in html
        assert "Trainer / Betreuer" not in html
        assert "Noch nicht erfasst" in html
        # the gameday's player lists are not a sheet
        assert 'data-column="a"' not in overview

    # query-assertion-exempt: asserts the rendered sideline persons, not a budget
    def test_game_page_shows_checked_sideline_persons_of_each_team(self):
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

        resp = self.get(game_url(gameday, game), GAME_QUERIES)

        self.assertContains(resp, "Physio, Petra")
        self.assertContains(resp, "424242")
        self.assertContains(resp, "Physio")
        self.assertNotContains(resp, "Trainer, Tom")
        html = resp.content.decode()
        # two player tables plus the home team's sideline table
        assert html.count('<th class="seq">#</th>') == 3
        assert html.count('<div class="card-body p-0 mt-2">') == 2
        assert "data-sideline-count>1</span>" in html
        assert "data-sideline-count>0</span>" in html
        # sideline sits below the roster table and the passcheck/note row below both
        assert (
            html.index("Kader Adler Demo")
            < html.index("Physio, Petra")
            < html.index("Notiz: nachgereicht")
        )

    # query-assertion-exempt: asserts the sequence columns and team count badges, not a budget
    def test_game_sheet_has_sequence_columns_and_team_player_badges(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()

        html = self.get(game_url(gameday, game), GAME_QUERIES).content.decode()

        # two player tables (home and away) each carry the running-number column
        assert html.count('<th class="seq">#</th>') == 2
        assert "Lfd. Nr." not in html
        assert '<td class="seq">1</td>' in html
        assert '<td class="seq">2</td>' in html
        assert '<span class="badge bg-secondary" data-player-count>2</span>' in html
        assert '<span class="badge bg-secondary" data-player-count>1</span>' in html

    def test_game_of_another_gameday_is_404(self):
        first, other = report_gameday(), report_gameday()
        url = reverse(
            MATCHREPORT_GAME_DETAIL,
            args=[first.pk, other.gameinfo_set.get().pk],
        )

        resp = self.get(url, GAME_QUERIES)

        assert resp.status_code == HTTPStatus.NOT_FOUND

    def test_previous_and_next_links_on_a_three_game_day(self):
        gameday = report_gameday(games=3, with_rosters=True)
        first, second, third = gameday.gameinfo_set.order_by("scheduled")

        middle = self.get(game_url(gameday, second), GAME_QUERIES)
        start = self.get(game_url(gameday, first), GAME_QUERIES)
        end = self.get(game_url(gameday, third), GAME_QUERIES)

        self.assertContains(middle, f'href="{game_url(gameday, first)}"')
        self.assertContains(middle, f'href="{game_url(gameday, third)}"')
        assert start.context["previous_game"] is None
        assert start.context["next_game"].gameinfo_id == second.pk
        assert end.context["previous_game"].gameinfo_id == second.pk
        assert end.context["next_game"] is None

    def test_an_unfinished_game_has_blank_score_and_times(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        game.status = "1. Halbzeit"
        game.gameStarted = None
        game.gameFinished = None
        game.save()
        game.gameresult_set.update(fh=0, sh=0)

        resp = self.get(game_url(gameday, game), GAME_QUERIES)

        self.assertContains(resp, 'data-score="total-home"></td>', html=False)
        self.assertContains(resp, 'data-score="total-away"></td>', html=False)
        self.assertContains(resp, 'data-field="kickoff"></div>', html=False)
        self.assertContains(resp, 'data-field="finished"></div>', html=False)
        self.assertNotContains(resp, "None")

    def test_a_running_game_has_blank_times(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        game.status = "1. Halbzeit"
        game.save()

        resp = self.get(game_url(gameday, game), GAME_QUERIES)

        self.assertContains(resp, 'data-field="kickoff"></div>', html=False)
        self.assertContains(resp, 'data-field="finished"></div>', html=False)
        self.assertNotContains(resp, "11:02")
        self.assertNotContains(resp, "11:41")

    def test_penalty_counts_of_an_unfinished_game(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        game.status = "2. Halbzeit"
        game.save()

        running = self.get(game_url(gameday, game), GAME_QUERIES)
        game.teamlog_set.all().delete()
        untouched = self.get(game_url(gameday, game), GAME_QUERIES)

        self.assertContains(running, '<td data-penalties="away-fh">1</td>')
        self.assertContains(running, '<td data-penalties="home-fh">0</td>')
        for cell in ("home-fh", "home-sh", "away-fh", "away-sh", "away-total"):
            self.assertContains(untouched, f'<td data-penalties="{cell}"></td>')

    def test_a_finished_game_without_penalties_counts_zero(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        game.teamlog_set.all().delete()

        resp = self.get(game_url(gameday, game), GAME_QUERIES)

        for cell in ("home-fh", "home-sh", "away-fh", "away-sh"):
            self.assertContains(resp, f'<td data-penalties="{cell}">0</td>')

    def test_a_finished_game_shows_a_zero_score(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        game.gameresult_set.update(fh=0, sh=0)

        resp = self.get(game_url(gameday, game), GAME_QUERIES)

        self.assertContains(resp, 'data-score="total-home">0</td>', html=False)

    def test_action_links_return_to_the_sheet(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        free_text = GameOfficial.objects.get(gameinfo=game)
        assigned = GameOfficialFactory(
            gameinfo=game,
            official=OfficialFactory(team=TeamFactory(name="Zebra")),
            position="Down Judge",
        )
        next_query = "?next=" + game_url(gameday, game).replace("/", "%2F")

        with self.assertNumQueries(GAME_QUERIES):
            resp = self.client.get(game_url(gameday, game))

        for row in (free_text, assigned):
            claim = reverse(CLAIM, args=[row.pk])
            self.assertContains(
                resp,
                f'<a class="btn btn-sm btn-outline-primary" href="{claim}{next_query}">'
                "Zuordnen</a>",
                html=True,
            )
        unassign = reverse(UNASSIGN, args=[assigned.pk])
        self.assertContains(
            resp,
            f'<a class="btn btn-sm btn-outline-danger" href="{unassign}{next_query}">'
            "Zuordnung aufheben</a>",
            html=True,
        )
        self.assertNotContains(resp, reverse(UNASSIGN, args=[free_text.pk]))

    def test_action_links_keep_extern_mode(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        row = GameOfficial.objects.get(gameinfo=game)

        with self.assertNumQueries(GAME_QUERIES):
            resp = self.client.get(game_url(gameday, game), {"isExtern": "1"})

        path = game_url(gameday, game).replace("/", "%2F")
        self.assertContains(
            resp, f'href="{reverse(CLAIM, args=[row.pk])}?next={path}%3FisExtern%3D1"'
        )

    def test_penalty_total_per_team(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        add_second_half_penalty(game)

        resp = self.get(game_url(gameday, game), GAME_QUERIES)

        self.assertContains(resp, "<th>Strafen gesamt</th>")
        self.assertContains(resp, '<td data-penalties="away-total">2</td>')
        self.assertContains(resp, '<td data-penalties="home-total">0</td>')

    def test_pass_check_entries_under_the_roster_of_their_team(self):
        gameday = report_gameday(with_rosters=True)
        add_home_passchecks(gameday)
        game = gameday.gameinfo_set.get()

        resp = self.get(game_url(gameday, game), GAME_QUERIES)

        html = resp.content.decode()
        first = html.index("Passcheck: 01.05.2027 09:30, Schmidt")
        later = html.index("Passcheck: 01.05.2027 12:30, Nachtrag")
        assert html.index("Kader Adler Demo") < first < later
        assert later < html.index("Kader Bären Demo")
        assert html.count("Passcheck: ") == 2
        assert html.count("Notiz: nachgereicht") == 1
        assert html.count("Notiz: ") == 1
        self.assertNotContains(resp, "passchecker")

    def test_ejections_are_listed_only_if_there_are_any(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()

        without = self.get(game_url(gameday, game), GAME_QUERIES)
        add_penalty(game, GROSS_CONDUCT, player=4)
        with_one = self.get(game_url(gameday, game), GAME_QUERIES)

        self.assertNotContains(without, "Platzverweise")
        self.assertContains(with_one, "Platzverweise")
        self.assertContains(with_one, f"<td data-ejection>{GROSS_CONDUCT}</td>")

    def test_conduct_numbers_are_shown(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        add_conduct_penalty(game, {"unsportsmanlike": "12, 14"})

        resp = self.get(game_url(gameday, game), GAME_QUERIES)

        self.assertContains(resp, "<td>12, 14</td>")

    def test_a_draft_game_reads_entwurf(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        game.status = Gameinfo.STATUS_DRAFT
        game.save()

        for url, queries in (
            (game_url(gameday, game), GAME_QUERIES),
            (gameday_url(gameday), GAMEDAY_QUERIES),
        ):
            resp = self.get(url, queries)
            self.assertContains(resp, ">Entwurf</span>")
            self.assertNotContains(resp, ">DRAFT<")

    def test_officials_show_licence_number_and_expiry(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        official = OfficialFactory(team=TeamFactory(name="Zebra"))
        OfficialLicenseHistoryFactory(
            official=official,
            license=OfficialLicenseFactory(name="F2"),
            created_at=date(2019, 3, 1),
        )
        GameOfficialFactory(gameinfo=game, official=official, position="Down Judge")
        profile = reverse("view-officials-profile-gamelist", args=[official.pk, 2027])

        for url, queries in (
            (game_url(gameday, game), GAME_QUERIES),
            (gameday_url(gameday), GAMEDAY_QUERIES),
        ):
            resp = self.get(url, queries)

            self.assertContains(resp, f'href="{profile}"')
            self.assertContains(resp, f"#{official.pk}</a>")
            self.assertContains(
                resp,
                '<span class="text-muted fst-italic">'
                "abgelaufen seit 29.02.2020</span>",
                html=True,
            )

        rows = resp.context["report"].officials
        assert {row.profile_url for row in rows} == {profile, ""}
        game_rows = resp.context["report"].games[0].officials
        assert {row.profile_url for row in game_rows} == {profile, ""}

    def test_a_game_without_results_or_penalties(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        game.gameresult_set.all().delete()
        game.teamlog_set.all().delete()

        resp = self.get(game_url(gameday, game), NO_TEAMS_QUERIES)

        self.assertContains(resp, "In diesem Spiel gab es keine Strafen")
        self.assertNotContains(resp, "Kein Passcheck")
        self.assertNotContains(resp, "None")

    def test_violations_of_the_game_are_listed(self):
        gameday = report_gameday()
        LeagueSeasonConfigFactory(
            league=gameday.league,
            season=gameday.season,
            check_officials_automatically=True,
            min_officials_per_game=1,
        )

        resp = self.get(game_url(gameday, gameday.gameinfo_set.get()), CHECKED_QUERIES)

        self.assertContains(resp, "Offizielle unvollständig:")
        self.assertContains(resp, "Nicht genug Offizielle mit Lizenz")


class TestGamedayPage(StaffPages):
    def test_links_every_game_page_and_keeps_the_csv_link(self):
        gameday = report_gameday(games=3, with_rosters=True)

        resp = self.get(gameday_url(gameday), GAMEDAY_QUERIES)

        self.assertContains(resp, "Spieltagsbericht")
        for game in gameday.gameinfo_set.all():
            self.assertContains(resp, f'href="{game_url(gameday, game)}"')
        self.assertContains(
            resp, reverse(MATCHREPORT_GAMEDAY_PASSCHECK_DOWNLOAD, args=[gameday.pk])
        )
        self.assertContains(resp, "Automatische Prüfung der Offiziellen:")
        self.assertContains(resp, "Keine Konfiguration")
        self.assertContains(resp, "10401")
        self.assertContains(resp, "passchecker")
        self.assertContains(resp, "nachgereicht")
        self.assertContains(resp, "01.05.2027")
        self.assertNotContains(resp, "Kein Passcheck</span></td>")

    def test_half_time_score_of_finished_games_only(self):
        gameday = report_gameday(games=2)
        first, second = gameday.gameinfo_set.order_by("scheduled")
        second.status = "2. Halbzeit"
        second.save()
        second.gameresult_set.update(fh=19)

        resp = self.get(gameday_url(gameday), GAMEDAY_QUERIES)

        self.assertContains(resp, "<th>Halbzeit</th>")
        assert cells(resp.content.decode(), "data-halftime") == ["13 : 6", ""]

    def test_the_query_count_does_not_grow_with_the_games(self):
        for games in (1, 3):
            gameday = report_gameday(games=games, with_rosters=True)
            self.get(gameday_url(gameday), GAMEDAY_QUERIES)
            self.get(game_url(gameday, gameday.gameinfo_set.first()), GAME_QUERIES)

    def test_no_roster_is_a_warning_only_if_others_were_checked(self):
        unchecked = report_gameday()
        resp = self.get(gameday_url(unchecked), GAMEDAY_QUERIES)
        self.assertContains(resp, '<span class="text-muted">Kein Passcheck</span>', 2)
        self.assertNotContains(resp, 'text-bg-danger">Kein Passcheck')

        home = unchecked.gameinfo_set.get().gameresult_set.get(isHome=True).team
        roster_player(unchecked, home, 3, "Alex", "Muster", "10401")
        resp = self.get(gameday_url(unchecked), GAMEDAY_QUERIES)
        self.assertContains(
            resp, '<span class="badge text-bg-danger">Kein Passcheck</span>', 1
        )

    def test_a_placeholder_team_is_not_warned_before_it_plays(self):
        gameday = report_gameday(with_rosters=True)
        upcoming = add_placeholder_game(gameday)
        muted = '<span class="text-muted">Kein Passcheck</span>'
        red = 'text-bg-danger">Kein Passcheck'

        overview = self.get(gameday_url(gameday), GAMEDAY_QUERIES)
        sheet = self.get(game_url(gameday, upcoming), GAME_QUERIES)

        for resp in (overview, sheet):
            self.assertContains(resp, muted, 2)
            self.assertNotContains(resp, red)

        upcoming.status = Gameinfo.STATUS_IN_PROGRESS
        upcoming.save()
        overview = self.get(gameday_url(gameday), GAMEDAY_QUERIES)
        sheet = self.get(game_url(gameday, upcoming), GAME_QUERIES)

        for resp in (overview, sheet):
            self.assertContains(resp, red, 2)
            self.assertNotContains(resp, muted)

    def test_a_linked_official_without_a_name_is_shown_by_their_own_name(self):
        gameday = report_gameday()
        game = gameday.gameinfo_set.get()
        official = OfficialFactory(
            first_name="Robin", last_name="Pfiff", team=TeamFactory()
        )
        GameOfficial.objects.filter(gameinfo=game).update(official=official, name="")

        for url, queries in (
            (game_url(gameday, game), GAME_QUERIES),
            (gameday_url(gameday), GAMEDAY_QUERIES),
        ):
            pin_request_path_caches()
            with self.assertNumQueries(queries):
                resp = self.client.get(url)

            self.assertContains(resp, "<td>Robin Pfiff</td>")

    def test_a_gameday_without_games(self):
        gameday = report_gameday(games=0)

        resp = self.get(gameday_url(gameday), NO_TEAMS_QUERIES)

        assert resp.status_code == HTTPStatus.OK
        self.assertContains(resp, "An diesem Spieltag gibt es keine Spiele.")

    def test_free_text_is_escaped(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()
        evil = "<script>alert({})</script>"
        GameSetup.objects.filter(gameinfo=game).update(note=evil.format(1))
        PasscheckVerification.objects.filter(gameday=gameday).update(
            official_name=evil.format(2), note="line one\n" + evil.format(3)
        )
        PasscheckVerification.objects.get(
            gameday=gameday
        ).user.__class__.objects.filter(username="passchecker").update(
            username=evil.format(4)
        )
        home = game.gameresult_set.get(isHome=True).team
        home.description = evil.format(5)
        home.name = evil.format(8)
        home.save()
        game.teamlog_set.update(input=evil.format(6))
        GameOfficial.objects.filter(gameinfo=game).update(name=evil.format(7))

        with self.assertNumQueries(GAMEDAY_QUERIES):
            on_gameday = self.client.get(gameday_url(gameday)).content.decode()
        on_game = self.get(game_url(gameday, game), GAME_QUERIES).content.decode()

        for number in (1, 2, 3, 4, 5, 7, 8):
            assert evil.format(number) not in on_gameday
            assert f"&lt;script&gt;alert({number})&lt;/script&gt;" in on_gameday
        for number in (1, 5, 6, 7):
            assert evil.format(number) not in on_game
            assert f"&lt;script&gt;alert({number})&lt;/script&gt;" in on_game
        assert "line one<br>" in on_gameday

    def test_a_passcheck_without_note_is_blank(self):
        gameday = report_gameday(with_rosters=True)
        PasscheckVerification.objects.filter(gameday=gameday).update(note=None)

        with self.assertNumQueries(GAMEDAY_QUERIES):
            resp = self.client.get(gameday_url(gameday))

        self.assertNotContains(resp, "None")

    def test_extern_pages_have_no_site_header(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()
        for url, queries in (
            (gameday_url(gameday), GAMEDAY_QUERIES),
            (game_url(gameday, game), GAME_QUERIES),
        ):
            self.assertContains(self.get(url, queries), SITE_HEADER)
            resp = self.get(url, queries, {"isExtern": "1"})
            self.assertNotContains(resp, SITE_HEADER)
            self.assertNotContains(resp, "<h1")
        # following a link keeps the extern mode
        resp = self.get(gameday_url(gameday), GAMEDAY_QUERIES, {"isExtern": "1"})
        self.assertContains(resp, f'href="{game_url(gameday, game)}?isExtern=1"')


class TestGameIds(StaffPages):
    """Games go by their database id, so a number always names one game."""

    def setUp(self):
        super().setUp()
        # keeps the ids of the gameday under test apart from 1, 2, 3
        report_gameday(games=3)
        self.gameday = report_gameday(games=2)
        self.first, self.second = self.gameday.gameinfo_set.order_by("scheduled")

    def test_the_gameday_page_shows_gameday_and_game_ids(self):
        resp = self.get(gameday_url(self.gameday), GAMEDAY_QUERIES)

        self.assertContains(resp, "Spieltag-ID")
        self.assertContains(resp, f"<div data-gameday-id>{self.gameday.pk}</div>")
        self.assertContains(resp, "<th>Spiel-ID</th>")
        assert cells(resp.content.decode(), "data-game-id") == [
            str(self.first.pk),
            str(self.second.pk),
        ]
        self.assertContains(resp, f"Spiel {self.second.pk}:")
        self.assertContains(resp, f'aria-label="Spiel {self.second.pk} öffnen"')

    def test_the_referee_team_is_shown_with_its_full_name(self):
        with self.assertNumQueries(1):
            Team.objects.filter(pk=self.first.officials_id).update(
                description="Falken Berlin"
            )

        overview = self.get(gameday_url(self.gameday), GAMEDAY_QUERIES)
        sheet = self.get(game_url(self.gameday, self.first), GAME_QUERIES)

        self.assertContains(overview, "<th>Schiedsrichter-Team</th>")
        assert cells(overview.content.decode()).count("Falken Berlin") == 2
        self.assertContains(sheet, "Falken Berlin")

    def test_officials_link_the_games_they_officiated(self):
        for query in ("", "?isExtern=1"):
            resp = self.get(gameday_url(self.gameday) + query, GAMEDAY_QUERIES)

            links = ", ".join(
                f'<a href="{game_url(self.gameday, game)}{query}">{game.pk}</a>'
                for game in (self.first, self.second)
            )
            self.assertContains(resp, "<th>Spiel-IDs</th>")
            self.assertContains(resp, f"<td data-games>{links}</td>")

    def test_every_cell_of_a_game_row_is_a_real_link(self):
        # Safari before 27 ignores a positioned row, so a link stretched over
        # the row would cover the whole table and open the last game
        for query in ("", "?isExtern=1"):
            resp = self.get(gameday_url(self.gameday) + query, GAMEDAY_QUERIES)

            html = resp.content.decode()
            self.assertNotContains(resp, "onclick=")
            self.assertNotContains(resp, "stretched-link")
            rows = re.findall(r"<tr data-game-row>(.*?)</tr>", html, re.S)
            assert len(rows) == 2
            for row, game in zip(rows, (self.first, self.second)):
                tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
                href = f'href="{game_url(self.gameday, game)}{query}"'
                assert len(tds) == 11
                for td in tds:
                    link = re.fullmatch(r"\s*(<a [^>]*>)(.+?)</a>\s*", td, re.S)
                    assert link and href in link[1], td
                # one tab stop per row
                assert sum('tabindex="-1"' not in td for td in tds) == 1

    def test_the_game_page_names_games_by_id(self):
        resp = self.get(game_url(self.gameday, self.first), GAME_QUERIES)

        self.assertContains(
            resp,
            f'<li class="breadcrumb-item active">Spiel {self.first.pk}</li>',
        )
        self.assertContains(resp, f"Spiel {self.second.pk} <i")


class TestAccess(TestCase):
    def setUp(self):
        pin_request_path_caches()

    def get(self, url, queries):
        pin_request_path_caches()
        with self.assertNumQueries(queries):
            return self.client.get(url)

    def test_non_staff_is_redirected_to_login_on_the_game_page(self):
        gameday = report_gameday()
        url = game_url(gameday, gameday.gameinfo_set.get())

        with self.assertNumQueries(1):
            resp = self.client.get(url)

        assert resp.status_code == HTTPStatus.FOUND
        assert f"/login/?next={url}" in resp.url

    def test_without_passcheck_read_no_player_data_is_shown(self):
        w = World()
        league_admin = w.user_with("la", preset="LEAGUE_ADMIN", league=w.a).user
        gameday = report_gameday(games=3, with_rosters=True)
        Gameday.objects.filter(pk=gameday.pk).update(league=w.a)
        game = Gameinfo.objects.filter(gameday=gameday).first()
        # matchreport.read is on, passcheck.read stays staff-only
        set_rollout(league="platform", area="misc", mode=ON)
        self.client.force_login(league_admin)

        for url, queries in (
            (gameday_url(gameday), DENIED_GAMEDAY_QUERIES),
            (game_url(gameday, game), DENIED_GAME_QUERIES),
        ):
            pin_request_path_caches()
            with self.assertNumQueries(queries):
                resp = self.client.get(url)

            self.assertContains(resp, DENIED)
            self.assertNotContains(resp, "10401")
            self.assertNotContains(resp, "Muster, Alex")
            self.assertNotContains(resp, "Kein Passcheck")
            self.assertNotContains(resp, "passchecker")
            self.assertNotContains(resp, "nachgereicht")
            self.assertNotContains(resp, "Passcheck CSV")
            # without officials.read_unmasked: no actions
            self.assertNotContains(resp, "Zuordn")
        # captain names stay visible to report readers
        self.assertContains(resp, "Fiktiv")

    def test_without_officials_read_unmasked_an_empty_name_stays_empty(self):
        w = World()
        league_admin = w.user_with("la", preset="LEAGUE_ADMIN", league=w.a).user
        gameday = report_gameday()
        Gameday.objects.filter(pk=gameday.pk).update(league=w.a)
        game = gameday.gameinfo_set.get()
        official = OfficialFactory(
            first_name="Robin", last_name="Pfiff", team=TeamFactory()
        )
        GameOfficial.objects.filter(gameinfo=game).update(official=official, name="")
        set_rollout(league="platform", area="misc", mode=ON)
        self.client.force_login(league_admin)

        for url, queries in (
            (gameday_url(gameday), DENIED_GAMEDAY_QUERIES),
            (game_url(gameday, game), DENIED_GAME_QUERIES),
        ):
            pin_request_path_caches()
            with self.assertNumQueries(queries):
                resp = self.client.get(url)

            self.assertContains(resp, f"#{official.pk}</a>")
            self.assertNotContains(resp, "Pfiff")

    def test_a_league_admin_cannot_open_another_leagues_game(self):
        w = World()
        league_admin = w.user_with("la", preset="LEAGUE_ADMIN", league=w.a).user
        own, foreign = report_gameday(), report_gameday()
        Gameday.objects.filter(pk=own.pk).update(league=w.a)
        Gameday.objects.filter(pk=foreign.pk).update(league=w.b)
        foreign_game = foreign.gameinfo_set.get()
        set_rollout(league="platform", area="misc", mode=ON)
        self.client.force_login(league_admin)
        smuggled = reverse(MATCHREPORT_GAME_DETAIL, args=[own.pk, foreign_game.pk])
        pin_request_path_caches()

        with self.assertNumQueries(DENIED_GAME_QUERIES):
            resp = self.client.get(smuggled)
        assert resp.status_code == HTTPStatus.NOT_FOUND
        pin_request_path_caches()
        with self.assertNumQueries(6):
            resp = self.client.get(game_url(foreign, foreign_game))
        assert resp.status_code == HTTPStatus.FORBIDDEN


class TestGameMarkerColumn(StaffPages):
    # query-assertion-exempt: asserts the rendered marker column, not a budget
    def test_screen_sheet_prints_markers(self):
        gameday = report_gameday(with_rosters=True)
        Player.objects.filter(pass_number="10401").update(
            foreigner_marker=True, has_youth_pass=True
        )
        game = gameday.gameinfo_set.get()

        resp = self.get(game_url(gameday, game), GAME_QUERIES)

        self.assertContains(resp, "<td>AJ</td>", html=False)
