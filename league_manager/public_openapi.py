"""The public OpenAPI document served at /openapi.json.

It describes /api/snapshot/ only and is generated from the live view, so there
is no second file to keep in sync. The document of every internal endpoint
stays staff-only at /api/schema/.
"""

from functools import lru_cache

from django.urls import path
from django.utils import translation
from drf_spectacular.generators import SchemaGenerator

from gamedays.api.snapshot import SCHEMA_VERSION, SnapshotAPIView

PUBLIC_SERVER = "https://leaguesphere.app"


@lru_cache(maxsize=1)
def public_openapi_document() -> dict:
    """Build the document once per process; it only changes with a deploy."""
    patterns = [path("api/snapshot/", SnapshotAPIView.as_view())]
    # The first caller's language must not end up in the cached document.
    with translation.override("en"):
        document = SchemaGenerator(patterns=patterns).get_schema(public=True)
    document["info"] = {
        "title": "LeagueSphere Public API",
        "version": f"{SCHEMA_VERSION}.0.0",
        "description": (
            "Flag-football gamedays, results, teams and standings. "
            "/api/snapshot/ is LeagueSphere's only public API; every other "
            "/api/ path is internal and may change without notice. "
            f"Guide: {PUBLIC_SERVER}/llms-dynamic.txt"
        ),
    }
    document["servers"] = [{"url": PUBLIC_SERVER}]
    # Anonymous only: do not advertise the login schemes of internal routes.
    document["components"].pop("securitySchemes", None)
    document["paths"]["/api/snapshot/"]["get"]["security"] = []
    return document
