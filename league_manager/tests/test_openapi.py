"""The schema preprocessing hook (Phase 8, C1)."""

from league_manager.openapi import exclude_third_party_endpoints


class _KnoxView:
    __module__ = "knox.views"


class _ProjectView:
    __module__ = "officials.api.views"


class _Callback:
    """Mirrors Django's ``as_view()`` result: a function with a ``cls``."""

    def __init__(self, cls):
        self.cls = cls

    def __call__(self):
        raise AssertionError("never called")


def _endpoint(callback):
    return ("/api/x/", r"^/api/x/$", "GET", callback)


def test_class_based_views_are_judged_by_their_class_module():
    knox = _endpoint(_Callback(_KnoxView))
    project = _endpoint(_Callback(_ProjectView))

    assert exclude_third_party_endpoints([knox, project]) == [project]


def test_function_views_are_judged_by_their_own_module():
    def project_view(request):
        raise AssertionError("never called")

    def third_party_view(request):
        raise AssertionError("never called")

    third_party_view.__module__ = "knox.views"
    project = _endpoint(project_view)
    third_party = _endpoint(third_party_view)

    assert exclude_third_party_endpoints([project, third_party]) == [project]


def test_operation_ids_are_deduplicated_with_a_path_suffix():
    from league_manager.openapi import dedupe_operation_ids

    result = {
        "paths": {
            "/api/league-table/{league}/": {
                "get": {"operationId": "league_table_retrieve"}
            },
            "/api/league-table/{league}/{season}/": {
                "parameters": [],
                "get": {"operationId": "league_table_retrieve"},
            },
            "/api/unique/": {"get": {"operationId": "unique_retrieve"}},
        }
    }

    dedupe_operation_ids(result=result)

    assert (
        result["paths"]["/api/league-table/{league}/"]["get"]["operationId"]
        == "league_table_retrieve"
    )
    assert (
        result["paths"]["/api/league-table/{league}/{season}/"]["get"]["operationId"]
        == "league_table_retrieve_api_league-table_league_season"
    )
    assert result["paths"]["/api/unique/"]["get"]["operationId"] == "unique_retrieve"


def test_operations_without_an_id_are_left_alone():
    from league_manager.openapi import dedupe_operation_ids

    result = {"paths": {"/api/x/": {"get": {}}}}

    assert dedupe_operation_ids(result=result) == result
