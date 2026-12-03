"""drf-spectacular preprocessing hooks for the committed OpenAPI document.

The committed contract is LeagueSphere's own API. A third-party package's
views (knox login/logout) cannot describe their request/response in a way this
repository can fix, so they are left out instead of generating warnings that
nobody can act on. ``SPECTACULAR_SETTINGS['PREPROCESSING_HOOKS']`` points here.
"""

from __future__ import annotations

#: Top-level packages whose views are documented by their own project.
_THIRD_PARTY_PACKAGES = frozenset({"knox", "drf_spectacular"})


def exclude_third_party_endpoints(endpoints, **kwargs):
    """Drop endpoints whose callback is defined by a third-party package."""
    return [endpoint for endpoint in endpoints if not _is_third_party(endpoint[3])]


def _is_third_party(callback) -> bool:
    view = getattr(callback, "cls", None) or callback
    module = getattr(view, "__module__", "") or ""
    return module.split(".")[0] in _THIRD_PARTY_PACKAGES
