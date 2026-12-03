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
