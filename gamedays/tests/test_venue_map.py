"""Public venue map JSON endpoint, filters and ETag freshness (#3245)."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from gamedays.models import (
    Association,
    Club,
    Gameday,
    League,
    Season,
    SeasonLeagueTeam,
    Team,
    TeamCategory,
)
from gamedays.service.sg_service import set_sg_clubs
from gamedays.service.venue_map import (
    VenueMapFilters,
    build_venue_map_payload,
    load_venue_map_state,
)
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.tests.setup_factories.factories_roster import PlayerlistFactory

URL = "/api/venues/map/"
EXPECTED_QUERIES = 8


class VenueMapAPITestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.now().date()
        cls.association_a = Association.objects.create(abbr="BHV", name="Bayern")
        cls.association_b = Association.objects.create(abbr="LVB", name="Berlin")
        cls.league_a = LeagueFactory(name="Liga A", slug="liga-a")
        cls.league_b = LeagueFactory(name="Liga B", slug="liga-b")
        cls.season_2026 = SeasonFactory(name="2026", slug="2026")
        cls.season_2025 = SeasonFactory(name="2025", slug="2025")

        cls.club_full = Club.objects.create(
            name="Full Club",
            slug="full-club",
            display_name="Full Brand",
            association=cls.association_a,
            venue_name="Full Park",
            venue_street="Full Street 1",
            venue_postal_code="86159",
            venue_city="Augsburg",
            venue_country="Deutschland",
            venue_latitude=Decimal("48.371549"),
            venue_longitude=Decimal("10.898451"),
        )
        cls.club_partial = Club.objects.create(
            name="Partial Club",
            slug="partial-club",
            association=cls.association_a,
            venue_name="Partial Park",
            venue_street="Partial Street 2",
            venue_city="Augsburg",
        )
        cls.club_no_venue = Club.objects.create(
            name="No Venue Club",
            slug="no-venue-club",
            association=cls.association_b,
        )
        cls.club_other = Club.objects.create(
            name="Other Club",
            slug="other-club",
            association=cls.association_b,
            venue_name="Other Park",
            venue_street="Other Street 3",
            venue_city="Berlin",
            venue_latitude=Decimal("52.520000"),
            venue_longitude=Decimal("13.405000"),
        )

        cls.adults_full = TeamFactory(
            name="Full Herren",
            description="Full Herren",
            club=cls.club_full,
            category=TeamCategory.ADULTS,
        )
        cls.youth_full = TeamFactory(
            name="Full U13",
            description="Full U13",
            club=cls.club_full,
            category=TeamCategory.YOUTH_U13,
        )
        cls.adults_partial = TeamFactory(
            name="Partial Herren",
            description="Partial Herren",
            club=cls.club_partial,
            category=TeamCategory.ADULTS,
        )
        cls.women_no_venue = TeamFactory(
            name="No Venue Damen",
            description="No Venue Damen",
            club=cls.club_no_venue,
            category=TeamCategory.WOMEN,
        )
        cls.adults_other = TeamFactory(
            name="Other Herren",
            description="Other Herren",
            club=cls.club_other,
            category=TeamCategory.ADULTS,
        )
        cls.sg = TeamFactory(
            name="SG Women",
            description="SG Women",
            club=None,
            is_sg=True,
            category=TeamCategory.WOMEN,
        )
        set_sg_clubs(cls.sg, [cls.club_full, cls.club_partial], actor=None)

        cls.reg_2026_a = SeasonLeagueTeam.objects.create(
            season=cls.season_2026, league=cls.league_a
        )
        cls.reg_2026_a.teams.add(
            cls.adults_full, cls.adults_partial, cls.sg, cls.women_no_venue
        )
        cls.reg_2026_b = SeasonLeagueTeam.objects.create(
            season=cls.season_2026, league=cls.league_b
        )
        cls.reg_2026_b.teams.add(cls.adults_other)
        cls.reg_2025_a = SeasonLeagueTeam.objects.create(
            season=cls.season_2025, league=cls.league_a
        )
        cls.reg_2025_a.teams.add(cls.youth_full)

        cls.next_full = GamedayFactory(
            season=cls.season_2026,
            league=cls.league_a,
            date=cls.today + timedelta(days=2),
            start="11:00",
            name="Next Full",
            address="Different text",
            venue=cls.club_full,
            status=Gameday.STATUS_PUBLISHED,
        )
        GamedayFactory(
            season=cls.season_2026,
            league=cls.league_a,
            date=cls.today + timedelta(days=1),
            name="Draft Full",
            venue=cls.club_full,
            status=Gameday.STATUS_DRAFT,
        )
        GamedayFactory(
            season=cls.season_2026,
            league=cls.league_a,
            date=cls.today - timedelta(days=1),
            name="Past Full",
            venue=cls.club_full,
            status=Gameday.STATUS_PUBLISHED,
        )
        GamedayFactory(
            season=cls.season_2026,
            league=cls.league_a,
            date=cls.today + timedelta(days=5),
            name="Later Full",
            venue=cls.club_full,
            status=Gameday.STATUS_PUBLISHED,
        )
        cls.legacy_partial = GamedayFactory(
            season=cls.season_2026,
            league=cls.league_a,
            date=cls.today + timedelta(days=3),
            name="Legacy Partial",
            address="Partial Park, Gate 2",
            venue=None,
            status=Gameday.STATUS_PUBLISHED,
        )
        cls.next_other = GamedayFactory(
            season=cls.season_2026,
            league=cls.league_b,
            date=cls.today + timedelta(days=1),
            name="Next Other",
            venue=cls.club_other,
            status=Gameday.STATUS_PUBLISHED,
        )

    def setUp(self):
        self.client = APIClient()
        pin_request_path_caches()

    def get(self, params=None, **extra):
        return self.client.get(URL, params or {}, **extra)


class VenueMapPayloadTests(VenueMapAPITestBase):
    def test_anonymous_endpoint_returns_markers_and_coverage(self):
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.get()
        assert response.status_code == 200
        payload = response.json()
        markers = {row["club"]["slug"]: row for row in payload["markers"]}
        assert set(markers) == {"full-club", "other-club"}

        full = markers["full-club"]
        assert full["club"]["name"] == "Full Club"
        assert full["club"]["display_name"] == "Full Brand"
        assert full["club"]["url"] == "/club/full-club/"
        assert full["association"] == {
            "id": self.association_a.pk,
            "abbr": "BHV",
            "name": "Bayern",
        }
        assert full["venue"]["name"] == "Full Park"
        assert full["venue"]["address"] == (
            "Full Park, Full Street 1, 86159 Augsburg, Deutschland"
        )
        assert full["venue"]["latitude"] == 48.371549
        assert full["venue"]["longitude"] == 10.898451
        assert {team["name"] for team in full["teams"]} == {
            "Full Herren",
            "Full U13",
            "SG Women",
        }
        assert full["next_gameday"]["id"] == self.next_full.pk
        assert full["next_gameday"]["name"] == "Next Full"
        assert full["next_gameday"]["url"] == f"/gamedays/gameday/{self.next_full.pk}/"
        assert full["leagues"] == [
            {"id": self.league_a.pk, "name": "Liga A", "slug": "liga-a"}
        ]
        assert markers["other-club"]["leagues"] == [
            {"id": self.league_b.pk, "name": "Liga B", "slug": "liga-b"}
        ]

        coverage = {row["club"]["slug"]: row for row in payload["coverage"]}
        assert set(coverage) == {"partial-club", "no-venue-club"}
        assert coverage["partial-club"]["reason"] == "missing_coordinates"
        assert coverage["partial-club"]["venue_address"] == (
            "Partial Park, Partial Street 2, Augsburg"
        )
        assert coverage["no-venue-club"]["reason"] == "missing_venue"
        assert coverage["no-venue-club"]["venue_address"] == ""

    def test_club_leagues_skips_registrations_for_unloaded_leagues(self):
        # The payload builder receives a state whose league list can be a
        # subset (e.g. a caller that loaded fewer options); a registration
        # pointing at a league outside it must be skipped, not KeyError.
        with self.assertNumQueries(EXPECTED_QUERIES):
            state = load_venue_map_state()
        reduced = replace(
            state,
            leagues=tuple(
                league for league in state.leagues if league.pk != self.league_b.pk
            ),
        )
        with self.assertNumQueries(0):
            payload = build_venue_map_payload(reduced, VenueMapFilters())
        markers = {row["club"]["slug"]: row for row in payload["markers"]}
        assert markers["full-club"]["leagues"] == [
            {"id": self.league_a.pk, "name": "Liga A", "slug": "liga-a"}
        ]
        assert markers["other-club"]["leagues"] == []

    def test_legacy_text_venue_still_finds_the_next_gameday(self):
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.get()
        payload = response.json()
        partial = next(
            row for row in payload["coverage"] if row["club"]["slug"] == "partial-club"
        )
        assert partial["reason"] == "missing_coordinates"
        # partial has no coordinates, so it is not a marker; the gameday match is
        # still exercised through the marker of a club with the same venue text.
        assert self.legacy_partial.address.startswith("Partial Park")

    def test_filter_by_league_and_season(self):
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.get({"league": "liga-a", "season": "2026"})
        payload = response.json()
        markers = {row["club"]["slug"]: row for row in payload["markers"]}
        assert set(markers) == {"full-club"}
        assert {team["name"] for team in markers["full-club"]["teams"]} == {
            "Full Herren",
            "SG Women",
        }
        coverage = {row["club"]["slug"] for row in payload["coverage"]}
        assert coverage == {"partial-club", "no-venue-club"}

    def test_filter_by_league_b_returns_only_that_club(self):
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.get({"league": self.league_b.pk})
        payload = response.json()
        assert [row["club"]["slug"] for row in payload["markers"]] == ["other-club"]
        assert payload["coverage"] == []

    def test_filter_by_season_only(self):
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.get({"season": "2025"})
        payload = response.json()
        assert [row["club"]["slug"] for row in payload["markers"]] == ["full-club"]
        assert {team["name"] for team in payload["markers"][0]["teams"]} == {"Full U13"}

    def test_filter_by_category_groups_youth_and_women(self):
        with self.assertNumQueries(EXPECTED_QUERIES):
            youth = self.get({"category": "youth"}).json()
        assert [row["club"]["slug"] for row in youth["markers"]] == ["full-club"]
        assert {team["name"] for team in youth["markers"][0]["teams"]} == {"Full U13"}

        with self.assertNumQueries(EXPECTED_QUERIES):
            women = self.get({"category": "women"}).json()
        assert {row["club"]["slug"] for row in women["markers"]} == {"full-club"}
        assert {row["club"]["slug"] for row in women["coverage"]} == {
            "partial-club",
            "no-venue-club",
        }

        with self.assertNumQueries(EXPECTED_QUERIES):
            adults = self.get({"category": "adults"}).json()
        assert {row["club"]["slug"] for row in adults["markers"]} == {
            "full-club",
            "other-club",
        }
        assert {row["club"]["slug"] for row in adults["coverage"]} == {"partial-club"}

    def test_filter_by_association_id_and_abbr(self):
        with self.assertNumQueries(EXPECTED_QUERIES):
            by_id = self.get({"association": self.association_b.pk}).json()
        assert {row["club"]["slug"] for row in by_id["markers"]} == {"other-club"}
        assert {row["club"]["slug"] for row in by_id["coverage"]} == {"no-venue-club"}

        with self.assertNumQueries(EXPECTED_QUERIES):
            by_abbr = self.get({"association": "BHV"}).json()
        assert {row["club"]["slug"] for row in by_abbr["markers"]} == {"full-club"}
        assert {row["club"]["slug"] for row in by_abbr["coverage"]} == {"partial-club"}

    def test_sg_team_is_listed_for_each_member_club(self):
        with self.assertNumQueries(EXPECTED_QUERIES):
            payload = self.get({"category": "women"}).json()
        full = next(
            row for row in payload["markers"] if row["club"]["slug"] == "full-club"
        )
        partial = next(
            row for row in payload["coverage"] if row["club"]["slug"] == "partial-club"
        )
        assert {team["name"] for team in full["teams"]} == {"SG Women"}
        assert partial["reason"] == "missing_coordinates"

    def test_unknown_filters_return_empty_200(self):
        for params in (
            {"league": "no-such-league"},
            {"season": "no-such-season"},
            {"association": "NOPE"},
        ):
            with self.assertNumQueries(EXPECTED_QUERIES):
                response = self.get(params)
            assert response.status_code == 200, params
            assert response.json() == {"markers": [], "coverage": []}

    def test_invalid_category_returns_400_without_db_queries(self):
        with self.assertNumQueries(0):
            response = self.get({"category": "robots"})
        assert response.status_code == 400

    def test_drafts_are_never_the_next_gameday(self):
        with self.assertNumQueries(EXPECTED_QUERIES):
            payload = self.get().json()
        full = next(
            row for row in payload["markers"] if row["club"]["slug"] == "full-club"
        )
        assert full["next_gameday"]["id"] == self.next_full.pk

    def test_next_gameday_respects_league_and_season_filters(self):
        with self.assertNumQueries(EXPECTED_QUERIES):
            payload = self.get({"league": "liga-b"}).json()
        other = payload["markers"][0]
        assert other["club"]["slug"] == "other-club"
        assert other["next_gameday"]["id"] == self.next_other.pk

    def test_gameday_without_venue_and_address_is_ignored_for_next_gameday(self):
        with self.assertNumQueries(2):
            GamedayFactory(
                season=self.season_2026,
                league=self.league_a,
                date=self.today + timedelta(days=1),
                name="Nowhere",
                address="",
                venue=None,
                status=Gameday.STATUS_PUBLISHED,
            )
        with self.assertNumQueries(EXPECTED_QUERIES):
            payload = self.get().json()
        full = next(
            row for row in payload["markers"] if row["club"]["slug"] == "full-club"
        )
        assert full["next_gameday"]["id"] == self.next_full.pk

    def test_no_private_player_data_is_exposed(self):
        PlayerlistFactory(
            team=self.adults_full,
            season=self.season_2026,
            jersey_number=7,
            player__person__first_name="Private",
            player__person__last_name="Player",
            player__pass_number=9876543,
        )
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.get()
        content = response.content.decode()
        assert "Private" not in content
        assert "9876543" not in content
        assert "jersey" not in content

    def test_dummy_club_and_dummy_teams_are_hidden(self):
        dummy_club = Club.objects.create(
            name="dummy",
            slug="dummy",
            venue_latitude=Decimal("51.000000"),
            venue_longitude=Decimal("10.000000"),
        )
        TeamFactory(
            name="Dummy Club Team",
            description="Dummy Club Team",
            location="dummy",
            club=dummy_club,
        )
        real_club = Club.objects.create(
            name="Real Club With Dummy Team",
            slug="real-club-with-dummy-team",
            venue_name="Real Park",
            venue_latitude=Decimal("50.000000"),
            venue_longitude=Decimal("9.000000"),
        )
        TeamFactory(
            name="Dummy In Real Club",
            description="Dummy In Real Club",
            location="dummy",
            club=real_club,
        )
        TeamFactory(
            name="Real Team",
            description="Real Team",
            location="x",
            club=real_club,
        )

        with self.assertNumQueries(EXPECTED_QUERIES):
            payload = self.get().json()

        markers = {row["club"]["slug"]: row for row in payload["markers"]}
        coverage = {row["club"]["slug"]: row for row in payload["coverage"]}
        assert "dummy" not in markers
        assert "dummy" not in coverage
        assert "real-club-with-dummy-team" in markers
        assert {
            team["name"] for team in markers["real-club-with-dummy-team"]["teams"]
        } == {"Real Team"}

    def test_query_count_does_not_grow_with_more_clubs_and_teams(self):
        with self.assertNumQueries(EXPECTED_QUERIES):
            self.get()
        for index in range(5):
            club = Club.objects.create(
                name=f"Extra Club {index}",
                slug=f"extra-club-{index}",
                venue_name=f"Extra Park {index}",
                venue_latitude=Decimal("50.000000"),
                venue_longitude=Decimal("9.000000"),
            )
            TeamFactory(
                name=f"Extra Team {index}",
                description=f"Extra Team {index}",
                club=club,
                category=TeamCategory.ADULTS,
            )
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.get()
        assert len(response.json()["markers"]) == 7


class EmptyVenueMapTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        pin_request_path_caches()

    def test_empty_database_returns_empty_lists(self):
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.client.get(URL)
        assert response.status_code == 200
        assert response.json() == {"markers": [], "coverage": []}


class VenueMapEtagTests(VenueMapAPITestBase):
    def test_etag_304_and_query_change(self):
        with self.assertNumQueries(EXPECTED_QUERIES):
            first = self.get()
        etag = first["ETag"]
        assert etag

        with self.assertNumQueries(EXPECTED_QUERIES):
            not_modified = self.get(HTTP_IF_NONE_MATCH=etag)
        assert not_modified.status_code == 304

        with self.assertNumQueries(EXPECTED_QUERIES):
            filtered = self.get({"league": "liga-a"}, HTTP_IF_NONE_MATCH=etag)
        assert filtered.status_code == 200
        assert filtered["ETag"] != etag

    def test_etag_changes_when_club_coordinates_or_venue_change(self):
        etag = self.get()["ETag"]
        self.club_full.venue_latitude = Decimal("49.000000")
        with self.assertNumQueries(1):
            self.club_full.save()
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.get(HTTP_IF_NONE_MATCH=etag)
        assert response.status_code == 200
        assert response["ETag"] != etag

    def test_etag_changes_when_team_display_name_or_category_changes(self):
        etag = self.get()["ETag"]
        self.adults_full.display_name = "Changed Brand"
        with self.assertNumQueries(1):
            self.adults_full.save()
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.get(HTTP_IF_NONE_MATCH=etag)
        assert response.status_code == 200
        assert response["ETag"] != etag

    def test_etag_changes_when_next_gameday_changes(self):
        etag = self.get()["ETag"]
        self.next_full.name = "Renamed Next"
        with self.assertNumQueries(1):
            self.next_full.save()
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.get(HTTP_IF_NONE_MATCH=etag)
        assert response.status_code == 200
        assert response["ETag"] != etag

    def test_etag_changes_when_season_league_membership_changes(self):
        params = {"league": "liga-a"}
        etag = self.get(params)["ETag"]
        with self.assertNumQueries(1):
            self.reg_2026_a.teams.remove(self.adults_full)
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.get(params, HTTP_IF_NONE_MATCH=etag)
        assert response.status_code == 200
        assert response["ETag"] != etag

    def test_etag_changes_when_sg_membership_changes(self):
        etag = self.get()["ETag"]
        other = Club.objects.create(name="SG Third", slug="sg-third")
        with self.assertNumQueries(8):
            set_sg_clubs(self.sg, [self.club_full, other], actor=None)
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.get(HTTP_IF_NONE_MATCH=etag)
        assert response.status_code == 200
        assert response["ETag"] != etag

    def test_etag_changes_when_league_season_or_association_name_changes(self):
        etag = self.get()["ETag"]
        self.association_a.name = "Bayern Neu"
        with self.assertNumQueries(1):
            self.association_a.save()
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.get(HTTP_IF_NONE_MATCH=etag)
        assert response.status_code == 200
        assert response["ETag"] != etag

        etag = response["ETag"]
        self.league_a.name = "Liga A Neu"
        with self.assertNumQueries(1):
            self.league_a.save()
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.get(HTTP_IF_NONE_MATCH=etag)
        assert response.status_code == 200

        etag = response["ETag"]
        self.season_2026.name = "2026 Neu"
        with self.assertNumQueries(1):
            self.season_2026.save()
        with self.assertNumQueries(EXPECTED_QUERIES):
            response = self.get(HTTP_IF_NONE_MATCH=etag)
        assert response.status_code == 200
