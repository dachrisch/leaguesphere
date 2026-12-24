"""/openapi.json: the public, snapshot-only OpenAPI document."""

import json

from django.test import SimpleTestCase

from league_manager.constants import DATA_LICENSE_CREDIT, DATA_LICENSE_URL
from league_manager.middleware.maintenance import MaintenanceModeMiddleware
from league_manager.public_openapi import public_openapi_document


class PublicOpenApiTest(SimpleTestCase):
    """SimpleTestCase forbids queries: the document must not need a database."""

    def setUp(self):
        public_openapi_document.cache_clear()
        self.addCleanup(public_openapi_document.cache_clear)

    def get(self, **headers):
        return self.client.get("/openapi.json", **headers)

    def test_describes_only_the_snapshot(self):
        response = self.get()

        assert response.status_code == 200
        assert response["Content-Type"] == "application/json"
        document = response.json()
        assert document["openapi"].startswith("3.")
        assert list(document["paths"]) == ["/api/snapshot/"]
        assert list(document["paths"]["/api/snapshot/"]) == ["get"]

    def test_is_anonymous_and_names_the_public_server(self):
        document = self.get().json()

        assert document["paths"]["/api/snapshot/"]["get"]["security"] == []
        assert "securitySchemes" not in document["components"]
        assert document["servers"] == [{"url": "https://leaguesphere.app"}]

    def test_exposes_no_internal_component(self):
        schemas = self.get().json()["components"]["schemas"]

        internal = [
            name
            for name in schemas
            if not name.startswith("PublicSnapshot") and not name.endswith("Enum")
        ]
        assert internal == []

    def test_documents_every_snapshot_parameter(self):
        operation = self.get().json()["paths"]["/api/snapshot/"]["get"]

        query = {p["name"] for p in operation["parameters"] if p["in"] == "query"}
        assert query == {
            "team",
            "league",
            "season",
            "year",
            "date_from",
            "date_to",
            "status",
            "include",
        }

    def test_document_does_not_depend_on_the_first_callers_language(self):
        german = self.get(HTTP_ACCEPT_LANGUAGE="de").content
        public_openapi_document.cache_clear()
        english = self.get(HTTP_ACCEPT_LANGUAGE="en").content

        assert json.loads(german) == json.loads(english)

    # query-assertion-exempt: SimpleTestCase already fails on any query
    def test_is_readable_cross_origin_and_read_only(self):
        response = self.get(HTTP_ORIGIN="https://club.example.org")

        assert response["Access-Control-Allow-Origin"] == "*"
        assert self.client.post("/openapi.json").status_code == 405

    def test_stays_reachable_during_maintenance(self):
        assert MaintenanceModeMiddleware._is_exempt("/openapi.json")

    # query-assertion-exempt: SimpleTestCase already fails on any query
    def test_agent_files_link_the_schema(self):
        for path in (
            "/llms.txt",
            "/llms-full.txt",
            "/llms-dynamic.txt",
            "/agents.md",
            "/robots.txt",
            "/facts.json",
            "/.well-known/agent-card.json",
        ):
            with self.subTest(path=path):
                self.assertContains(self.client.get(path), "/openapi.json")


class DataLicenseTest(SimpleTestCase):
    # query-assertion-exempt: SimpleTestCase already fails on any query
    def test_license_text_names_terms_and_exceptions(self):
        response = self.client.get("/data-license.txt")

        assert response["Content-Type"] == "text/plain; charset=utf-8"
        for expected in (
            DATA_LICENSE_URL,
            DATA_LICENSE_CREDIT,
            "CC-BY-NC-4.0",
            "logos",
            "personal data",
            "AGPL-3.0-or-later",
        ):
            with self.subTest(expected=expected):
                self.assertContains(response, expected)

    # query-assertion-exempt: SimpleTestCase already fails on any query
    def test_machine_readable_files_carry_the_license(self):
        license_info = self.client.get("/openapi.json").json()["info"]["license"]
        facts = self.client.get("/facts.json").json()["dataLicense"]

        assert license_info == {"name": "CC-BY-NC-4.0", "url": DATA_LICENSE_URL}
        assert facts["url"] == DATA_LICENSE_URL
        assert facts["details"] == "/data-license.txt"

    # query-assertion-exempt: SimpleTestCase already fails on any query
    def test_agent_files_link_the_license(self):
        for path in (
            "/llms.txt",
            "/llms-full.txt",
            "/llms-dynamic.txt",
            "/agents.md",
            "/robots.txt",
        ):
            with self.subTest(path=path):
                self.assertContains(self.client.get(path), "/data-license.txt")

    def test_stays_reachable_during_maintenance(self):
        assert MaintenanceModeMiddleware._is_exempt("/data-license.txt")
