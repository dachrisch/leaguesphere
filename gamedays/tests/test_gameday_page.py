"""Structure of the gameday page: header, admin panel, schedule, sections."""

from types import SimpleNamespace
from unittest.mock import patch

from bs4 import BeautifulSoup
from django.test import TestCase
from django.urls import reverse

from gamedays.constants import LEAGUE_GAMEDAY_DETAIL
from gamedays.models import Gameday, GamedayDesignerState, Gameinfo, Gameresult, League
from gamedays.service import detail_context
from gamedays.service.gameday_migration_service import GamedayMigrationError
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import ResourceUrlFactory, UserFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from league_table.tests.setup_factories.db_setup_leaguetable import (
    LEAGUE_TABLE_TEST_RULESET,
)
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
)

SECTIONS = ["spielplan", "vorrunden-tabelle", "abschlusstabelle", "statistik", "links"]
BUILD_PLAN = (
    "gamedays.service.gameday_migration_service.GamedayMigrationService.build_plan"
)
SCRIPT = "<script>alert(1)</script>"


class GamedayPageBase(TestCase):
    def page(self, gameday, query=""):
        pin_request_path_caches()
        url = reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk})
        self.response = self.client.get(url + query, HTTP_ACCEPT_LANGUAGE="de")
        assert self.response.status_code == 200
        return BeautifulSoup(self.response.content.decode(), "html.parser")

    def staff(self):
        self.client.force_login(UserFactory(is_staff=True))

    def author(self, gameday):
        user = UserFactory(username="author", is_staff=False)
        Gameday.objects.filter(pk=gameday.pk).update(author=user)
        self.client.force_login(user)


def text(node):
    return " ".join(node.get_text(" ").split())


class TestHeader(GamedayPageBase):
    def test_title_line_map_link_and_one_main_action(self):
        gameday = DBSetup().g62_qualify_finished()
        gameday.address = "Stadion & Halle, Köln"
        gameday.save()
        with self.assertNumQueries(13):
            soup = self.page(gameday)

        assert [text(h1) for h1 in soup.find_all("h1")] == [gameday.name]
        header = soup.select_one(".gameday-header")
        assert text(header.select_one(".gameday-facts")).startswith(gameday.league.name)
        assert header.time["datetime"].startswith(str(gameday.date))
        [venue] = header.select("a.gameday-venue")
        assert text(venue) == "Stadion & Halle, Köln"
        assert "query=Stadion%20%26%20Halle%2C%20K%C3%B6ln" in venue["href"]
        [main] = soup.select("main .btn-primary, main .btn-success")
        assert text(main) == "Liveticker öffnen"

    def test_no_venue_link_without_an_address(self):
        gameday = DBSetup().create_empty_gameday()
        Gameday.objects.filter(pk=gameday.pk).update(address="")
        with self.assertNumQueries(7):
            soup = self.page(gameday)
        assert soup.select(".gameday-venue") == []

    def test_headings_go_down_one_level_at_a_time(self):
        gameday = DBSetup().g62_finished()
        gameday.allow_teams_to_apply_override = True
        gameday.save()
        self.staff()
        with self.assertNumQueries(25):
            soup = self.page(gameday)
        for hidden in soup.select("#deleteModal, .site-header, header.ls-header"):
            hidden.decompose()
        levels = [int(h.name[1]) for h in soup.main.find_all(["h1", "h2", "h3", "h4"])]
        assert levels[0] == 1
        assert all(b - a <= 1 for a, b in zip(levels, levels[1:])), levels


