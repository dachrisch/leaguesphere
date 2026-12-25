"""Club and team management analytics for the journey dashboard."""

from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from gamedays.models import (
    Club,
    ClubHistoryEntry,
    Team,
    TeamCategory,
    TeamLeaveRenameRequest,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

URL = "/api/journey/club-management-stats/"
EXPECTED_QUERIES = 6


def _ago(**kwargs):
    return timezone.now() - timedelta(**kwargs)


def _entry(club, action, *, note="", created_at=None):
    entry = ClubHistoryEntry.objects.create(
        club=club,
        action=action,
        changes={"team": {"id": 1, "name": "Test"}},
        note=note,
    )
    if created_at is not None:
        ClubHistoryEntry.objects.filter(pk=entry.pk).update(created_at=created_at)
    return entry


def _request(team, *, status="pending", requested_at=None, decided_at=None, **kwargs):
    values = {
        "team": team,
        "reason": "Test",
        "effective_date": timezone.localdate(),
        **kwargs,
    }
    request = TeamLeaveRenameRequest.objects.create(**values)
    updates = {}
    if requested_at is not None:
        updates["requested_at"] = requested_at
    if decided_at is not None:
        updates["decided_at"] = decided_at
    if status != "pending" or updates:
        updates["status"] = status
        TeamLeaveRenameRequest.objects.filter(pk=request.pk).update(**updates)
    request.refresh_from_db()
    return request


class ClubManagementStatsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user("club-stats-staff", is_staff=True)
        cls.regular = User.objects.create_user("club-stats-regular")

    def setUp(self):
        pin_request_path_caches()
        self.client = APIClient()
        self.client.force_authenticate(self.staff)

    # query-assertion-exempt: access outcome
    def test_access_requires_analytics_read(self):
        self.client.force_authenticate(None)
        assert self.client.get(URL).status_code in (401, 403)
        self.client.force_authenticate(self.regular)
        assert self.client.get(URL).status_code == 403

    # query-assertion-exempt: validation outcome
    def test_invalid_days_is_refused(self):
        for value in ("1,7", "abc", ","):
            response = self.client.get(URL, {"days": value})
            assert response.status_code == 400
            assert "days" in response.json()

    # query-assertion-exempt: zero-filled contract
    def test_empty_data_is_zero_filled(self):
        response = self.client.get(URL, {"days": "7,30"})
        assert response.status_code == 200
        data = response.json()
        assert data["clubs"]["total"] == 0
        assert set(data["windows"]) == {"7", "30"}
        assert data["windows"]["7"]["activity"] == {
            "profile_updates": 0,
            "team_created": 0,
            "team_renamed": 0,
            "team_moved": 0,
            "referee_reassignments": 0,
            "sg_membership_changes": 0,
        }
        assert data["windows"]["7"]["leave_rename"]["submitted"] == 0
        assert data["pending_backlog"] == {
            "total": 0,
            "older_than_7_days": 0,
            "older_than_30_days": 0,
            "oldest_days": None,
        }

    # query-assertion-exempt: aggregate snapshot outcome
    def test_snapshot_counts_clubs_and_teams(self):
        complete = Club.objects.create(
            name="Complete Club",
            logo="teammanager/club_logos/complete.png",
            homepage="https://complete.example",
            street="Vereinsweg 1",
            city="Augsburg",
            venue_name="Complete Park",
            venue_street="Stadionweg 1",
            venue_city="Augsburg",
            venue_latitude="48.371549",
            venue_longitude="10.898451",
        )
        partial = Club.objects.create(
            name="Partial Club",
            venue_name="Partial Park",
        )
        Club.objects.create(name="Empty Club")
        Team.objects.create(
            name="Complete A",
            description="Complete A",
            location="Augsburg",
            club=complete,
            category=TeamCategory.ADULTS,
        )
        Team.objects.create(
            name="Complete B",
            description="Complete B",
            location="Augsburg",
            club=complete,
        )
        sg = Team.objects.create(
            name="SG Team",
            description="SG Team",
            location="Augsburg",
            is_sg=True,
        )
        sg.sg_clubs.add(partial)

        data = self.client.get(URL, {"days": "30"}).json()
        assert data["clubs"]["total"] == 3
        assert data["clubs"]["with_teams"] == 2
        assert data["clubs"]["with_logo"] == 1
        assert data["clubs"]["with_contact"] == 1
        assert data["clubs"]["with_address"] == 1
        assert data["clubs"]["with_venue_address"] == 2
        assert data["clubs"]["with_coordinates"] == 1
        assert data["clubs"]["missing_venue"] == 1
        assert data["clubs"]["missing_coordinates"] == 1
        assert data["teams"]["total"] == 3
        assert data["teams"]["with_club"] == 2
        assert data["teams"]["sg"] == 1
        assert data["teams"]["without_single_club"] == 1
        assert data["teams"]["with_category"] == 1
        assert data["teams"]["single_team_clubs"] == 1

    # query-assertion-exempt: aggregate window outcome
    def test_windows_count_history_and_leave_rename_requests(self):
        club = Club.objects.create(name="Activity Club", venue_name="Park")
        other = Club.objects.create(name="Other Activity Club")
        team = Team.objects.create(
            name="Activity Team",
            description="Activity Team",
            location="x",
            club=club,
        )
        _entry(club, "updated", created_at=_ago(days=2))
        _entry(club, "team_added", created_at=_ago(days=3))
        _entry(club, "team_added", note="Move", created_at=_ago(days=10))
        _entry(club, "team_removed", note="Move", created_at=_ago(days=10))
        _entry(club, "renamed", note="Rename", created_at=_ago(days=40))
        _entry(club, "referee_reassigned", created_at=_ago(days=20))
        _entry(club, "sg_member_added", created_at=_ago(days=5))
        _entry(club, "sg_member_removed", created_at=_ago(days=50))
        _entry(club, "created", created_at=_ago(days=1))
        _entry(club, "updated", created_at=_ago(days=120))

        _request(team, requested_at=_ago(days=1))
        _request(
            team,
            status="approved",
            requested_at=_ago(days=2),
            decided_at=_ago(days=2) + timedelta(hours=2),
            source_club=club,
            destination_club=other,
            new_description="Renamed Team",
        )
        _request(
            team,
            status="rejected",
            requested_at=_ago(days=3),
            decided_at=_ago(days=3) + timedelta(hours=6),
            source_club=club,
            destination_club=club,
            new_name="Activity Team",
        )
        _request(
            team,
            status="approved",
            requested_at=_ago(days=20),
            decided_at=_ago(days=20) + timedelta(hours=1),
            source_club=club,
            new_club_data={"name": "New Club"},
        )
        _request(
            team,
            status="rejected",
            requested_at=_ago(days=40),
            decided_at=_ago(days=40) + timedelta(hours=1),
        )
        _request(team, requested_at=_ago(days=100))

        response = self.client.get(URL, {"days": "7,30,90"})
        assert response.status_code == 200
        windows = response.json()["windows"]
        seven = windows["7"]
        assert seven["activity"]["profile_updates"] == 1
        assert seven["activity"]["team_created"] == 1
        assert seven["activity"]["sg_membership_changes"] == 1
        assert seven["leave_rename"]["submitted"] == 3
        assert seven["leave_rename"]["pending"] == 1
        assert seven["leave_rename"]["approved"] == 1
        assert seven["leave_rename"]["rejected"] == 1
        assert seven["leave_rename"]["decided"] == 2
        assert seven["leave_rename"]["approval_rate"] == 50.0
        assert seven["leave_rename"]["median_decision_hours"] == 4.0
        assert seven["leave_rename"]["club_changes"] == 1
        assert seven["leave_rename"]["renames"] == 2

        thirty = windows["30"]
        assert thirty["activity"]["team_moved"] == 1
        assert thirty["activity"]["referee_reassignments"] == 1
        assert thirty["leave_rename"]["submitted"] == 4
        assert thirty["leave_rename"]["with_new_club"] == 1
        assert thirty["leave_rename"]["approved"] == 2
        assert thirty["leave_rename"]["rejected"] == 1

        ninety = windows["90"]
        assert ninety["activity"]["team_renamed"] == 1
        assert ninety["activity"]["sg_membership_changes"] == 2
        assert ninety["activity"]["profile_updates"] == 1
        assert ninety["leave_rename"]["submitted"] == 5
        assert ninety["leave_rename"]["approved"] == 2
        assert ninety["leave_rename"]["rejected"] == 2

    # query-assertion-exempt: stuck pending requests outcome
    def test_pending_backlog_reports_old_requests(self):
        team = Team.objects.create(
            name="Backlog Team",
            description="Backlog Team",
            location="x",
        )
        _request(team, requested_at=_ago(days=40))
        _request(team, requested_at=_ago(days=8))
        _request(team, requested_at=_ago(days=1))
        _request(
            team,
            status="approved",
            requested_at=_ago(days=50),
            decided_at=_ago(days=49),
        )

        data = self.client.get(URL, {"days": "7"}).json()
        backlog = data["pending_backlog"]
        assert backlog["total"] == 3
        assert backlog["older_than_7_days"] == 2
        assert backlog["older_than_30_days"] == 1
        assert backlog["oldest_days"] == 40.0

    # query-assertion-exempt: ETag contract
    def test_etag_returns_304(self):
        first = self.client.get(URL)
        assert first.status_code == 200
        etag = first["ETag"]
        assert etag
        second = self.client.get(URL, HTTP_IF_NONE_MATCH=etag)
        assert second.status_code == 304

    def test_weak_and_listed_validators_return_304(self):
        etag = self.client.get(URL)["ETag"]

        for validator in (f"W/{etag}", f'"x", {etag}'):
            with self.subTest(validator=validator):
                with self.assertNumQueries(EXPECTED_QUERIES):
                    cached = self.client.get(URL, HTTP_IF_NONE_MATCH=validator)
                assert cached.status_code == 304
                assert cached["ETag"] == etag
                assert cached.content == b""

    def test_weak_and_listed_validators_go_stale_on_new_club(self):
        etag = self.client.get(URL)["ETag"]
        Club.objects.create(name="Fresh Club")

        for validator in (f"W/{etag}", f'"x", {etag}'):
            with self.subTest(validator=validator):
                with self.assertNumQueries(EXPECTED_QUERIES):
                    fresh = self.client.get(URL, HTTP_IF_NONE_MATCH=validator)
                assert fresh.status_code == 200
                assert fresh["ETag"] != etag

    # query-assertion-exempt: query budget pinned in test_query_count_is_flat
    def test_query_count_is_flat_with_more_rows(self):
        club = Club.objects.create(name="Query Club")
        Team.objects.create(
            name="Query Team",
            description="Query Team",
            location="x",
            club=club,
        )
        with self.assertNumQueries(EXPECTED_QUERIES):
            first = self.client.get(URL, {"days": "7,30,90"})
        assert first.status_code == 200
        for index in range(4):
            extra = Club.objects.create(name=f"Extra Club {index}")
            Team.objects.create(
                name=f"Extra Team {index}",
                description=f"Extra Team {index}",
                location="x",
                club=extra,
            )
        with self.assertNumQueries(EXPECTED_QUERIES):
            second = self.client.get(URL, {"days": "7,30,90"})
        assert second.status_code == 200
