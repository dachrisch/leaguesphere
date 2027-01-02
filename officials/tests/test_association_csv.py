import csv
from datetime import date
from io import StringIO
from unittest.mock import patch

from django.urls import reverse

from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.models import Official
from officials.service.moodle.moodle_service import MoodleService
from officials.tests.test_association_course_column import (
    AssociationListFixture,
    sign_up,
)
from officials.urls import OFFICIALS_ASSOCIATION_CSV

HEADER = [
    "Lizenznummer",
    "Team",
    "Name",
    "Lizenzstufe",
    "Möchte pfeifen?",
    "Gültig bis",
    "E-Mail",
    "Lizenzlehrgang",
]


class AssociationCsvTest(AssociationListFixture):
    def setUp(self):
        super().setUp()
        self.csv_url = reverse(
            "association-officials-csv", kwargs={"slug": self.association.slug}
        )

    def rows(self, response):
        text = response.content.decode("utf-8")
        assert text.startswith("﻿")
        return list(csv.reader(StringIO(text[1:]), delimiter=";"))

    def download(self):
        pin_request_path_caches()
        response = self.client.get(self.csv_url)
        assert response.status_code == 200
        return response

    def test_staff_downloads_the_list(self):
        day = date(date.today().year + 1, 1, 17)
        sign_up("5", 1, "F2 Nord", day)
        sign_up("5", 2, "F1 Süd", day, level="F1")
        franzi = Official.objects.get(external_id="5")
        self.login()
        with patch.object(
            MoodleService,
            "get_user_emails_by_external_ids",
            return_value={"5": "franzi@example.com"},
        ):
            with self.assertNumQueries(9):
                response = self.download()

        rows = self.rows(response)
        assert rows[0] == HEADER
        assert len(rows) == 3
        row = next(r for r in rows[1:] if r[0] == str(franzi.pk))
        assert row[2] == "Franzi Fedora"
        assert row[4] == "Ja"
        assert row[6] == "franzi@example.com"
        assert row[7] == (
            f"F1 – F1 Süd – 17.01.{day.year}, F2 – F2 Nord – 17.01.{day.year}"
        )
        assert f"offizielle-ABBR-{date.today().year}.csv" in (
            response["Content-Disposition"]
        )

    def test_association_account_downloads_it(self):
        sign_up("5", 1, "F2 Nord", date.today())
        self.login("ABBR", is_staff=False)
        with patch.object(
            MoodleService,
            "get_user_emails_by_external_ids",
            return_value={"5": "franzi@example.com"},
        ):
            with self.assertNumQueries(9):
                response = self.download()
        rows = self.rows(response)
        assert rows[0] == HEADER
        row = next(r for r in rows[1:] if r[2] == "Franzi Fedora")
        assert row[6] == "franzi@example.com"
        assert "F2 Nord" in row[7]

    def test_an_unknown_association_is_not_found(self):
        self.login()
        pin_request_path_caches()
        for abbr in ("NOPE", "A%0d%0aB"):
            url = reverse(OFFICIALS_ASSOCIATION_CSV, kwargs={"abbr": abbr})
            with self.assertNumQueries(4):
                assert self.client.get(url).status_code == 404, abbr

    def test_anonymous_is_sent_to_the_login(self):
        pin_request_path_caches()
        with self.assertNumQueries(2):
            response = self.client.get(self.csv_url)
        assert response.status_code == 302
        assert "login" in response.url

    def test_other_accounts_are_refused(self):
        self.login("OTHER", is_staff=False)
        pin_request_path_caches()
        with self.assertNumQueries(6):
            response = self.client.get(self.csv_url)
        assert response.status_code == 403

    def test_formulas_are_neutralised(self):
        self.login()
        for start in ("=", "+", "-", "@", "\t", "\r", "\n"):
            with self.subTest(start=repr(start)):
                Official.objects.filter(external_id="5").update(
                    first_name=f"{start}HYPERLINK(1)", last_name="x"
                )
                with self.assertNumQueries(9):
                    response = self.download()
                rows = self.rows(response)
                names = [row[2] for row in rows[1:]]
                assert f"'{start}HYPERLINK(1) x" in names
                assert not any(
                    cell.startswith(("=", "+", "-", "@", "\t", "\r", "\n"))
                    for row in rows
                    for cell in row
                )

    def test_query_count_does_not_grow_with_officials(self):
        self.login()
        self.download()
        with self.assertNumQueries(9):
            self.download()
        self.add_officials(8)
        with self.assertNumQueries(9):
            response = self.download()
        assert len(self.rows(response)) == 11

    def test_page_links_the_download_only_for_those_who_may(self):
        with self.assertNumQueries(6):
            assert self.csv_url not in self.get()
        self.login()
        with self.assertNumQueries(11):
            assert self.csv_url in self.get()
