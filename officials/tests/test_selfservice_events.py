from datetime import date
from unittest.mock import patch

from django.test import Client, TestCase
from django.urls import reverse
from requests import RequestException

from gamedays.models import Association, GameOfficial
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameOfficialFactory,
    TeamFactory,
)
from officials.constants import MOODLE_LOGGED_IN_USER
from officials.models import OfficialExternalGames, OfficialSelfServiceEvent
from officials.selfservice.events import record_event
from officials.service.moodle.moodle_api import MoodleApiException
from officials.service.moodle.moodle_service import MoodleService
from officials.tests.setup_factories.db_setup_officials import DbSetupOfficials
from officials.tests.setup_factories.factories_officials import OfficialFactory

SEASON = date.today().year
CLAIM_URL = "view-officials-selfservice-claim"
ADD_URL = "view-officials-selfservice-add-assignment"
UNASSIGN_URL = "view-officials-selfservice-unassign"
DFFL_DELETE_URL = "view-officials-selfservice-dffl-delete"
EXTERNAL_EDIT_URL = "view-officials-selfservice-external-edit"
EXTERNAL_DELETE_URL = "view-officials-selfservice-external-delete"
MULTI_ADD_URL = "view-officials-selfservice-external-multi-add"
LOGIN_URL = "view-officials-moodle-login"


def _staff_user():
    return DBSetup().create_new_user("events-staff", is_staff=True)


class SelfServiceEventTestBase(TestCase):
    def setUp(self):
        self.team = TeamFactory(name="Events Team")
        self.official = OfficialFactory(
            first_name="Max", last_name="Mustermann", team=self.team
        )
        self.other = OfficialFactory(
            first_name="Erika", last_name="Musterfrau", team=self.team
        )
        self.gameday = GamedayFactory(date=date.today(), name="Event Spieltag")
        self.gameinfo = GameinfoFactory(gameday=self.gameday)
        self.client = Client()

    def login_moodle(self, official=None, client=None):
        client = client or self.client
        session = client.session
        session[MOODLE_LOGGED_IN_USER] = (official or self.official).pk
        session.save()
        return client

    def row(self, official=None, name="Max Mustermann", position="Referee"):
        return GameOfficialFactory(
            gameinfo=self.gameinfo,
            official=official,
            name=name,
            position=position,
        )

    def external_entry(self, official=None, association_abbr="AFCVHH"):
        DbSetupOfficials.create_production_associations()
        association = Association.objects.get(abbr=association_abbr)
        return OfficialExternalGames.objects.create(
            official=official or self.official,
            number_games=2,
            date=date.today().isoformat(),
            notification_date=date.today().isoformat(),
            position="Referee",
            association=association,
            halftime_duration=20,
            has_clockcontrol=True,
            is_international=False,
            reporter_name="Melder",
            comment="",
        )


class TestEventModelAndHelper(SelfServiceEventTestBase):
    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_record_event_stores_authoritative_fields(self):
        actor = _staff_user()
        event = record_event(
            official=self.official,
            actor_user=actor,
            role="on_behalf",
            action="claim",
            outcome="success",
            season_id=self.gameday.season_id,
            league_id=self.gameday.league_id,
            metadata={"row_kind": "unassigned", "rows": 2},
        )

        event.refresh_from_db()
        assert event.official == self.official
        assert event.actor_user == actor
        assert event.role == "on_behalf"
        assert event.action == "claim"
        assert event.outcome == "success"
        assert event.season_id == self.gameday.season_id
        assert event.league_id == self.gameday.league_id
        assert event.metadata == {"row_kind": "unassigned", "rows": 2}
        assert event.reason == ""

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_record_event_drops_unknown_or_unbounded_metadata_keys(self):
        event = record_event(
            official=self.official,
            role="self",
            action="claim",
            outcome="blocked",
            reason="name_mismatch",
            metadata={
                "row_kind": "mapped",
                "rows": 3,
                "typed_name": "Max Mustermann",
                "comment": "private",
                "nested": {"password": "secret"},
            },
        )

        assert event.metadata == {"row_kind": "mapped", "rows": 3}

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_record_event_bounds_metadata_types_and_values(self):
        event = record_event(
            official=self.official,
            role="self",
            action="external_add",
            outcome="success",
            metadata={"row_kind": "other", "rows": True},
        )
        assert event.metadata == {}

        event = record_event(
            official=self.official,
            role="self",
            action="external_add",
            outcome="success",
            metadata={"rows": 1001},
        )
        assert event.metadata == {}

        event = record_event(
            official=self.official,
            role="self",
            action="external_add",
            outcome="success",
            metadata="not-a-dict",
        )
        assert event.metadata == {}

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_row_game_scope_returns_nulls_for_a_missing_row(self):
        from types import SimpleNamespace

        from officials.selfservice.events import row_game_scope

        assert row_game_scope(SimpleNamespace(gameinfo_id=999999)) == (None, None)

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_record_event_is_best_effort_and_never_raises(self):
        with patch.object(
            OfficialSelfServiceEvent.objects,
            "create",
            side_effect=RuntimeError("analytics down"),
        ):
            record_event(
                official=self.official,
                role="self",
                action="login",
                outcome="success",
            )

        assert not OfficialSelfServiceEvent.objects.exists()


