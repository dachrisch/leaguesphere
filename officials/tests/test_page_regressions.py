"""Officials pages found broken by playing real league workflows (#3391)."""

import datetime
import io

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.db import connection
from requests import ConnectionError as MoodleDown
from unittest.mock import patch

from gamedays.models import Gameday, GameOfficial, Gameresult
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.models import OfficialExternalGames, OfficialLicenseHistory
from officials.service.game_official_import import (
    ImportColumnError,
    parse_uploaded_file,
)
from officials.tests.setup_factories.db_setup_officials import DbSetupOfficials

YEAR = datetime.date.today().year


class OfficialPagesTest(TestCase):
    def setUp(self):
        pin_request_path_caches()
        self.gameday = DBSetup().g62_status_empty()
        self.gameday.status = Gameday.STATUS_PUBLISHED
        self.gameday.date = datetime.date(YEAR, 6, 1)
        self.gameday.save()
        self.team = DbSetupOfficials().create_officials_and_team()
        self.official = self.team.official_set.first()
        self.games = list(self.gameday.gameinfo_set.order_by("pk"))
        self.profile = f"/officials/profile/{self.official.pk}/gamelist/{YEAR}/"
        self.list_url = f"/officials/einsaetze/{YEAR}/"

    def _assign(self, games):
        for game in games:
            GameOfficial.objects.create(
                gameinfo=game, official=self.official, position="Referee"
            )

    def _count(self, url):
        self.client.get(url)
        pin_request_path_caches()
        with CaptureQueriesContext(connection) as queries:
            assert self.client.get(url).status_code == 200
        return len(queries)

    # query-assertion-exempt: a rendering check
    def test_profile_with_a_game_whose_teams_are_not_decided(self):
        Gameresult.objects.filter(gameinfo=self.games[0]).update(team=None)
        self._assign(self.games[:1])
        response = self.client.get(self.profile)
        assert response.status_code == 200
        assert "- vs -" in response.content.decode()

    # query-assertion-exempt: a visibility check
    def test_draft_gamedays_are_not_linked_until_they_are_published(self):
        self._assign(self.games[:1])
        link = f"/gamedays/gameday/{self.gameday.pk}/"
        Gameday.objects.get(pk=self.gameday.pk)
        self.gameday.status = Gameday.STATUS_DRAFT
        self.gameday.save()
        for url in (self.profile, self.list_url):
            assert link not in self.client.get(url).content.decode(), url
        self.gameday.status = Gameday.STATUS_PUBLISHED
        self.gameday.save()
        for url in (self.profile, self.list_url):
            assert link in self.client.get(url).content.decode(), url

    def test_profile_query_count_does_not_grow_with_the_games(self):
        self._assign(self.games[:1])
        one = self._count(self.profile)
        self._assign(self.games[1:6])
        with self.assertNumQueries(one):
            self.client.get(self.profile)

    def test_team_list_query_count_does_not_grow_with_the_officials(self):
        url = f"/officials/team/{self.team.pk}/list/{YEAR}/"
        officials = list(self.team.official_set.all())
        assert len(officials) > 1
        licence = OfficialLicenseHistory.objects.first().license
        OfficialLicenseHistory.objects.all().delete()

        def licensed(official):
            OfficialLicenseHistory.objects.create(
                official=official,
                license=licence,
                created_at=datetime.date(YEAR, 3, 1),
                result=90,
            )
            OfficialExternalGames.objects.create(
                official=official,
                number_games=3,
                date=datetime.date(YEAR, 4, 1),
                position="Referee",
                comment="",
                notification_date=datetime.date(YEAR, 4, 2),
                reporter_name="Test Reporter",
                association=self.gameday_association,
                halftime_duration=20,
                has_clockcontrol=True,
            )

        licensed(officials[0])
        one = self._count(url)
        for official in officials[1:]:
            licensed(official)
        pin_request_path_caches()
        with self.assertNumQueries(one):
            self.client.get(url)

    def test_team_list_query_count_does_not_grow_with_officiated_games_when_signed_in(
        self,
    ):
        # A signed-in user sees the officiated-games section, so the page must
        # not run one (pandas-heavy) query per officiated gameday on load.
        self.client.force_login(User.objects.create_user("fan", password="pw"))
        url = f"/officials/team/{self.team.pk}/list/{YEAR}/"

        def officiate(gameday):
            game = gameday.gameinfo_set.first()
            game.officials = self.team
            game.save()

        # One gameday where the team officiates.
        officiate(DBSetup().g62_status_empty())
        one = self._count(url)

        # Two more gamedays where the team officiates - the count must stay flat.
        officiate(DBSetup().g62_status_empty())
        officiate(DBSetup().g62_status_empty())
        pin_request_path_caches()
        with self.assertNumQueries(one):
            self.client.get(url)

    @property
    def gameday_association(self):
        from gamedays.models import Association

        return Association.objects.first() or Association.objects.create(
            abbr="TST", name="Test"
        )


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt("a refusal; no page's query count")
def test_the_moodle_report_without_moodle_is_a_message(client):
    client.force_login(User.objects.create_superuser("staff"))
    with override_settings(MOODLE_URL=None):
        assert client.get("/officials/moodle-report/?ids=").status_code == 302
        assert "moodle-report" not in client.get("/home/").content.decode()
    with patch(
        "officials.service.moodle.moodle_api.requests.get", side_effect=MoodleDown
    ):
        assert client.get("/officials/moodle-report/?ids=1").status_code == 302


@pytest.mark.parametrize(
    "name, content",
    [
        ("a.xlsx", b"PK\x03\x04 damaged"),
        ("a.xlsx", b"not a workbook"),
        ("a.xls", b"not a workbook"),
        ("a.csv", b""),
        ("a.csv", b'a,b\n"open'),
    ],
)
def test_an_unreadable_file_is_the_forms_error(name, content):
    with pytest.raises(ImportColumnError):
        parse_uploaded_file(SimpleUploadedFile(name, content))


def test_a_csv_from_german_excel_is_read():
    content = io.BytesIO("Name,Position\nJörg,Referee\n".encode("cp1252"))
    content.name = "export.csv"
    assert parse_uploaded_file(content)["Name"].tolist() == ["Jörg"]
