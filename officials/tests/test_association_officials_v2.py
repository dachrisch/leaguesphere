"""Association officials list v2 (`/association/<slug>/officials/`, #3569)."""

from datetime import date
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from access.models import SYSTEM, Grant
from gamedays.models import (
    Association,
    Club,
    League,
    Season,
    SeasonLeagueTeam,
    Team,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.models import (
    MoodleCourseSignup,
    Official,
    OfficialLicense,
    OfficialLicenseHistory,
)
from officials.service.moodle.moodle_service import MoodleService
from officials.urls import OFFICIALS_ASSOCIATION_CSV, OFFICIALS_ASSOCIATION_LIST


class AssociationOfficialsV2World(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = date.today()
        cls.year = cls.today.year
        cls.afvd = Association.objects.create(abbr="AFVD", name="AFVD")
        cls.afvby = Association.objects.create(abbr="AFVBy", name="AFVBy")
        cls.season = Season.objects.create(name=str(cls.year))
        cls.dffl = League.objects.create(name="DFFL", association=cls.afvd)
        cls.flagliga = League.objects.create(name="Flagliga", association=cls.afvd)
        cls.bayern = League.objects.create(name="Bayernliga", association=cls.afvby)
        cls.club_main = Club.objects.create(name="Munich Spatzen", association=cls.afvd)
        cls.club_league = Club.objects.create(name="Flagclub", association=cls.afvd)
        cls.club_other = Club.objects.create(
            name="Anderer Verein", association=cls.afvby
        )
        cls.team_main = Team.objects.create(
            name="Spatzen",
            description="Spatzen",
            location="x",
            club=cls.club_main,
            association=cls.afvd,
        )
        cls.team_flag = Team.objects.create(
            name="Flag Team",
            description="Flag Team",
            location="x",
            club=cls.club_league,
            association=cls.afvd,
        )
        cls.team_deployed = Team.objects.create(
            name="Deployed Team",
            description="Deployed Team",
            location="x",
            club=cls.club_other,
            association=cls.afvby,
        )
        cls.team_bayern = Team.objects.create(
            name="Bayern Team",
            description="Bayern Team",
            location="x",
            club=cls.club_other,
            association=cls.afvby,
        )
        SeasonLeagueTeam.objects.create(season=cls.season, league=cls.dffl).teams.add(
            cls.team_main, cls.team_deployed
        )
        SeasonLeagueTeam.objects.create(
            season=cls.season, league=cls.flagliga
        ).teams.add(cls.team_flag)
        SeasonLeagueTeam.objects.create(season=cls.season, league=cls.bayern).teams.add(
            cls.team_bayern
        )
        cls.f1 = OfficialLicense.objects.create(name="F1")
        cls.valid = cls.official(
            "Anna", "Muster", cls.team_main, cls.afvd, licensed=True
        )
        cls.unlicensed = cls.official(
            "Bert", "Ohne", cls.team_main, cls.afvd, licensed=False
        )
        cls.deployed = cls.official(
            "Carla", "Deployed", cls.team_deployed, cls.afvby, licensed=True
        )
        cls.flag = cls.official("Dora", "Flag", cls.team_flag, cls.afvd, licensed=True)
        cls.foreign = cls.official(
            "Emil", "Fremd", cls.team_bayern, cls.afvby, licensed=True
        )
        cls.league_admin = User.objects.create_user("dffl-admin")
        Grant.objects.grant(
            cls.league_admin, preset="LEAGUE_ADMIN", league=cls.dffl, by=SYSTEM
        )
        cls.association_admin = User.objects.create_user("afvd-admin")
        Grant.objects.grant(
            cls.association_admin,
            preset="ASSOCIATION_ADMIN",
            association=cls.afvd,
            by=SYSTEM,
        )
        cls.association_officials = User.objects.create_user("afvd-officials")
        Grant.objects.grant(
            cls.association_officials,
            preset="ASSOCIATION_OFFICIALS",
            association=cls.afvd,
            by=SYSTEM,
        )
        cls.other_officials = User.objects.create_user("afvby-officials")
        Grant.objects.grant(
            cls.other_officials,
            preset="ASSOCIATION_OFFICIALS",
            association=cls.afvby,
            by=SYSTEM,
        )

    @classmethod
    def official(cls, first, last, team, association, *, licensed):
        official = Official.objects.create(
            first_name=first,
            last_name=last,
            team=team,
            association=association,
        )
        if licensed:
            OfficialLicenseHistory.objects.create(
                official=official, license=cls.f1, created_at=cls.today
            )
        return official

    @classmethod
    def new_official(cls, index, team=None, association=None):
        return cls.official(
            f"Extra{index}",
            f"Official{index}",
            team or cls.team_main,
            association or cls.afvd,
            licensed=True,
        )

    def setUp(self):
        cache.clear()
        pin_request_path_caches()
        self.list_url = reverse(
            "association-officials", kwargs={"slug": self.afvd.slug}
        )
        self.csv_url = reverse(
            "association-officials-csv", kwargs={"slug": self.afvd.slug}
        )
        patcher = patch.object(
            MoodleService, "get_user_emails_by_external_ids", return_value={}
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def login(self, user):
        self.client.force_login(user)

    def result_ids(self, response):
        return {row["id"] for row in response.context["result"]}


class AssociationOfficialsV2ListTest(AssociationOfficialsV2World):
    def test_public_list_is_the_union_valid_only_by_default_and_filter_widens(self):
        with self.assertNumQueries(6):
            response = self.client.get(self.list_url)
        assert response.status_code == 200
        self.assertTemplateUsed(response, "officials/association_list.html")
        assert self.result_ids(response) == {
            self.valid.pk,
            self.deployed.pk,
            self.flag.pk,
        }
        assert self.foreign.pk not in self.result_ids(response)
        assert self.unlicensed.pk not in self.result_ids(response)
        self.assertContains(response, "M****")
        self.assertNotContains(response, "Anna Muster")

        with self.assertNumQueries(5):
            widened = self.client.get(self.list_url, {"license": "all"})
        assert self.result_ids(widened) == {
            self.valid.pk,
            self.unlicensed.pk,
            self.deployed.pk,
            self.flag.pk,
        }
        with self.assertNumQueries(6):
            only_unlicensed = self.client.get(self.list_url, {"license": "unlicensed"})
        assert self.result_ids(only_unlicensed) == {self.unlicensed.pk}

    # query-assertion-exempt: name masking rule outcome; query budgets are pinned in the list tests
    def test_masked_names_are_never_leaked_by_filter_or_search_data(self):
        response = self.client.get(self.list_url, {"license": "all", "group": "flat"})
        content = response.content.decode()
        assert "Carla Deployed" not in content
        assert "Bert Ohne" not in content
        assert "C****" in content
        assert f'data-search="Spatzen B****O**** {self.unlicensed.pk}"' in content
        # the filter links keep the grouping, without adding a name to the URL
        assert "?license=all" in content
        assert "?group=club" in content

    def test_association_officials_holder_unmasks_own_association_only(self):
        self.login(self.association_officials)
        with self.assertNumQueries(10):
            own = self.client.get(self.list_url)
        self.assertContains(own, "Anna Muster")
        assert own.context["reveals"] is True
        other_url = reverse("association-officials", kwargs={"slug": self.afvby.slug})
        with self.assertNumQueries(9):
            foreign = self.client.get(other_url)
        self.assertNotContains(foreign, "Emil Fremd")
        assert foreign.context["reveals"] is False
        self.assertContains(foreign, "F****")

    # query-assertion-exempt: role reveal rule outcome; query budgets are pinned in the list tests
    def test_association_admin_and_staff_and_shared_account_unmask(self):
        for user in (self.association_admin,):
            with self.subTest(username=user.username):
                self.login(user)
                response = self.client.get(self.list_url)
                assert response.context["reveals"] is True
        self.client.logout()
        staff = User.objects.create_user("staff", is_staff=True)
        self.login(staff)
        assert self.client.get(self.list_url).context["reveals"] is True
        self.client.logout()
        account = User.objects.create_user("AFVD")
        self.login(account)
        assert self.client.get(self.list_url).context["reveals"] is True
        platform = User.objects.create_user("coordinator")
        Grant.objects.grant(platform, preset="OFFICIALS_COORDINATOR", by=SYSTEM)
        self.login(platform)
        response = self.client.get(self.list_url, {"license": "all"})
        assert response.context["reveals"] is True
        assert self.flag.pk in self.result_ids(response)

    def test_league_admin_sees_only_officials_of_own_league_teams(self):
        self.login(self.league_admin)
        with self.assertNumQueries(9):
            scoped = self.client.get(self.list_url, {"license": "all"})
        assert self.result_ids(scoped) == {
            self.valid.pk,
            self.unlicensed.pk,
            self.deployed.pk,
        }
        assert self.flag.pk not in self.result_ids(scoped)
        assert scoped.context["reveals"] is False
        self.client.logout()
        self.login(self.association_admin)
        with self.assertNumQueries(8):
            all_rows = self.client.get(self.list_url, {"license": "all"})
        assert self.result_ids(all_rows) == {
            self.valid.pk,
            self.unlicensed.pk,
            self.deployed.pk,
            self.flag.pk,
        }

    # query-assertion-exempt: grouping outcome; query budgets are pinned in the list tests
    def test_group_by_league_club_and_flat(self):
        self.login(self.association_admin)
        league = self.client.get(self.list_url, {"group": "league"})
        assert league.context["group_by"] == "league"
        titles = [group["title"] for group in league.context["groups"]]
        assert titles == ["DFFL", "Flagliga"]
        assert league.context["groups"][0]["rows"]

        club = self.client.get(self.list_url, {"group": "club"})
        assert club.context["group_by"] == "club"
        titles = [group["title"] for group in club.context["groups"]]
        assert titles == ["Anderer Verein", "Flagclub", "Munich Spatzen"]

        flat = self.client.get(self.list_url, {"group": "flat"})
        assert flat.context["group_by"] == "flat"
        assert [g["title"] for g in flat.context["groups"]] == [""]
        assert len(flat.context["groups"][0]["rows"]) == 3

    # query-assertion-exempt: template and summary outcome; query budgets are pinned in the list tests
    def test_summary_search_and_toggle_controls_are_kept(self):
        self.login(self.association_admin)
        response = self.client.get(self.list_url)
        context = response.context
        assert context["summary"]["valid"] == 3
        self.assertContains(response, 'id="official-search"')
        self.assertContains(response, "officials/js/association_search.js")
        for option in context["group_options"]:
            assert option["key"] in {"league", "club", "flat"}
        for option in context["license_options"]:
            assert option["key"] in {"valid", "all", "unlicensed"}

    def test_flat_query_count_from_more_officials(self):
        self.login(self.association_admin)
        with self.assertNumQueries(8):
            self.client.get(self.list_url, {"license": "all"})
        for index in range(6):
            self.new_official(index)
        with self.assertNumQueries(8):
            response = self.client.get(self.list_url, {"license": "all"})
        assert len(self.result_ids(response)) == 10


class AssociationOfficialsV2LegacyRedirectTest(AssociationOfficialsV2World):
    def test_old_list_and_csv_redirect_to_the_slug_urls_with_301(self):
        old_list = reverse(OFFICIALS_ASSOCIATION_LIST, kwargs={"abbr": "AFVD"})
        old_csv = reverse(OFFICIALS_ASSOCIATION_CSV, kwargs={"abbr": "AFVD"})
        with self.assertNumQueries(1):
            response = self.client.get(old_list)
        assert response.status_code == 301
        assert response["Location"] == self.list_url
        with self.assertNumQueries(1):
            response = self.client.get(old_csv)
        assert response.status_code == 301
        assert response["Location"] == self.csv_url

    def test_old_redirects_keep_query_string_and_unknown_abbr_is_404(self):
        old_list = reverse(OFFICIALS_ASSOCIATION_LIST, kwargs={"abbr": "AFVD"})
        response = self.client.get(old_list, {"license": "all"})
        assert response.status_code == 301
        assert response["Location"] == f"{self.list_url}?license=all"
        missing_list = reverse(OFFICIALS_ASSOCIATION_LIST, kwargs={"abbr": "NOPE"})
        missing_csv = reverse(OFFICIALS_ASSOCIATION_CSV, kwargs={"abbr": "NOPE"})
        for url in (missing_list, missing_csv):
            with self.assertNumQueries(2):
                assert self.client.get(url).status_code == 404


class AssociationOfficialsV2CsvTest(AssociationOfficialsV2World):
    def test_csv_downloads_rows_and_courses_for_authorised_users(self):
        self.deployed.external_id = "99"
        self.deployed.save(update_fields=["external_id"])
        MoodleCourseSignup.objects.create(
            external_id="99",
            course_id=1,
            course_name="F1 Kurs",
            license_level="F1",
            course_start_date=self.today,
            course_end_date=self.today,
            synced_at=timezone.now(),
        )
        self.login(self.association_officials)
        with patch.object(
            MoodleService,
            "get_user_emails_by_external_ids",
            return_value={"99": "carla@example.org"},
        ):
            with self.assertNumQueries(9):
                response = self.client.get(self.csv_url)
        assert response.status_code == 200
        assert response["Content-Type"].startswith("text/csv")
        text = response.content.decode("utf-8-sig")
        assert "Carla Deployed" in text
        assert "carla@example.org" in text
        assert "F1 Kurs" in text

    def test_csv_refuses_anonymous_and_other_associations(self):
        with self.assertNumQueries(2):
            response = self.client.get(self.csv_url)
        assert response.status_code == 302
        assert "login" in response.url
        self.login(self.other_officials)
        with self.assertNumQueries(6):
            response = self.client.get(self.csv_url)
        assert response.status_code == 403
        self.client.logout()
        self.login(self.league_admin)
        with self.assertNumQueries(6):
            response = self.client.get(self.csv_url)
        assert response.status_code == 403

    def test_csv_query_count_is_flat(self):
        self.login(self.association_officials)
        with self.assertNumQueries(8):
            self.client.get(self.csv_url)
        for index in range(6):
            self.new_official(index)
        with self.assertNumQueries(8):
            response = self.client.get(self.csv_url)
        assert len(response.content.decode("utf-8-sig").splitlines()) == 10


class AssociationOfficialsServiceTest(TestCase):
    def test_empty_groups_and_club_fallbacks(self):
        from types import SimpleNamespace

        from officials.service.association_officials import (
            _group_title_for_club,
            build_official_groups,
        )

        with self.assertNumQueries(0):
            assert build_official_groups([], [], date.today().year, "league") == []
            no_club = SimpleNamespace(
                team=SimpleNamespace(club_id=None, pk=7, description="Ohne Verein")
            )
            assert _group_title_for_club(no_club) == ("team:7", "Ohne Verein")
            empty_team = SimpleNamespace(
                team=SimpleNamespace(club_id=None, pk=8, description="")
            )
            assert _group_title_for_club(empty_team) == ("no-club", "Ohne Verein")
