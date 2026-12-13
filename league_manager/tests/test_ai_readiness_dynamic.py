"""
Tests for dynamic-context AI files (/llms-dynamic.txt, /facts.json),
JSON-LD structured data and API throttling configuration.

Following TDD principles - these tests define the expected behavior
before implementation.
"""

import json
import re
from datetime import datetime, timedelta

from django.test import TestCase, Client
from django.test.client import RequestFactory
from django.urls import reverse

from gamedays.models import Gameday, Gameinfo, Gameresult, SeasonLeagueTeam
from gamedays.tests.setup_factories.factories import GamedayFactory, TeamFactory
from league_table.api.constants import API_LEAGUE_TABLE_BY_LEAGUE
from league_table.models import LeagueRulesetTieBreak
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
    TieBreakStepFactory,
)


class TestLlmsDynamicTxtEndpoint(TestCase):
    def setUp(self):
        self.client = Client()

    def test_llms_dynamic_txt_is_accessible(self):
        response = self.client.get("/llms-dynamic.txt")
        self.assertEqual(response.status_code, 200)

    def test_llms_dynamic_txt_returns_text_content_type(self):
        response = self.client.get("/llms-dynamic.txt")
        self.assertEqual(response["Content-Type"], "text/plain")

    def test_llms_dynamic_txt_documents_the_snapshot_as_public_api(self):
        response = self.client.get("/llms-dynamic.txt")
        self.assertContains(response, "/api/snapshot/")
        for include in ("games", "logs", "teams", "standings", "live"):
            self.assertContains(response, f"`{include}`")
        self.assertContains(response, "If-None-Match")

    def test_llms_dynamic_txt_documents_no_internal_endpoint(self):
        """Only the snapshot is a public contract; internal paths stay out."""
        body = self.client.get("/llms-dynamic.txt").content.decode()
        for internal in (
            "/api/liveticker/",
            "/api/league-table/",
            "/api/leagues/",
            "/api/gamedays/",
            "/api/game-progress/",
        ):
            self.assertNotIn(internal, body)
        self.assertIn("internal", body)

    def test_llms_dynamic_txt_explains_game_status_vocabulary(self):
        response = self.client.get("/llms-dynamic.txt")
        self.assertContains(response, "beendet")

    def test_llms_dynamic_txt_explains_freshness(self):
        response = self.client.get("/llms-dynamic.txt")
        self.assertContains(response, "Cache-Control")


class TestFactsJsonEndpoint(TestCase):
    def setUp(self):
        self.client = Client()

    def test_facts_json_is_accessible(self):
        response = self.client.get("/facts.json")
        self.assertEqual(response.status_code, 200)

    def test_facts_json_returns_json_content_type(self):
        response = self.client.get("/facts.json")
        self.assertIn("application/json", response["Content-Type"])

    def test_facts_json_contains_brand_facts(self):
        payload = json.loads(self.client.get("/facts.json").content)
        self.assertEqual(payload["name"], "LeagueSphere")
        self.assertIn("description", payload)
        self.assertIn("sport", payload)

    def test_facts_json_lists_only_the_public_snapshot(self):
        payload = json.loads(self.client.get("/facts.json").content)
        endpoints = payload["dynamicEndpoints"]
        self.assertEqual([e["url"] for e in endpoints], ["/api/snapshot/"])
        self.assertIn("updateFrequency", endpoints[0])
        self.assertTrue(endpoints[0]["crossOrigin"])

    def test_facts_json_names_the_official_public_api(self):
        payload = json.loads(self.client.get("/facts.json").content)
        self.assertEqual(payload["publicApi"]["url"], "/api/snapshot/")
        self.assertTrue(payload["publicApi"]["official"])
        self.assertIn(
            "Other /api/ paths are internal", payload["publicApi"]["description"]
        )

    def test_facts_json_references_agent_documentation(self):
        payload = json.loads(self.client.get("/facts.json").content)
        self.assertIn("/llms.txt", payload["agentDocumentation"])
        self.assertIn("/llms-dynamic.txt", payload["agentDocumentation"])

    def test_facts_json_documentation_matches_shared_constants(self):
        """The advertised docs are the STATIC_INFO_PATHS subset for agents."""
        from league_manager.constants import STATIC_INFO_PATHS

        payload = json.loads(self.client.get("/facts.json").content)
        self.assertEqual(
            payload["agentDocumentation"],
            [
                STATIC_INFO_PATHS["llms"],
                STATIC_INFO_PATHS["llms-full"],
                STATIC_INFO_PATHS["llms-dynamic"],
                STATIC_INFO_PATHS["agents"],
                STATIC_INFO_PATHS["security"],
            ],
        )

    def test_facts_json_and_dynamic_txt_are_guaranteed_exempt(self):
        """Both files are served without a database (STATIC_INFO_PATHS loop)."""
        from league_manager.middleware.db_guard import DatabaseGuardMiddleware
        from league_manager.middleware.maintenance import MaintenanceModeMiddleware

        for path in ("/facts.json", "/llms-dynamic.txt"):
            self.assertTrue(MaintenanceModeMiddleware._is_exempt(path))
            request = RequestFactory().get(path)
            DatabaseGuardMiddleware(lambda r: "ok")(request)
            self.assertEqual(getattr(request, "db_online", "skipped"), "skipped")


