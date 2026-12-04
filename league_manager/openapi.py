"""drf-spectacular hooks for the committed OpenAPI document.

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


def dedupe_operation_ids(result, **kwargs):
    """Make every operationId unique before drf-spectacular checks collisions.

    ``LeagueTableAPIView`` and ``PasscheckGamesAPIView`` are each mounted at two
    paths, so the derived operationId repeats. drf-spectacular would rename the
    duplicates itself while printing a warning; renaming them here keeps the
    committed document deterministic and the schema check at zero warnings.
    """
    seen: set[str] = set()
    for path in sorted(result["paths"]):
        for method, operation in result["paths"][path].items():
            if method == "parameters":
                continue
            operation_id = operation.get("operationId")
            if not operation_id:
                continue
            if operation_id in seen:
                operation["operationId"] = f"{operation_id}_{_path_slug(path)}"
            else:
                seen.add(operation_id)
    return result


def _path_slug(path: str) -> str:
    """A stable identifier fragment for a path (``{season}`` loses its braces)."""
    return path.strip("/").replace("/", "_").replace("{", "").replace("}", "")
