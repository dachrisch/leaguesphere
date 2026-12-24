"""The published OpenAPI schema matches what GET /api/snapshot/ really serves."""

from datetime import date

from gamedays.api.snapshot import VALID_INCLUDES
from gamedays.api.snapshot_schema import INCLUDE_TOKENS
from gamedays.api.tests import test_snapshot_public_api as fixtures
from gamedays.api.tests.test_snapshot import SNAPSHOT_URL
from gamedays.models import Gameinfo, SeasonLeagueTeam, TeamNameHistory
from gamedays.tests.setup_factories.factories import TeamFactory, TeamLogFactory
from league_manager.public_openapi import public_openapi_document
from league_table.models import LeagueRulesetTieBreak
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
    TieBreakStepFactory,
)

JSON_TYPES = {
    "integer": int,
    "number": (int, float),
    "string": str,
    "boolean": bool,
    "array": list,
    "object": dict,
}


def schema_errors(value, schema, components, where="$"):
    """Differences between a JSON value and its schema, in both directions."""
    while "$ref" in schema or "allOf" in schema:
        if value is None and schema.get("nullable"):
            return []
        reference = schema.get("$ref") or schema["allOf"][0]["$ref"]
        schema = components[reference.rsplit("/", 1)[1]]
    if value is None:
        return [] if schema.get("nullable") else [f"{where}: unexpected null"]
    expected = JSON_TYPES[schema["type"]]
    if not isinstance(value, expected) or (
        isinstance(value, bool) and expected is not bool
    ):
        return [f"{where}: {type(value).__name__} is not {schema['type']}"]
    errors = []
    if isinstance(value, list):
        for index, item in enumerate(value):
            errors += schema_errors(
                item, schema["items"], components, f"{where}[{index}]"
            )
    elif isinstance(value, dict) and "properties" in schema:
        properties = schema["properties"]
        errors += [f"{where}.{key}: undocumented" for key in value.keys() - properties]
        errors += [
            f"{where}.{key}: missing"
            for key in set(schema.get("required", ())) - value.keys()
        ]
        for key in value.keys() & properties.keys():
            errors += schema_errors(
                value[key], properties[key], components, f"{where}.{key}"
            )
    elif isinstance(value, dict) and schema.get("additionalProperties"):
        for key, item in value.items():
            errors += schema_errors(
                item, schema["additionalProperties"], components, f"{where}.{key}"
            )
    return errors


def snapshot_errors(payload):
    components = public_openapi_document()["components"]["schemas"]
    return schema_errors(payload, components["PublicSnapshot"], components)


class SnapshotSchemaTest(fixtures.SnapshotPublicApiTestBase):
    def setUp(self):
        super().setUp()
        self.game.status = "1. Halbzeit"
        self.game.save()
        self.log("Touchdown", sequence=1, player=7)
        self.log("Turnover", sequence=2, cop=True)
        # A fixture without scores: null halves are part of the contract.
        fixtures.make_game(
            self.gameday, self.home, self.away, status=Gameinfo.STATUS_PUBLISHED
        )
        TeamNameHistory.objects.create(
            team=self.home,
            name="Alt",
            description="Alter Name",
            valid_until=date(2020, 1, 1),
        )
        self.create_standing()

    def create_standing(self):
        """A table with played teams and one that has no game yet."""
        league, season = self.gameday.league, self.gameday.season
        config = LeagueSeasonConfigFactory(league=league, season=season)
        config.leagues_for_league_points.add(league)
        LeagueRulesetTieBreak.objects.create(
            ruleset=config.ruleset,
            step=TieBreakStepFactory(key="win_quotient"),
            order=0,
        )
        membership = SeasonLeagueTeam.objects.create(season=season, league=league)
        membership.teams.add(self.home, self.away, TeamFactory(name="Idle"))
        fixtures.make_game(
            self.gameday,
            self.home,
            self.away,
            20,
            0,
            status=Gameinfo.STATUS_COMPLETED,
            standing="Gruppe 1",
        )

    def log(self, event, **kwargs):
        TeamLogFactory(
            gameinfo=self.game,
            team=self.home,
            event=event,
            half=1,
            author=self.gameday.author,
            **kwargs,
        )

    # query-assertion-exempt: compares payload shape; query counts are covered in test_snapshot.py
    def test_full_payload_matches_the_published_schema(self):
        payload = self.client.get(
            SNAPSHOT_URL, {"include": ",".join(INCLUDE_TOKENS)}
        ).json()

        assert snapshot_errors(payload) == []
        # Guard against a vacuous pass: every optional part is really there.
        games = payload["gamedays"][0]["games"]
        live_game = next(game for game in games if game["id"] == self.game.pk)
        assert live_game["live"]["ticks"]
        assert live_game["log"]["events"]
        assert payload["standings"][0]["rows"]
        assert payload["teams"][str(self.home.pk)]["former_names"]

    # query-assertion-exempt: compares payload shape; query counts are covered in test_snapshot.py
    def test_plain_payload_matches_the_published_schema(self):
        payload = self.client.get(SNAPSHOT_URL).json()

        assert payload["gamedays"]
        assert snapshot_errors(payload) == []

    # query-assertion-exempt: compares payload shape; query counts are covered in test_snapshot.py
    def test_the_check_notices_drift(self):
        payload = self.client.get(SNAPSHOT_URL).json()
        payload["surprise"] = 1
        del payload["etag"]
        payload["scope"]["count"] = None

        assert sorted(snapshot_errors(payload)) == [
            "$.etag: missing",
            "$.scope.count: unexpected null",
            "$.surprise: undocumented",
        ]

    # query-assertion-exempt: compares two constants, no database access
    def test_schema_lists_every_include_token(self):
        assert set(INCLUDE_TOKENS) == VALID_INCLUDES