class TestLlmsTxtReferencesDynamicLayer(TestCase):
    def setUp(self):
        self.client = Client()

    def test_llms_txt_links_dynamic_reference(self):
        response = self.client.get("/llms.txt")
        self.assertContains(response, "/llms-dynamic.txt")

    def test_llms_txt_links_the_public_snapshot_api(self):
        response = self.client.get("/llms.txt")
        self.assertContains(response, "/api/snapshot/")
        self.assertNotContains(response, "/api/league-table/")

    def test_llms_txt_names_the_official_public_api(self):
        response = self.client.get("/llms.txt")
        self.assertContains(response, "Official public API")


class TestGameDetailJsonLd(TestCase):
    def setUp(self):
        self.client = Client()
        self.officials = TeamFactory(name="Ref Crew")
        self.home = TeamFactory(name="Home Team", description="Home Team")
        self.away = TeamFactory(name="Away Team", description="Away Team")
        self.gameday = GamedayFactory(status="PUBLISHED")
        self.game = Gameinfo.objects.create(
            gameday=self.gameday,
            scheduled="10:00",
            field=1,
            officials=self.officials,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Gruppe",
            standing="Gruppe 1",
        )
        Gameresult.objects.create(
            gameinfo=self.game, team=self.home, fh=10, sh=14, pa=6, isHome=True
        )
        Gameresult.objects.create(
            gameinfo=self.game, team=self.away, fh=6, sh=0, pa=24, isHome=False
        )
        # A result row without a team (legacy data) must be skipped by the
        # JSON-LD builder, not crash or leak a null team into the payload.
        Gameresult.objects.create(
            gameinfo=self.game, team=None, fh=0, sh=0, pa=0, isHome=True
        )
        self.url = reverse(
            "league-gameday-game-detail",
            kwargs={"gameday_pk": self.gameday.pk, "pk": self.game.pk},
        )

    def test_game_detail_contains_sports_event_json_ld(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "application/ld+json")
        self.assertContains(response, "SportsEvent")

    def test_json_ld_contains_teams_and_final_score(self):
        response = self.client.get(self.url)
        content = response.content.decode()
        ld_block = content.split('type="application/ld+json">')[1].split("</script>")[0]
        payload = json.loads(ld_block)
        self.assertEqual(payload["@type"], "SportsEvent")
        self.assertEqual(payload["homeTeam"]["name"], "Home Team")
        self.assertEqual(payload["awayTeam"]["name"], "Away Team")
        self.assertEqual(payload["homeTeam"]["score"], 24)
        self.assertEqual(payload["awayTeam"]["score"], 6)
        self.assertEqual(payload["eventStatus"], "https://schema.org/EventPassed")
        # the anonymous result row must not appear as a team
        self.assertEqual(
            set(payload.keys()) & {"homeTeam", "awayTeam"}, {"homeTeam", "awayTeam"}
        )

    def test_json_ld_contains_speakable(self):
        response = self.client.get(self.url)
        self.assertContains(response, "SpeakableSpecification")

    def _get_payload(self, url):
        response = self.client.get(url)
        content = response.content.decode()
        ld_block = content.split('type="application/ld+json">')[1].split("</script>")[0]
        return json.loads(ld_block)

    def test_json_ld_omits_location_when_gameday_has_no_address(self):
        payload = self._get_payload(self.url)
        self.assertNotIn("location", payload)

    def test_json_ld_contains_location_when_gameday_has_address(self):
        gameday = GamedayFactory(
            status="PUBLISHED", address="Sportplatz 1, 70173 Stuttgart"
        )
        game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled="10:00",
            field=1,
            officials=self.officials,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Gruppe",
            standing="Gruppe 1",
        )
        url = reverse(
            "league-gameday-game-detail",
            kwargs={"gameday_pk": gameday.pk, "pk": game.pk},
        )
        payload = self._get_payload(url)
        self.assertEqual(payload["location"]["@type"], "Place")
        self.assertEqual(
            payload["location"]["address"], "Sportplatz 1, 70173 Stuttgart"
        )

    def test_json_ld_contains_end_date_after_start_date(self):
        payload = self._get_payload(self.url)
        start = datetime.fromisoformat(payload["startDate"].removesuffix("Z"))
        end = datetime.fromisoformat(payload["endDate"].removesuffix("Z"))
        self.assertEqual(end - start, timedelta(minutes=70))

    def test_json_ld_contains_description_with_team_names(self):
        payload = self._get_payload(self.url)
        self.assertIn("Home Team", payload["description"])
        self.assertIn("Away Team", payload["description"])

    def test_json_ld_contains_default_image(self):
        payload = self._get_payload(self.url)
        self.assertTrue(payload["image"].endswith("teammanager/icons/football-og.jpg"))
        self.assertTrue(payload["image"].startswith("http"))

    def test_json_ld_contains_performer_with_both_teams(self):
        payload = self._get_payload(self.url)
        performer_names = {performer["name"] for performer in payload["performer"]}
        self.assertEqual(performer_names, {"Home Team", "Away Team"})

    def test_json_ld_contains_organizer_with_league_name(self):
        payload = self._get_payload(self.url)
        self.assertEqual(payload["organizer"]["name"], self.gameday.league.name)

    def test_json_ld_contains_free_offer_with_game_url(self):
        payload = self._get_payload(self.url)
        self.assertEqual(payload["offers"]["price"], "0")
        self.assertEqual(
            payload["offers"]["availability"], "https://schema.org/InStock"
        )
        self.assertTrue(payload["offers"]["url"].endswith(self.url))


