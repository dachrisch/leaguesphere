"""The roster import preview page and apply POST (plan Phase 10)."""

from http import HTTPStatus
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from gamedays.models import Person
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.constants import ROSTER_IMPORT, ROSTER_LIST_FOR_SEASON
from roster.models import Player, PlayerHistoryEntry, Playerlist
from roster.service.import_service import ImportRow
from roster.tests.setup_factories.factories_roster import PlayerlistFactory


class FakeAdapter:
    def __init__(self, rows):
        self.rows = list(rows)

    def fetch_rows(self, team, season):
        return list(self.rows)


class TransferImportViewTests(TestCase):
    def setUp(self):
        pin_request_path_caches()
        self.team = TeamFactory(name="Import View Team", description="Import View Team")
        self.season = SeasonFactory(name="Import View Season")
        league = LeagueFactory(name="Import View League")
        SeasonLeagueTeamFactory(season=self.season, league=league, teams=[self.team])
        self.staff = DBSetup().create_new_user("import-view-staff", is_staff=True)
        self.existing = PlayerlistFactory(
            team=self.team, jersey_number=1, season=self.season
        )
        self.rows = [
            ImportRow(
                first_name="Old",
                last_name="Existing",
                pass_number=str(self.existing.player.pass_number),
                year_of_birth=1999,
                sex=Person.MALE,
                jersey_number=2,
            ),
            ImportRow(
                first_name="Anna",
                last_name="Albers",
                pass_number="901",
                year_of_birth=2000,
                sex=Person.FEMALE,
                jersey_number=3,
            ),
            ImportRow(
                first_name="Berta",
                last_name="Bauer",
                pass_number="902",
                year_of_birth=2001,
                sex=Person.FEMALE,
                jersey_number=4,
            ),
            ImportRow(
                first_name="Cara",
                last_name="Claus",
                pass_number="903",
                year_of_birth=2002,
                sex=Person.FEMALE,
                jersey_number=5,
            ),
        ]
        self.url = reverse(
            ROSTER_IMPORT,
            kwargs={"pk": self.team.pk, "season_id": self.season.pk},
        )

    # query-assertion-exempt: renders the stub message, not a query budget
    def test_get_without_adapter_shows_the_friendly_stub(self):
        self.client.force_login(self.staff)
        with mock.patch("roster.import_views.get_import_adapter", return_value=None):
            response = self.client.get(self.url)
        assert response.status_code == HTTPStatus.OK
        body = response.content.decode()
        assert "Spieler importieren" in body
        assert "Import noch nicht verfügbar" in body
        assert 'name="selected"' not in body

    # query-assertion-exempt: renders the preview markers, not a query budget
    def test_get_preview_marks_existing_and_new_rows(self):
        self.client.force_login(self.staff)
        with mock.patch(
            "roster.import_views.get_import_adapter",
            return_value=FakeAdapter(self.rows),
        ):
            response = self.client.get(self.url)
        assert response.status_code == HTTPStatus.OK
        body = response.content.decode()
        assert "Bereits vorhanden" in body
        assert 'value="901"' in body
        assert 'value="902"' in body
        assert 'value="903"' in body
        assert 'value="%s"' % self.existing.player.pass_number not in body

    # query-assertion-exempt: asserts the selected rows imported and history, not a budget
    def test_post_imports_selected_rows_and_redirects(self):
        self.client.force_login(self.staff)
        with mock.patch(
            "roster.import_views.get_import_adapter",
            return_value=FakeAdapter(self.rows),
        ):
            response = self.client.post(self.url, {"selected": ["901", "902", "903"]})
        assert response.status_code == HTTPStatus.FOUND
        assert response.url == reverse(
            ROSTER_LIST_FOR_SEASON,
            kwargs={"pk": self.team.pk, "season_id": self.season.pk},
        )
        assert Player.objects.filter(pass_number__in=["901", "902", "903"]).count() == 3
        assert PlayerHistoryEntry.objects.filter(action="imported").count() == 3

    # query-assertion-exempt: renders the empty-selection warning, not a budget
    def test_post_without_a_selection_keeps_the_preview(self):
        self.client.force_login(self.staff)
        with mock.patch(
            "roster.import_views.get_import_adapter",
            return_value=FakeAdapter(self.rows),
        ):
            response = self.client.post(self.url, {})
        assert response.status_code == HTTPStatus.OK
        body = response.content.decode()
        assert "mindestens einen" in body
        assert Player.objects.filter(pass_number="901").count() == 0

    # query-assertion-exempt: renders the stub message, not a query budget
    def test_post_without_adapter_shows_the_friendly_stub(self):
        self.client.force_login(self.staff)
        with mock.patch("roster.import_views.get_import_adapter", return_value=None):
            response = self.client.post(self.url, {"selected": ["901"]})
        assert response.status_code == HTTPStatus.OK
        body = response.content.decode()
        assert "Import noch nicht verfügbar" in body

    # query-assertion-exempt: asserts the permission refusal, not a budget
    def test_an_outsider_is_forbidden(self):
        outsider = DBSetup().create_new_user("import-view-outsider", is_staff=False)
        self.client.force_login(outsider)
        with mock.patch(
            "roster.import_views.get_import_adapter",
            return_value=FakeAdapter(self.rows),
        ):
            response = self.client.get(self.url)
        assert response.status_code == HTTPStatus.FORBIDDEN

    # query-assertion-exempt: asserts the team-manager permission, not a budget
    def test_the_team_manager_may_open_the_import(self):
        manager = DBSetup().create_new_user(self.team.name, is_staff=False)
        self.client.force_login(manager)
        with mock.patch(
            "roster.import_views.get_import_adapter",
            return_value=FakeAdapter(self.rows),
        ):
            response = self.client.get(self.url)
        assert response.status_code == HTTPStatus.OK

    # query-assertion-exempt: renders the roster import link, not a query budget
    def test_the_roster_page_links_to_the_import(self):
        self.client.force_login(self.staff)
        response = self.client.get(
            reverse(
                ROSTER_LIST_FOR_SEASON,
                kwargs={"pk": self.team.pk, "season_id": self.season.pk},
            )
        )
        assert response.status_code == HTTPStatus.OK
        body = response.content.decode()
        assert "Spieler importieren" in body
        assert self.url in body