class TestLoginCapture(SelfServiceEventTestBase):
    @patch.object(MoodleService, "login")
    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_successful_moodle_login_records_one_success(self, login_mock):
        login_mock.return_value = self.official.pk

        response = self.client.post(
            reverse(LOGIN_URL),
            {"username": "valid user", "password": "secret password"},
        )

        assert response.status_code == 302
        event = OfficialSelfServiceEvent.objects.get()
        assert event.official == self.official
        assert event.role == "self"
        assert event.action == "login"
        assert event.outcome == "success"
        assert event.metadata == {}
        assert "secret password" not in str(event.metadata)
        assert "valid user" not in str(event.metadata)

    @patch.object(MoodleService, "login")
    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_failed_moodle_login_records_bounded_reason_without_credentials(
        self, login_mock
    ):
        login_mock.side_effect = MoodleApiException("Invalid login")

        response = self.client.post(
            reverse(LOGIN_URL),
            {"username": "someone", "password": "secret password"},
        )

        assert response.status_code == 200
        event = OfficialSelfServiceEvent.objects.get()
        assert event.official is None
        assert event.action == "login"
        assert event.outcome == "blocked"
        assert event.reason == "invalid_credentials"
        assert "secret password" not in str(event.metadata)
        assert "someone" not in str(event.metadata)

    @patch.object(MoodleService, "login")
    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_login_without_official_records_no_official_reason(self, login_mock):
        login_mock.side_effect = self.official.__class__.DoesNotExist

        self.client.post(
            reverse(LOGIN_URL),
            {"username": "valid", "password": "secret password"},
        )

        event = OfficialSelfServiceEvent.objects.get()
        assert event.official is None
        assert event.reason == "no_official"

    @patch.object(MoodleService, "login")
    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_unreachable_moodle_records_unavailable_reason(self, login_mock):
        login_mock.side_effect = RequestException("offline")

        self.client.post(
            reverse(LOGIN_URL),
            {"username": "valid", "password": "secret password"},
        )

        event = OfficialSelfServiceEvent.objects.get()
        assert event.official is None
        assert event.reason == "moodle_unavailable"


