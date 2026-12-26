"""Characterization of the DRF payload contract (Phase 8, C1).

The committed OpenAPI schema must describe exactly the fields the API serves
today. These assertions pin the field names of the serializers the schema
covers *before* drf-spectacular and its hints are added, so a schema hint
cannot silently rename, add or drop a field of a real response.

They are intentionally DB-free: the contract is the declared field set, and
the existing endpoint tests keep pinning the values.
"""

import pytest

from gamedays.api.serializers import (
    GamedayInfoSerializer,
    GamedayListSerializer,
    GamedaySerializer,
    GameFinalizer,
    GameinfoSerializer,
    GameLogSerializer,
    GameOfficialSerializer,
    GameSetupSerializer,
    LeagueSerializer,
    SeasonSerializer,
    TeamSerializer,
)
from liveticker.api.serializers import LivetickerSerializer, TeamlogSerializer


@pytest.mark.parametrize(
    ("serializer", "expected"),
    [
        (SeasonSerializer, ["id", "name"]),
        (LeagueSerializer, ["id", "name", "slug", "season_ids"]),
        (
            TeamSerializer,
            [
                "id",
                "name",
                "description",
                "logo",
                "club",
                "club_name",
                "category",
                "category_label",
                "fan_name",
                "former_names",
            ],
        ),
        (
            GamedaySerializer,
            [
                "id",
                "resource_urls",
                "league_display",
                "name",
                "date",
                "start",
                "format",
                "address",
                "application_opens_at",
                "application_closes_at",
                "allow_teams_to_apply_override",
                "status",
                "published_at",
                "updated_at",
                "season",
                "league",
                "author",
                "venue",
            ],
        ),
        (
            GamedayListSerializer,
            [
                "id",
                "name",
                "season",
                "season_display",
                "league",
                "league_display",
                "date",
                "start",
                "format",
                "author",
                "address",
                "status",
                "has_designer_state",
            ],
        ),
        (GamedayInfoSerializer, ["id", "name"]),
        (GameOfficialSerializer, ["id", "name", "position", "official"]),
        (
            GameinfoSerializer,
            [
                "status",
                "gameStarted",
                "gameHalftime",
                "gameFinished",
                "halftime_score",
                "final_score",
            ],
        ),
        (
            GameSetupSerializer,
            [
                "ctResult",
                "direction",
                "fhPossession",
                "qbHome",
                "qbAway",
                "device_id",
            ],
        ),
        (
            GameFinalizer,
            ["homeCaptain", "awayCaptain", "hasFinalScoreChanged", "note"],
        ),
        (
            GameLogSerializer,
            ["gameId", "isFirstHalf", "inPossession", "events", "home", "away"],
        ),
    ],
)
def test_gamedays_serializer_fields_are_pinned(serializer, expected):
    assert list(serializer().fields) == expected


def test_liveticker_serializer_fields_are_pinned():
    assert list(LivetickerSerializer().fields) == [
        "gameId",
        "status",
        "standing",
        "stage",
        "field",
        "league",
        "gameday",
        "time",
        "scheduled_at",
        "tick_count",
        "home",
        "away",
        "ticks",
    ]


def test_liveticker_teamlog_serializer_fields_are_pinned():
    assert list(TeamlogSerializer(home_team="Wall").fields) == [
        "text",
        "type",
        "team",
        "time",
        "value",
    ]