class TestAdminPanel(GamedayPageBase):
    def entries(self, soup):
        return [text(node) for node in soup.select("#gameday-manage .list-group a")]

    def deletes(self, soup):
        return [text(node) for node in soup.select("#gameday-manage [data-url]")]

    def test_guests_get_neither_button_nor_panel(self):
        gameday = DBSetup().g62_qualify_finished()
        with self.assertNumQueries(13):
            soup = self.page(gameday)
        assert soup.find(id="gameday-manage") is None
        assert soup.select('[data-bs-toggle="offcanvas"]') == []
        assert soup.select("#deleteModal") == []

    @patch(BUILD_PLAN, return_value={})
    def test_staff_find_every_action_in_the_panel(self, _):
        gameday = DBSetup().g62_qualify_finished()
        self.staff()
        with self.assertNumQueries(23):
            soup = self.page(gameday)
        [button] = soup.select('button[data-bs-toggle="offcanvas"]')
        assert text(button) == "Verwalten"
        assert button["data-bs-target"] == "#gameday-manage"
        assert self.entries(soup) == [
            "Spieltag bearbeiten",
            "Zum Designer migrieren",
            "Spielplan bearbeiten",
            "Spielberichtsbogen",
            "Passcheck-Liste herunterladen",
            "Team-Anmeldung",
        ]
        assert self.deletes(soup) == ["Spielplan löschen", "Spieltag löschen"]
        for delete in soup.select("#gameday-manage [data-url]"):
            assert delete["data-bs-target"] == "#deleteModal"
            assert soup.find(id=delete["aria-describedby"]).get_text(strip=True)

    @patch(BUILD_PLAN, side_effect=GamedayMigrationError("no template"))
    def test_a_gameday_without_games_offers_to_create_the_schedule(self, _):
        gameday = DBSetup().create_empty_gameday()
        self.staff()
        with self.assertNumQueries(17):
            soup = self.page(gameday)
        section = soup.find(id="spielplan")
        assert "Spielplan wurde noch nicht erstellt." in text(section)
        assert "None" not in text(section)
        assert soup.find(id="schedule") is None
        assert soup.find(id="search") is None
        assert "Spielplan erstellen" in self.entries(soup)
        assert "Spielplan bearbeiten" not in self.entries(soup)
        assert text(section.select_one("a.btn")) == "Spielplan erstellen"
        assert self.deletes(soup) == ["Spieltag löschen"]

    @patch(BUILD_PLAN, return_value={})
    def test_the_name_in_the_delete_question_stays_text(self, _):
        # the dialog puts data-message into innerHTML
        gameday = DBSetup().create_empty_gameday()
        Gameday.objects.filter(pk=gameday.pk).update(name=SCRIPT)
        self.staff()
        with self.assertNumQueries(17):
            soup = self.page(gameday)
        [delete] = soup.select("#gameday-manage [data-url]")
        assert "&lt;script&gt;" in delete["data-message"]
        assert "<script>" not in delete["data-message"]

    def test_a_designer_gameday_opens_in_the_designer(self):
        gameday = DBSetup().create_empty_gameday()
        GamedayDesignerState.objects.create(
            gameday=gameday, state_data={"nodes": [{"id": "1", "type": "field"}]}
        )
        self.staff()
        with self.assertNumQueries(15):
            soup = self.page(gameday)
        assert "Spielplan im Designer bearbeiten" in self.entries(soup)
        assert "Spielplan erstellen" not in str(soup)
        assert self.deletes(soup) == ["Spieltag löschen"]

    @patch(BUILD_PLAN, return_value={})
    def test_an_author_gets_only_what_the_permissions_allow(self, _):
        gameday = DBSetup().g62_qualify_finished()
        self.author(gameday)
        with self.assertNumQueries(19):
            soup = self.page(gameday)
        assert self.entries(soup) == ["Zum Designer migrieren"]
        assert self.deletes(soup) == []

    @patch(BUILD_PLAN, side_effect=GamedayMigrationError("no template"))
    def test_no_button_without_an_action(self, _):
        gameday = DBSetup().g62_qualify_finished()
        self.author(gameday)
        with self.assertNumQueries(19):
            soup = self.page(gameday)
        assert soup.find(id="gameday-manage") is None
        assert soup.select('[data-bs-toggle="offcanvas"]') == []