class TestClaimCapture(SelfServiceEventTestBase):
    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_claiming_unassigned_row_records_unassigned_success(self):
        row = self.row()
        self.login_moodle()

        self.client.post(reverse(CLAIM_URL, kwargs={"pk": row.pk}))

        event = OfficialSelfServiceEvent.objects.get()
        assert event.official == self.official
        assert event.role == "self"
        assert event.action == "claim"
        assert event.outcome == "success"
        assert event.metadata == {"row_kind": "unassigned"}
        assert event.season_id == self.gameday.season_id
        assert event.league_id == self.gameday.league_id

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_taking_over_mapped_row_records_mapped_success(self):
        row = self.row(official=self.other, name="Max Mustermann")
        self.login_moodle()

        self.client.post(reverse(CLAIM_URL, kwargs={"pk": row.pk}))

        event = OfficialSelfServiceEvent.objects.get()
        assert event.outcome == "success"
        assert event.metadata == {"row_kind": "mapped"}

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_name_mismatch_records_blocked_reason(self):
        row = self.row(name="Someone Else")
        self.login_moodle()

        self.client.post(reverse(CLAIM_URL, kwargs={"pk": row.pk}))

        row.refresh_from_db()
        assert row.official is None
        event = OfficialSelfServiceEvent.objects.get()
        assert event.official == self.official
        assert event.outcome == "blocked"
        assert event.reason == "name_mismatch"
        assert event.metadata == {"row_kind": "unassigned"}

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_lost_conditional_claim_records_row_changed(self):
        row = self.row()
        self.login_moodle()
        real_get = __import__(
            "officials.selfservice", fromlist=["get_object_or_404"]
        ).get_object_or_404

        def claim_between_select_and_update(model, pk):
            loaded = real_get(model, pk=pk)
            GameOfficial.objects.filter(pk=loaded.pk, official__isnull=True).update(
                official=self.other
            )
            return loaded

        with patch(
            "officials.selfservice.get_object_or_404",
            side_effect=claim_between_select_and_update,
        ):
            self.client.post(reverse(CLAIM_URL, kwargs={"pk": row.pk}))

        event = OfficialSelfServiceEvent.objects.get()
        assert event.outcome == "blocked"
        assert event.reason == "row_changed"

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_staff_claim_for_another_official_records_on_behalf(self):
        row = self.row()
        staff = _staff_user()
        client = Client()
        client.force_login(staff)

        client.post(
            reverse(CLAIM_URL, kwargs={"pk": row.pk}),
            {"official_id": str(self.other.pk)},
        )

        event = OfficialSelfServiceEvent.objects.get()
        assert event.official == self.other
        assert event.actor_user == staff
        assert event.role == "on_behalf"


class TestAssignmentCapture(SelfServiceEventTestBase):
    def _post_add(self, **overrides):
        payload = {
            "gameday": str(self.gameday.pk),
            "gameinfo": str(self.gameinfo.pk),
            "position": "Referee",
        }
        payload.update(overrides)
        return self.client.post(reverse(ADD_URL), payload)

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_add_assignment_records_success(self):
        self.login_moodle()

        self._post_add()

        event = OfficialSelfServiceEvent.objects.get()
        assert event.official == self.official
        assert event.action == "add_assignment"
        assert event.outcome == "success"
        assert event.role == "self"

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_already_assigned_records_blocked_reason(self):
        GameOfficialFactory(
            gameinfo=self.gameinfo, official=self.official, position="Side Judge"
        )
        self.login_moodle()

        self._post_add()

        event = OfficialSelfServiceEvent.objects.get()
        assert event.outcome == "blocked"
        assert event.reason == "already_assigned"

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_position_taken_records_blocked_reason(self):
        GameOfficialFactory(gameinfo=self.gameinfo, official=None, position="Referee")
        self.login_moodle()

        self._post_add()

        event = OfficialSelfServiceEvent.objects.get()
        assert event.outcome == "blocked"
        assert event.reason == "position_taken"

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_future_gameday_records_blocked_reason(self):
        from datetime import timedelta

        future_gameday = GamedayFactory(
            date=date.today() + timedelta(days=30), name="Future"
        )
        future_game = GameinfoFactory(gameday=future_gameday)
        self.login_moodle()

        self._post_add(
            gameday=str(future_gameday.pk),
            gameinfo=str(future_game.pk),
        )

        event = OfficialSelfServiceEvent.objects.get()
        assert event.outcome == "blocked"
        assert event.reason == "future_gameday"

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_staff_unassign_records_on_behalf_success(self):
        row = self.row(official=self.other)
        client = Client()
        client.force_login(_staff_user())

        client.post(reverse(UNASSIGN_URL, kwargs={"pk": row.pk}))

        event = OfficialSelfServiceEvent.objects.get()
        assert event.official == self.other
        assert event.action == "unassign"
        assert event.outcome == "success"
        assert event.role == "on_behalf"

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_staff_unassign_of_an_unassigned_row_records_nothing(self):
        row = self.row(official=None)
        client = Client()
        client.force_login(_staff_user())

        client.post(reverse(UNASSIGN_URL, kwargs={"pk": row.pk}))

        assert not OfficialSelfServiceEvent.objects.exists()

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_invalid_assignment_form_without_gameday_records_nothing(self):
        self.login_moodle()

        self._post_add(gameday="")

        assert not OfficialSelfServiceEvent.objects.exists()

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_invalid_assignment_form_with_unusable_gameday_records_nothing(self):
        self.login_moodle()

        for raw_gameday in ("not-an-id", "999999"):
            response = self._post_add(gameday=raw_gameday)
            assert response.status_code == 200

        assert not OfficialSelfServiceEvent.objects.exists()

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_dffl_clear_records_owner_success(self):
        row = self.row(official=self.official)
        self.login_moodle()

        self.client.post(reverse(DFFL_DELETE_URL, kwargs={"pk": row.pk}))

        event = OfficialSelfServiceEvent.objects.get()
        assert event.official == self.official
        assert event.action == "dffl_clear"
        assert event.outcome == "success"
        assert event.role == "self"

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_lost_conditional_dffl_clear_records_row_changed(self):
        row = self.row(official=self.official)
        self.login_moodle()
        real_get = __import__(
            "officials.selfservice", fromlist=["get_object_or_404"]
        ).get_object_or_404

        def reassign_between_select_and_update(model, pk):
            loaded = real_get(model, pk=pk)
            GameOfficial.objects.filter(pk=loaded.pk).update(official=self.other)
            return loaded

        with patch(
            "officials.selfservice.get_object_or_404",
            side_effect=reassign_between_select_and_update,
        ):
            self.client.post(reverse(DFFL_DELETE_URL, kwargs={"pk": row.pk}))

        event = OfficialSelfServiceEvent.objects.get()
        assert event.outcome == "blocked"
        assert event.reason == "row_changed"
        assert event.action == "dffl_clear"