class TestLeagueTableJsonLd(TestCase):
    def setUp(self):
        self.client = Client()
        self.config = LeagueSeasonConfigFactory()
        self.config.leagues_for_league_points.add(self.config.league)
        # Production rulesets always define tie-break steps; without one the
        # ranking engine crashes on empty tie-break columns.
        LeagueRulesetTieBreak.objects.create(
            ruleset=self.config.ruleset,
            step=TieBreakStepFactory(key="win_quotient"),
            order=0,
        )
        home = TeamFactory(name="Home Team", description="Home Team")
        away = TeamFactory(name="Away Team", description="Away Team")
        officials = TeamFactory(name="Ref Crew")
        membership = SeasonLeagueTeam.objects.create(
            season=self.config.season, league=self.config.league
        )
        membership.teams.add(home, away)
        # A finished game so the standing has computed rows to serialize.
        gameday = GamedayFactory(
            season=self.config.season,
            league=self.config.league,
            status=Gameday.STATUS_PUBLISHED,
        )
        game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled="10:00",
            field=1,
            officials=officials,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Gruppe",
            standing="Gruppe 1",
        )
        Gameresult.objects.create(
            gameinfo=game, team=home, fh=10, sh=10, pa=0, isHome=True
        )
        Gameresult.objects.create(
            gameinfo=game, team=away, fh=0, sh=0, pa=20, isHome=False
        )
        self.url = reverse(
            API_LEAGUE_TABLE_BY_LEAGUE, kwargs={"league": self.config.league.slug}
        )
        # the HTML league table route
        self.html_url = f"/leaguetable/{self.config.league.slug}/"

    def test_league_table_contains_sports_organization_json_ld(self):
        response = self.client.get(self.html_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "application/ld+json")
        self.assertContains(response, "SportsOrganization")
        self.assertContains(response, "SportsTeam")