class TestSchedule(GamedayPageBase):
    def test_rows_name_their_cells_and_carry_no_id_column(self):
        gameday = DBSetup().g62_finished()
        with self.assertNumQueries(13):
            soup = self.page(gameday)
        [table] = soup.select("#spielplan #schedule")
        head = [text(th) for th in table.select("thead th")]
        assert head == [
            "Zeit",
            "Feld",
            "Heim",
            "Ergebnis",
            "Gast",
            "Runde",
            "Offizielle",
            "Status",
            "Zum Spiel",
        ]
        rows = table.select("tbody tr")
        assert len(rows) == gameday.gameinfo_set.count()
        for row in rows:
            assert len(row.find_all("td")) == len(head)
            pk = row["id"].removeprefix("game-")
            assert row.a["href"].endswith(f"/game/{pk}")
            assert row.a["target"] == "_top"

    def test_started_and_finished_games_are_linked(self):
        gameday = DBSetup().g62_qualify_finished()
        started, *planned = gameday.gameinfo_set.exclude(status="beendet")
        Gameinfo.objects.filter(pk=started.pk).update(status="1. Halbzeit")
        with self.assertNumQueries(13):
            soup = self.page(gameday)
        assert soup.select_one(f"#game-{started.pk} a")
        assert soup.select_one("#schedule tbody tr a")
        for game in planned:
            assert text(soup.select_one(f"#game-{game.pk} .schedule-link")) == ""

    @patch(BUILD_PLAN, return_value={})
    def test_staff_read_the_id_of_planned_games(self, _):
        gameday = DBSetup().g62_status_empty()
        self.staff()
        with self.assertNumQueries(23):
            soup = self.page(gameday)
        assert soup.select("#schedule a") == []
        for game in gameday.gameinfo_set.all():
            cell = soup.select_one(f"#game-{game.pk} .schedule-link")
            assert text(cell) == f"ID {game.pk}"

    def test_a_game_without_points_shows_dashes(self):
        gameday = DBSetup().g62_status_empty()
        Gameresult.objects.filter(gameinfo__gameday=gameday).update(
            fh=None, sh=None, pa=None
        )
        with self.assertNumQueries(13):
            soup = self.page(gameday)
        for cell in soup.select("#schedule tbody .schedule-result"):
            assert text(cell) == "– : –"

    @patch(BUILD_PLAN, return_value={})
    def test_staff_read_the_id_of_played_games_in_the_link(self, _):
        gameday = DBSetup().g62_finished()
        self.staff()
        with self.assertNumQueries(23):
            soup = self.page(gameday)
        titles = [a["title"] for a in soup.select("#schedule a")]
        pks = gameday.gameinfo_set.values_list("pk", flat=True)
        assert sorted(titles) == sorted(f"ID {pk}" for pk in pks)

    def test_every_value_is_escaped(self):
        gameday = DBSetup().g62_qualify_finished()
        game = gameday.gameinfo_set.first()
        Gameinfo.objects.filter(pk=game.pk).update(stage=SCRIPT, standing=SCRIPT)
        for team in (game.officials, game.gameresult_set.first().team):
            team.name = f"{team.pk}{SCRIPT}"
            team.description = f"{SCRIPT}{team.pk}"
            team.save()
        Gameday.objects.filter(pk=gameday.pk).update(
            name=SCRIPT, address=SCRIPT, status=Gameday.STATUS_PUBLISHED
        )
        with self.assertNumQueries(13):
            self.page(gameday)
        html = self.response.content.decode()
        assert SCRIPT not in html
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html

    def test_more_games_cost_no_more_queries(self):
        small = DBSetup().create_main_round_gameday(number_teams=4, status="beendet")
        with self.assertNumQueries(13):
            self.page(small)
        large = DBSetup().g62_finished()
        with self.assertNumQueries(13):
            soup = self.page(large)
        assert large.gameinfo_set.count() > small.gameinfo_set.count()
        assert len(soup.select("#schedule tbody tr")) == large.gameinfo_set.count()

    def test_the_search_is_labelled(self):
        gameday = DBSetup().g62_qualify_finished()
        with self.assertNumQueries(13):
            soup = self.page(gameday)
        field = soup.find(id="search")
        assert text(soup.find("label", attrs={"for": "search"}))
        # useless without its script, which reveals it
        assert field.find_parent(attrs={"data-schedule-search": True}).has_attr(
            "hidden"
        )


class TestOfficials(GamedayPageBase):
    def test_signed_up_officials_stand_below_the_schedule(self):
        gameday = DBSetup().create_empty_gameday()
        LeagueSeasonConfigFactory(
            league=gameday.league,
            season=gameday.season,
            allow_officials_to_register=True,
        )
        with patch(
            "officials.service.gamedays_hooks.OfficialSignupService"
            ".get_signed_up_officials",
            return_value=[SimpleNamespace(id=5, first_name="Kim", last_name="<b>")],
        ):
            with self.assertNumQueries(7):
                soup = self.page(gameday)
        box = soup.select_one("#spielplan .gameday-officials")
        assert text(box.li) == "Kim <b>"
        assert text(box.select_one("a.btn")) == "Zur Anmeldung"

    def test_nobody_signed_up_yet(self):
        gameday = DBSetup().create_empty_gameday()
        LeagueSeasonConfigFactory(
            league=gameday.league,
            season=gameday.season,
            allow_officials_to_register=True,
        )
        with self.assertNumQueries(8):
            soup = self.page(gameday)
        box = soup.select_one("#spielplan .gameday-officials")
        assert "Bisher hat sich niemand gemeldet." in text(box)


