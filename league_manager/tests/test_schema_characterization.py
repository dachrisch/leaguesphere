"""Characterization of the committed OpenAPI document (Phase 8, C1b).

C1b added schema hints to the view modules the N4 split created. These tests
pin the two things that makes true: the generator emits no warnings/errors,
and every hinted endpoint is in the document with the response shape it
serves.
"""

from __future__ import annotations

import pytest
from drf_spectacular.drainage import GENERATOR_STATS
from drf_spectacular.generators import SchemaGenerator

#: The endpoints BE2/BE3 moved into the modules C1b hints.
NEW_PATHS = {
    "/api/designer/config/": {"get"},
    "/api/designer/gamedays/{gameday_id}/league-teams/": {"get"},
    "/api/designer/gamedays/{gameday_id}/swiss/generate-round/": {"post"},
    "/api/designer/gamedays/{gameday_id}/swiss/reset/": {"post"},
    "/api/designer/gamedays/{gameday_id}/swiss/round-times/": {"post"},
    "/api/designer/gamedays/{gameday_id}/swiss/setup/": {"post"},
    "/api/designer/gamedays/{gameday_id}/swiss/standings/": {"get"},
    "/api/designer/teams/": {"post"},
    "/api/designer/teams/bulk/": {"post"},
    "/api/game/{id}/officials": {"get", "patch", "put"},
    "/api/gameday/{id}/auto-assign-officials/": {"post"},
    "/api/gameday/{id}/publish/": {"post"},
    "/api/gamedays/{gameday_pk}/games/": {"get"},
    "/api/gamedays/{gameday_pk}/games/{game_pk}/results/": {"post"},
}


@pytest.fixture(scope="module")
def schema():
    GENERATOR_STATS.reset()
    document = SchemaGenerator().get_schema(public=True)
    return document


def test_the_schema_generates_without_warnings_or_errors():
    GENERATOR_STATS.reset()
    SchemaGenerator().get_schema(public=True)

    assert sum(GENERATOR_STATS._warn_cache.values()) == 0, GENERATOR_STATS._warn_cache
    assert sum(GENERATOR_STATS._error_cache.values()) == 0, GENERATOR_STATS._error_cache


def test_every_split_view_endpoint_is_documented(schema):
    for path, methods in NEW_PATHS.items():
        assert path in schema["paths"], path
        assert methods <= set(schema["paths"][path]), path


def test_publish_is_documented_as_a_gameday_response(schema):
    operation = schema["paths"]["/api/gameday/{id}/publish/"]["post"]

    assert operation["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/Gameday"
    }


def test_the_games_list_is_a_list_response(schema):
    content = schema["paths"]["/api/gamedays/{gameday_pk}/games/"]["get"]["responses"][
        "200"
    ]["content"]["application/json"]["schema"]

    assert content["type"] == "array"
    assert content["items"] == {"$ref": "#/components/schemas/GameInfoList"}


def test_operation_ids_are_unique(schema):
    operation_ids = [
        operation["operationId"]
        for methods in schema["paths"].values()
        for method, operation in methods.items()
        if method != "parameters"
    ]

    assert len(operation_ids) == len(set(operation_ids))