class TestExternalCapture(SelfServiceEventTestBase):
    def setUp(self):
        super().setUp()
        DbSetupOfficials.create_production_associations()

    def _form_data(self, **overrides):
        association = Association.objects.get(abbr="AFCVT")
        data = {
            "date": date.today().isoformat(),
            "number_games": "3",
            "position": "Side Judge",
            "association": str(association.pk),
            "halftime_duration": "25",
            "comment": "",
        }
        data.update(overrides)
        return data

    def _formset_data(self, rows, **overrides):
        association = Association.objects.get(abbr="AFCVT")
        data = {
            "form-TOTAL_FORMS": str(len(rows)),
            "form-INITIAL_FORMS": "0",
            "form-MIN_NUM_FORMS": "0",
            "form-MAX_NUM_FORMS": "1000",
        }
        for index, row in enumerate(rows):
            values = {
                "date": date.today().isoformat(),
                "number_games": "2",
                "position": "Referee",
                "association": str(association.pk),
                "halftime_duration": "20",
                "comment": "",
            }
            values.update(row)
            for field, value in values.items():
                data[f"form-{index}-{field}"] = value
        data.update(overrides)
        return data

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_edit_external_game_records_success(self):
        entry = self.external_entry()
        self.login_moodle()

        self.client.post(
            reverse(EXTERNAL_EDIT_URL, kwargs={"pk": entry.pk}),
            self._form_data(),
        )

        event = OfficialSelfServiceEvent.objects.get()
        assert event.official == self.official
        assert event.action == "external_edit"
        assert event.outcome == "success"
        assert event.role == "self"

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_delete_external_game_records_success(self):
        entry = self.external_entry()
        self.login_moodle()

        self.client.post(reverse(EXTERNAL_DELETE_URL, kwargs={"pk": entry.pk}))

        event = OfficialSelfServiceEvent.objects.get()
        assert event.official == self.official
        assert event.action == "external_delete"
        assert event.outcome == "success"

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_multi_add_records_row_count(self):
        self.login_moodle()

        self.client.post(
            reverse(MULTI_ADD_URL),
            self._formset_data([{"number_games": "2"}, {"number_games": "3"}]),
        )

        event = OfficialSelfServiceEvent.objects.get()
        assert event.official == self.official
        assert event.action == "external_add"
        assert event.outcome == "success"
        assert event.metadata == {"rows": 2}

    # query-assertion-exempt: event-capture behavior; the analytics endpoint flat query count is asserted in the stats test
    def test_anonymous_list_requests_write_nothing(self):
        self.row(official=self.official)
        self.row(name="Open Row")

        self.client.get(reverse("view-officials-game-officials-appearance"))

        assert not OfficialSelfServiceEvent.objects.exists()