class TestBaseJsonLd(TestCase):
    """Sitewide Organization + WebSite JSON-LD rendered by base.html."""

    def setUp(self):
        self.client = Client()

    def _ld_blocks(self, content):
        return re.findall(
            r'<script type="application/ld\+json">(.*?)</script>',
            content,
            re.DOTALL,
        )

    def _sitewide_payload(self, content):
        for block in self._ld_blocks(content):
            payload = json.loads(block)
            if isinstance(payload, dict) and "@graph" in payload:
                return payload
        self.fail("No sitewide @graph JSON-LD block found")

    def test_landing_page_contains_organization_and_website_json_ld(self):
        from gamedays.constants import LEAGUE_GAMEDAY_LIST

        response = self.client.get(reverse(LEAGUE_GAMEDAY_LIST))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "application/ld+json")
        self.assertContains(response, '"@type": "Organization"')
        self.assertContains(response, '"@type": "WebSite"')

    def test_sitewide_json_ld_is_valid_graph_with_absolute_urls(self):
        from gamedays.constants import LEAGUE_GAMEDAY_LIST

        content = self.client.get(reverse(LEAGUE_GAMEDAY_LIST)).content.decode()
        # every emitted block must parse as valid JSON
        blocks = self._ld_blocks(content)
        self.assertGreaterEqual(len(blocks), 1)
        for block in blocks:
            json.loads(block)
        payload = self._sitewide_payload(content)
        self.assertEqual(payload["@context"], "https://schema.org")
        by_type = {node["@type"]: node for node in payload["@graph"]}
        self.assertEqual(by_type["Organization"]["name"], "LeagueSphere")
        self.assertEqual(by_type["WebSite"]["name"], "LeagueSphere")
        for node in payload["@graph"]:
            for key in ("url", "logo"):
                if key in node:
                    self.assertTrue(
                        node[key].startswith("http"),
                        f"{node['@type']}.{key} must be absolute: {node[key]}",
                    )
        self.assertTrue(
            by_type["Organization"]["logo"].endswith(
                "teammanager/icons/football-og.jpg"
            )
        )

    def test_game_detail_coexists_with_sitewide_json_ld(self):
        officials = TeamFactory(name="Ref Crew")
        home = TeamFactory(name="Home Team", description="Home Team")
        away = TeamFactory(name="Away Team", description="Away Team")
        gameday = GamedayFactory(status="PUBLISHED")
        game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled="10:00",
            field=1,
            officials=officials,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Gruppe",
            standing="Gruppe 1",
        )
        Gameresult.objects.create(
            gameinfo=game, team=home, fh=10, sh=14, pa=6, isHome=True
        )
        Gameresult.objects.create(
            gameinfo=game, team=away, fh=6, sh=0, pa=24, isHome=False
        )
        url = reverse(
            "league-gameday-game-detail",
            kwargs={"gameday_pk": gameday.pk, "pk": game.pk},
        )
        content = self.client.get(url).content.decode()
        self.assertIn("SportsEvent", content)
        payload = self._sitewide_payload(content)
        by_type = {node["@type"]: node for node in payload["@graph"]}
        self.assertIn("Organization", by_type)
        self.assertIn("WebSite", by_type)

    def test_league_table_coexists_with_sitewide_json_ld(self):
        config = LeagueSeasonConfigFactory()
        config.leagues_for_league_points.add(config.league)
        LeagueRulesetTieBreak.objects.create(
            ruleset=config.ruleset,
            step=TieBreakStepFactory(key="win_quotient"),
            order=0,
        )
        home = TeamFactory(name="Home Team", description="Home Team")
        away = TeamFactory(name="Away Team", description="Away Team")
        officials = TeamFactory(name="Ref Crew")
        membership = SeasonLeagueTeam.objects.create(
            season=config.season, league=config.league
        )
        membership.teams.add(home, away)
        gameday = GamedayFactory(
            season=config.season,
            league=config.league,
            status=Gameday.STATUS_PUBLISHED,
        )
        game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled="10:00",
            field=1,
            officials=officials,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Gruppe",
            standing="Gruppe 1",
        )
        Gameresult.objects.create(
            gameinfo=game, team=home, fh=10, sh=10, pa=0, isHome=True
        )
        Gameresult.objects.create(
            gameinfo=game, team=away, fh=0, sh=0, pa=20, isHome=False
        )
        content = self.client.get(
            f"/leaguetable/{config.league.slug}/"
        ).content.decode()
        self.assertIn("SportsOrganization", content)
        payload = self._sitewide_payload(content)
        by_type = {node["@type"]: node for node in payload["@graph"]}
        self.assertIn("Organization", by_type)
        self.assertIn("WebSite", by_type)


class TestApiThrottleConfiguration(TestCase):
    def test_anonymous_throttle_is_configured(self):
        from django.conf import settings

        rest_settings = settings.REST_FRAMEWORK
        self.assertIn(
            "rest_framework.throttling.AnonRateThrottle",
            rest_settings["DEFAULT_THROTTLE_CLASSES"],
        )
        self.assertIn("anon", rest_settings["DEFAULT_THROTTLE_RATES"])