class TestSections(GamedayPageBase):
    def test_tabs_link_to_the_sections_in_order(self):
        gameday = DBSetup().g62_finished()
        with self.assertNumQueries(13):
            soup = self.page(gameday)
        links = [a["href"] for a in soup.select("[data-gameday-tabs] a")]
        assert links == [f"#{name}" for name in SECTIONS]
        # phones show a shorter word, the accessible name stays the full one
        short = soup.select_one("[data-gameday-tabs] .gameday-tab-short")
        assert (text(short), short["aria-hidden"]) == ("Vorrunde", "true")
        sections = soup.select("main section.gameday-section")
        assert [section["id"] for section in sections] == SECTIONS
        for section in sections:
            heading = soup.find(id=section["aria-labelledby"])
            assert heading.name == "h2" and text(heading)
            # visible until the script narrows the page to one section
            assert not section.has_attr("hidden")
            assert "is-inactive" not in section["class"]

    def test_ids_are_unique(self):
        gameday = DBSetup().g62_finished()
        self.staff()
        with self.assertNumQueries(25):
            soup = self.page(gameday)
        ids = [node["id"] for node in soup.main.find_all(id=True)]
        assert sorted(ids) == sorted(set(ids))

    def test_empty_sections_say_when_they_fill(self):
        gameday = DBSetup().create_empty_gameday()
        with self.assertNumQueries(7):
            soup = self.page(gameday)
        expected = {
            "spielplan": "Spielplan wurde noch nicht erstellt.",
            "vorrunden-tabelle": "Die Tabelle erscheint, sobald Vorrundenspiele "
            "im Spielplan stehen.",
            "abschlusstabelle": "Abschlusstabelle wird berechnet, sobald alle "
            "Spiele beendet sind.",
            "statistik": "Statistiken sind nach dem 1. Spiel verfügbar.",
            "links": "Streams und weitere Links stehen hier, sobald sie "
            "eingetragen sind.",
        }
        for name, message in expected.items():
            assert message in text(soup.find(id=name)), name

    def test_games_without_events_have_no_empty_statistics_table(self):
        gameday = DBSetup().g62_qualify_finished()
        with self.assertNumQueries(13):
            soup = self.page(gameday)
        section = soup.find(id="statistik")
        assert section.find("table") is None
        assert text(section).count("nach den ersten Spielen verfügbar") == 2

    def test_a_gameday_without_playoffs_still_explains_the_final_table(self):
        gameday = DBSetup().create_main_round_gameday(status="beendet")
        with self.assertNumQueries(13):
            soup = self.page(gameday)
        assert "da es keine Playoffs gibt" in text(soup.find(id="abschlusstabelle"))

    @patch("league_table.service.datatypes.LeagueConfigRuleset.from_ruleset")
    def test_tables_render_without_a_league_table_page(self, ruleset):
        ruleset.return_value = LEAGUE_TABLE_TEST_RULESET
        gameday = DBSetup().g62_finished()
        LeagueSeasonConfigFactory(league=gameday.league, season=gameday.season)
        League.objects.filter(pk=gameday.league_id).update(slug="")
        with self.assertNumQueries(13):
            soup = self.page(gameday)
        for name in ("vorrunden-tabelle", "abschlusstabelle"):
            section = soup.find(id=name)
            assert section.find("table"), name
            assert "round_index" not in str(section) and "{'table'" not in str(section)
        assert soup.select("#abschlusstabelle a.btn") == []

    def test_raw_tables_of_a_missing_contributor_still_render(self):
        gameday = DBSetup().g62_finished()
        with patch.dict(detail_context.CONTRIBUTORS, {}, clear=True):
            with self.assertNumQueries(10):
                soup = self.page(gameday)
        assert soup.select("#vorrunden-tabelle table")
        assert len(soup.select("#schedule")) == 1

    def test_links_open_in_a_new_tab_and_name_their_target(self):
        gameday = DBSetup().create_empty_gameday()
        url = ResourceUrlFactory(gameday=gameday)
        with self.assertNumQueries(7):
            soup = self.page(gameday)
        [link] = soup.select("#links a")
        assert link["href"] == url.url
        assert url.description in text(link)
        assert link["target"] == "_blank"


class TestEmbedded(GamedayPageBase):
    def test_embeds_fold_the_tables_and_have_no_header_tabs_or_panel(self):
        gameday = DBSetup().g62_finished()
        with self.assertNumQueries(13):
            soup = self.page(gameday, "?isExtern=1")
        assert soup.select("header, nav, #gameday-manage") == []
        [h1] = soup.find_all("h1")
        assert "visually-hidden" in h1["class"]
        sections = soup.select(".gameday-section")
        assert [(s["id"], s.name) for s in sections] == [
            ("spielplan", "section"),
            ("links", "section"),
            ("vorrunden-tabelle", "details"),
            ("abschlusstabelle", "details"),
            ("statistik", "details"),
        ]
        for section in soup.select("details"):
            assert not section.has_attr("open")
            assert text(section.summary.h2)
