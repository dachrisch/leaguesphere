"""The public club detail page (#3241): profile, metrics and teams.

The page is a server-rendered public profile of one ``Club``: no login, no
personal player data, and one flat query count however many teams or roster
rows the club has.
"""

from datetime import date, timedelta
from decimal import Decimal
from html.parser import HTMLParser
from urllib.parse import quote_plus, urlsplit

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from access.models import SYSTEM
from access.service.rollout import seed_rows, set_rollout
from access.tests.world import World
from gamedays.models import Gameday, Gameinfo, TeamCategory
from gamedays.tests.setup_factories.factories import (
    AssociationFactory,
    ClubFactory,
    GamedayFactory,
    GameresultFactory,
    GameinfoFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from league_table.constants import LEAGUE_TABLE_OVERALL_TABLE_BY_SLUG_AND_LEAGUE
from officials.models import (
    Official,
    OfficialLicense,
    OfficialLicenseHistory,
)
from roster.constants import ROSTER_TEAM_GAMEDAYS_FOR_SEASON
from roster.models import SidelineRole
from roster.tests.setup_factories.db_setup_roster import create_sideline_roles
from roster.tests.setup_factories.factories_roster import PlayerlistFactory

# One club page load: club, teams, season rows, season, officials, gamedays at
# the venue, games, roster aggregate, plus the site menu. Every test that
# renders a full club pins the same number: the page's cost is flat.
CLUB_PAGE_QUERIES = 14


def club_url(club):
    return reverse("club-detail", kwargs={"slug": club.slug})


def roster_url(team, season=None):
    if season is None:
        return f"/club/{team.club.slug}/team/{team.pk}/list/"
    return f"/club/{team.club.slug}/team/{team.pk}/list/season/{season.pk}/"


class _LinkCollector(HTMLParser):
    """Collect every ``href`` of a rendered page for exact URL assertions."""

    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.hrefs.extend(value for key, value in attrs if key == "href")


def hrefs(content):
    collector = _LinkCollector()
    collector.feed(content)
    return collector.hrefs


def assert_linked(content, expected):
    """The page links ``expected``: scheme, host and path compared exactly.

    Parsed components instead of a substring: a spoofed href such as
    ``https://evil.example/?next=https://centurions.example`` never matches.
    """
    target = urlsplit(expected)
    links = [urlsplit(href) for href in hrefs(content)]
    assert any(
        link.scheme == target.scheme
        and link.netloc == target.netloc
        and link.path == target.path
        for link in links
    ), f"no link to {expected}"


class LinkAssertionTest(SimpleTestCase):
    def test_a_spoofed_href_is_not_the_club_link(self):
        spoofed = (
            '<a href="https://evil.example/?next=https://centurions.example">x</a>'
        )

        with self.assertRaises(AssertionError):
            assert_linked(spoofed, "https://centurions.example")

    def test_the_exact_href_is_the_club_link(self):
        page = '<a href="https://centurions.example">home</a>'

        assert_linked(page, "https://centurions.example")


class ClubDetailTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        create_sideline_roles()
        cls.association = AssociationFactory(abbr="BHV", name="Bayerischer Verband")
        cls.club = ClubFactory(
            name="Augsburg Centurions",
            homepage="https://centurions.example",
            street="Musterweg 1",
            postal_code="86150",
            city="Augsburg",
            country="Deutschland",
            venue_name="Sportpark Süd",
            venue_street="Stadionallee 5",
            venue_postal_code="86159",
            venue_city="Augsburg",
            venue_country="Deutschland",
            association=cls.association,
        )
        cls.league = LeagueFactory()
        cls.season = SeasonFactory(name="2026")
        cls.older_season = SeasonFactory(name="2025")
        cls.adults = TeamFactory(
            name="AC Herren",
            description="Augsburg Centurions Herren",
            club=cls.club,
            category=TeamCategory.ADULTS,
        )
        cls.adults_ii = TeamFactory(
            name="AC Herren II",
            description="Augsburg Centurions Herren II",
            club=cls.club,
            category=TeamCategory.ADULTS,
        )
        cls.youth = TeamFactory(
            name="AC U13",
            description="Augsburg Centurions U13",
            club=cls.club,
            category=TeamCategory.YOUTH_U13,
        )
        SeasonLeagueTeamFactory(
            season=cls.season,
            league=cls.league,
            teams=[cls.adults, cls.adults_ii, cls.youth],
        )
        # The older season must not win: a team's current season is its newest.
        SeasonLeagueTeamFactory(
            season=cls.older_season,
            league=cls.league,
            teams=[cls.adults],
        )
        Official.objects.create(first_name="Ref", last_name="One", team=cls.adults)
        Official.objects.create(first_name="Ref", last_name="Two", team=cls.youth)
        trainer = SidelineRole.objects.get(name="Trainer")
        PlayerlistFactory(
            team=cls.adults,
            season=cls.season,
            jersey_number=1,
            player__person__first_name="Fia",
            player__person__last_name="Female",
            player__pass_number=7777777,
        )
        PlayerlistFactory(team=cls.adults, season=cls.season, jersey_number=2)
        PlayerlistFactory(team=cls.youth, season=cls.season, jersey_number=3)
        PlayerlistFactory(
            team=cls.adults,
            season=cls.season,
            jersey_number=None,
            sideline_role=trainer,
        )
        # One row of a past season: not part of the current-season metrics.
        PlayerlistFactory(team=cls.adults, season=cls.older_season, jersey_number=9)
        cls.gameday = GamedayFactory(
            season=cls.season,
            league=cls.league,
            address="Sportpark Süd, Stadionallee 5, 86159 Augsburg",
        )
        # A draft at the same venue stays out of the public count.
        GamedayFactory(
            season=cls.season,
            league=cls.league,
            address="Sportpark Süd",
            status=Gameday.STATUS_DRAFT,
        )
        cls.game = Gameinfo.objects.create(
            gameday=cls.gameday,
            scheduled="10:00",
            field=1,
            officials=cls.youth,
            status=Gameinfo.STATUS_COMPLETED,
        )
        for team in (cls.adults, cls.youth):
            cls.game.gameresult_set.create(team=team)

    def test_the_team_page_links_to_the_club_profile(self):
        url = reverse("teamdetail", kwargs={"team_id": self.adults.pk})
        self.client.get(url)  # warm the process-wide caches
        with self.assertNumQueries(5):
            response = self.client.get(url)

        assert club_url(self.club) in response.content.decode()

    def test_the_club_page_is_public_and_shows_its_profile(self):
        self.client.get(club_url(self.club))  # warm the process-wide caches
        with self.assertNumQueries(CLUB_PAGE_QUERIES):
            response = self.client.get(club_url(self.club))

        assert response.status_code == 200
        content = response.content.decode()
        assert "Augsburg Centurions" in content
        assert_linked(content, "https://centurions.example")
        assert "BHV" in content
        assert "Bayerischer Verband" in content
        assert "Musterweg 1" in content
        assert "86150 Augsburg" in content
        assert "Deutschland" in content
        assert "Sportpark Süd" in content
        assert "Stadionallee 5" in content
        assert "86159 Augsburg" in content

    def test_a_guest_reads_the_page_with_every_rollout_switch_on(self):
        seed_rows()
        set_rollout(league="all", area="all", mode="on")

        self.client.get(club_url(self.club))  # warm the process-wide caches
        with self.assertNumQueries(CLUB_PAGE_QUERIES):
            response = self.client.get(club_url(self.club))

        assert response.status_code == 200
        assert "Augsburg Centurions" in response.content.decode()

    def test_an_unknown_slug_answers_404(self):
        self.client.get(
            reverse("club-detail", kwargs={"slug": "no-such-club"})
        )  # warm the process-wide caches
        with self.assertNumQueries(2):
            response = self.client.get(
                reverse("club-detail", kwargs={"slug": "no-such-club"})
            )

        assert response.status_code == 404

    def test_teams_section_links_every_team_to_its_current_season_roster(self):
        self.client.get(club_url(self.club))  # warm the process-wide caches
        with self.assertNumQueries(CLUB_PAGE_QUERIES):
            response = self.client.get(club_url(self.club))

        urls = [entry.roster_url for entry in response.context["team_entries"]]
        assert urls == [
            roster_url(self.adults, self.season),
            roster_url(self.adults_ii, self.season),
            roster_url(self.youth, self.season),
        ]
        content = response.content.decode()
        assert_linked(content, roster_url(self.youth, self.season))
        assert "U13" in content  # the category badge of the team

    def test_a_team_without_a_season_links_to_the_plain_roster(self):
        team = TeamFactory(
            name="AC Neu",
            description="Augsburg Centurions Neu",
            club=self.club,
            category=TeamCategory.WOMEN,
        )

        self.client.get(club_url(self.club))  # warm the process-wide caches
        with self.assertNumQueries(CLUB_PAGE_QUERIES):
            response = self.client.get(club_url(self.club))

        entries = {entry.team.pk: entry for entry in response.context["team_entries"]}
        assert entries[team.pk].season_id is None
        assert entries[team.pk].roster_url == roster_url(team)

    def test_metrics_count_referees_teams_players_sideline_gamedays_and_games(self):
        self.client.get(club_url(self.club))  # warm the process-wide caches
        with self.assertNumQueries(CLUB_PAGE_QUERIES):
            response = self.client.get(club_url(self.club))

        metrics = response.context["metrics"]
        assert metrics["referees"] == 0
        assert metrics["gamedays_hosted"] == 1
        assert metrics["games_played"] == 1
        rows = {row.key: row for row in response.context["category_rows"]}
        assert rows["adults"].teams == 2
        assert rows["adults"].players == 2
        assert rows["adults"].sideline == 1
        assert rows["adults"].officials == 1
        assert rows["youth"].teams == 1
        assert rows["youth"].players == 1
        assert rows["youth"].sideline == 0
        assert rows["youth"].officials == 1
        assert rows["women"].teams == 0
        assert rows["women"].officials == 0
        assert "unknown" not in rows
        content = response.content.decode()
        assert "Offizielle" in content

    def test_a_club_without_a_category_gets_an_extra_row(self):
        TeamFactory(
            name="AC Ohne",
            description="Augsburg Centurions Ohne",
            club=self.club,
            category="",
        )

        self.client.get(club_url(self.club))  # warm the process-wide caches
        with self.assertNumQueries(CLUB_PAGE_QUERIES):
            response = self.client.get(club_url(self.club))

        rows = {row.key: row for row in response.context["category_rows"]}
        assert rows["unknown"].teams == 1
        assert rows["unknown"].label == "Ohne Kategorie"

    def test_category_labels_follow_the_active_language(self):
        self.client.get(club_url(self.club))  # warm the process-wide caches
        with self.assertNumQueries(CLUB_PAGE_QUERIES):
            response = self.client.get(club_url(self.club), HTTP_ACCEPT_LANGUAGE="en")

        rows = {row.key: row for row in response.context["category_rows"]}
        assert [rows[key].label for key in ("adults", "women", "youth")] == [
            "Adults",
            "Women",
            "Youth",
        ]

    def test_the_page_shows_no_personal_player_data_to_guests(self):
        self.client.get(club_url(self.club))  # warm the process-wide caches
        with self.assertNumQueries(CLUB_PAGE_QUERIES):
            response = self.client.get(club_url(self.club))

        content = response.content.decode()
        assert "7777777" not in content
        assert "Fia" not in content
        assert "Female" not in content
        assert "Passnummer" not in content

    def test_addresses_hide_empty_lines(self):
        club = ClubFactory(
            name="Wien Warriors",
            country="Österreich",
            venue_country="Österreich",
        )

        self.client.get(club_url(club))  # warm the process-wide caches
        with self.assertNumQueries(4):
            response = self.client.get(club_url(club))

        assert response.context["club_address_lines"] == ["Österreich"]
        assert response.context["venue_address_lines"] == ["Österreich"]

    def test_a_club_whose_teams_have_no_season_shows_no_season(self):
        club = ClubFactory(name="Frischer Verein")
        TeamFactory(
            name="FV Eins",
            description="Frischer Verein Eins",
            club=club,
            category=TeamCategory.ADULTS,
        )

        self.client.get(club_url(club))  # warm the process-wide caches
        with self.assertNumQueries(6):
            response = self.client.get(club_url(club))

        assert response.context["club_season"] is None
        assert response.context["team_entries"][0].season_id is None

    def test_a_gameday_matches_the_venue_name_alone_or_the_street_alone(self):
        name_club = ClubFactory(
            name="Waldstadion Verein", venue_name="Waldstadion Nord"
        )
        GamedayFactory(
            season=self.season, league=self.league, address="Waldstadion Nord, Tor 3"
        )
        self.client.get(club_url(name_club))  # warm the process-wide caches
        with self.assertNumQueries(5):
            response = self.client.get(club_url(name_club))
        assert response.context["metrics"]["gamedays_hosted"] == 1

        street_club = ClubFactory(
            name="Birkenallee Verein", venue_street="Birkenallee 9"
        )
        GamedayFactory(
            season=self.season, league=self.league, address="Birkenallee 9, 12345 Stadt"
        )
        self.client.get(club_url(street_club))  # warm the process-wide caches
        with self.assertNumQueries(5):
            response = self.client.get(club_url(street_club))
        assert response.context["metrics"]["gamedays_hosted"] == 1

    def test_an_empty_club_renders_its_empty_states(self):
        club = ClubFactory(name="Frischer Verein")

        self.client.get(club_url(club))  # warm the process-wide caches
        with self.assertNumQueries(4):
            response = self.client.get(club_url(club))

        assert response.status_code == 200
        content = response.content.decode()
        assert "Frischer Verein" in content
        assert response.context["team_entries"] == []
        assert response.context["club_address_lines"] == []
        assert response.context["venue_address_lines"] == []
        metrics = response.context["metrics"]
        assert metrics == {
            "referees": 0,
            "players": 0,
            "gamedays_hosted": 0,
            "games_played": 0,
        }

    def test_query_count_does_not_grow_with_more_teams_or_roster_rows(self):
        self.client.get(club_url(self.club))  # warm the process-wide caches
        with self.assertNumQueries(CLUB_PAGE_QUERIES):
            self.client.get(club_url(self.club))

        registration = SeasonLeagueTeamFactory(
            season=self.season, league=LeagueFactory(name="Extra Liga"), teams=[]
        )
        for index in range(5):
            team = TeamFactory(
                name=f"AC Extra {index}",
                description=f"Augsburg Centurions Extra {index}",
                club=self.club,
                category=TeamCategory.WOMEN,
            )
            registration.teams.add(team)
            PlayerlistFactory(team=team, season=self.season, jersey_number=index)
            Official.objects.create(
                first_name=f"Extra{index}",
                last_name=f"Ref{index}",
                team=team,
            )

        self.client.get(club_url(self.club))  # warm the process-wide caches
        with self.assertNumQueries(CLUB_PAGE_QUERIES):
            self.client.get(club_url(self.club))


class ClubRefereeListTest(TestCase):
    """The club page's referee list: grouped by team, masked per team."""

    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        w = cls.w
        cls.club = w.club_a
        cls.team_x = w.x
        cls.team_y = w.y
        cls.other_team = w.z
        cls.ref_x = Official.objects.create(
            first_name="Anna",
            last_name="Alpha",
            team=cls.team_x,
            external_id="7001",
        )
        cls.ref_x2 = Official.objects.create(
            first_name="Berta", last_name="Beta", team=cls.team_x
        )
        cls.ref_y = Official.objects.create(
            first_name="Cara", last_name="Gamma", team=cls.team_y
        )
        cls.ref_other = Official.objects.create(
            first_name="Dora", last_name="Delta", team=cls.other_team
        )
        cls.manager = w.user_with(
            "ref-club-manager", preset="CLUB_MANAGER", club=cls.club
        ).user
        cls.other_manager = w.user_with(
            "ref-other-club-manager", preset="CLUB_MANAGER", club=w.club_b
        ).user
        cls.team_manager = w.user_with(
            "ref-team-manager", preset="TEAM_MANAGER", team=cls.team_x
        ).user
        cls.league_admin = w.user_with(
            "ref-league-admin", preset="LEAGUE_ADMIN", league=w.a
        ).user
        cls.coordinator = w.user_with(
            "ref-coordinator", preset="OFFICIALS_COORDINATOR"
        ).user
        cls.staff = User.objects.create_user("ref-staff", is_staff=True)
        cls.regular = User.objects.create_user("ref-regular")

    def setUp(self):
        pin_request_path_caches()

    def url(self, club=None):
        return club_url(club or self.club)

    def officials_on(self):
        set_rollout(league="all", area="officials", mode="on")

    def names(self, content):
        return {
            "x": "Alpha, Anna" in content,
            "x_masked": "A****, A****" in content,
            "y": "Gamma, Cara" in content,
            "y_masked": "G****, C****" in content,
            "other": "Delta, Dora" in content,
        }

    # query-assertion-exempt: masking outcome per actor; the page budget is pinned below
    def test_anonymous_sees_no_referee_section(self):
        self.client.get(self.url())  # warm the process-wide caches
        with self.assertNumQueries(13):
            response = self.client.get(self.url())

        assert response.status_code == 200
        assert response.context["referee_groups"] == []
        assert response.context["can_view_referees"] is False
        assert response.context["metrics"]["referees"] == 0
        content = response.content.decode()
        assert "Anna Alpha" not in content
        assert "Alpha, Anna" not in content
        assert "A****" not in content
        assert "Offizielle des Vereins" not in content
        assert "Zuweisen" not in content

    # query-assertion-exempt: masking outcome per actor; the page budget is pinned below
    def test_staff_legacy_off_sees_unmasked_names(self):
        self.client.force_login(self.staff)
        pin_request_path_caches()
        content = self.client.get(self.url()).content.decode()
        assert "Alpha, Anna" in content
        assert "Gamma, Cara" in content
        assert "Delta, Dora" not in content
        assert "A****, A****" not in content

    # query-assertion-exempt: masking outcome per actor; the page budget is pinned below
    def test_on_unmasks_per_team_for_team_manager_club_manager_and_league_admin(self):
        self.officials_on()
        for user, expected in (
            (self.team_manager, {"x": True, "y": False}),
            (self.manager, {"x": True, "y": True}),
            (self.league_admin, {"x": True, "y": True}),
            (self.coordinator, {"x": True, "y": True}),
            (self.other_manager, None),
            (self.regular, None),
        ):
            self.client.force_login(user)
            pin_request_path_caches()
            response = self.client.get(self.url())
            content = response.content.decode()
            if expected is None:
                assert response.context["can_view_referees"] is False
                assert "Alpha, Anna" not in content
                assert "A****" not in content
                assert "Gamma, Cara" not in content
                assert "G****" not in content
                continue
            shown = self.names(content)
            assert shown["x"] is expected["x"], user
            assert shown["y"] is expected["y"], user
            assert shown["x_masked"] is (not expected["x"]), user
            assert shown["y_masked"] is (not expected["y"]), user
            assert shown["other"] is False, user

    # query-assertion-exempt: masking outcome per actor; the page budget is pinned below
    def test_shadow_keeps_the_legacy_mask_and_records_the_teams(self):
        set_rollout(league="all", area="officials", mode="shadow")
        self.client.force_login(self.manager)
        pin_request_path_caches()
        content = self.client.get(self.url()).content.decode()
        assert "Alpha, Anna" not in content
        assert "A****, A****" in content

    # query-assertion-exempt: page budget pinned by the flat-query test below
    @override_settings(AUTHZ_CONTEXT=False)
    def test_query_count_is_flat_with_more_teams_and_referees(self):
        self.officials_on()
        self.client.force_login(self.manager)
        pin_request_path_caches()
        self.client.get(self.url())  # warm the process-wide caches
        with self.assertNumQueries(18):
            self.client.get(self.url())

        extra_team = TeamFactory(
            name="Ref Extra Team",
            description="Ref Extra Team",
            club=self.club,
            category=TeamCategory.WOMEN,
        )
        for index in range(6):
            Official.objects.create(
                first_name=f"Extra{index}",
                last_name=f"Ref{index}",
                team=extra_team,
            )
        self.client.force_login(self.manager)
        pin_request_path_caches()
        self.client.get(self.url())  # warm the process-wide caches
        with self.assertNumQueries(18):
            self.client.get(self.url())

    # query-assertion-exempt: template shape; the page budget is pinned above
    def test_empty_referee_section_renders_its_empty_state(self):
        club = ClubFactory(name="Keine Schiris")
        self.client.force_login(self.staff)
        response = self.client.get(club_url(club))
        assert response.status_code == 200
        assert response.context["referee_groups"] == []
        assert response.context["can_view_referees"] is True
        assert "Noch keine Schiedsrichter" in response.content.decode()

    # query-assertion-exempt: conditional management UI; the page budget is pinned above
    def test_only_club_managers_get_the_reassign_form_and_unlinked_flag(self):
        set_rollout(league="all", area="gamedays", mode="on")
        self.client.force_login(self.manager)
        content = self.client.get(self.url()).content.decode()
        assert (
            reverse("club-referee-reassign", kwargs={"slug": self.club.slug}) in content
        )
        assert 'name="team_id"' in content
        assert "B****, B****" in content  # area officials is off: legacy mask
        assert "Nicht mit Moodle verknüpft" in content

        self.client.force_login(self.regular)
        content = self.client.get(self.url()).content.decode()
        assert (
            reverse("club-referee-reassign", kwargs={"slug": self.club.slug})
            not in content
        )
        assert "Nicht mit Moodle verknüpft" not in content
        assert "Alpha, Anna" not in content


class ClubDetailFeedbackTest(TestCase):
    """The verification feedback on the club detail page."""

    @classmethod
    def setUpTestData(cls):
        cls.club = ClubFactory(
            name="Feedback Verein",
            email="info@example.org",
            facebook="https://facebook.com/feedback",
            instagram="https://instagram.com/feedback",
            youtube="https://youtube.com/feedback",
        )
        cls.league = LeagueFactory(name="Kreisliga")
        cls.season = SeasonFactory(name="2031")
        cls.season.slug = "2031"
        cls.season.save()
        cls.team = TeamFactory(
            name="FV Herren",
            description="Feedback Verein Herren",
            club=cls.club,
            category=TeamCategory.ADULTS,
        )
        cls.other_team = TeamFactory(
            name="FV Damen",
            description="Feedback Verein Damen",
            club=cls.club,
            category=TeamCategory.WOMEN,
        )
        SeasonLeagueTeamFactory(
            season=cls.season,
            league=cls.league,
            teams=[cls.team, cls.other_team],
        )
        cls.gameday = GamedayFactory(
            season=cls.season, league=cls.league, name="Feedback Spieltag"
        )
        cls.game = GameinfoFactory(
            gameday=cls.gameday,
            officials=cls.team,
            status="1. Halbzeit",
            stage="Gruppe",
        )
        GameresultFactory(gameinfo=cls.game, team=cls.team, fh=7, sh=6, isHome=True)
        GameresultFactory(
            gameinfo=cls.game, team=cls.other_team, fh=3, sh=2, isHome=False
        )
        f1 = OfficialLicense.objects.create(name="F1")
        f2 = OfficialLicense.objects.create(name="F2")
        today = date.today()
        cls.ref_f2 = Official.objects.create(
            first_name="Berta", last_name="Beta", team=cls.team
        )
        cls.ref_f1 = Official.objects.create(
            first_name="Anna", last_name="Alpha", team=cls.team
        )
        cls.ref_expired = Official.objects.create(
            first_name="Clara", last_name="Gamma", team=cls.team
        )
        OfficialLicenseHistory.objects.create(
            official=cls.ref_f2, license=f2, created_at=today
        )
        OfficialLicenseHistory.objects.create(
            official=cls.ref_f1, license=f1, created_at=today
        )
        OfficialLicenseHistory.objects.create(
            official=cls.ref_expired,
            license=f2,
            created_at=today - timedelta(days=400),
        )
        cls.staff = User.objects.create_user("feedback-staff", is_staff=True)

    # query-assertion-exempt: page content outcome; page budget pinned in ClubDetailTest
    def test_contact_fields_team_fallbacks_and_league_badges(self):
        response = self.client.get(club_url(self.club))
        content = response.content.decode()

        assert "mailto:info@example.org" in content
        assert "https://facebook.com/feedback" in content
        assert "https://instagram.com/feedback" in content
        assert "https://youtube.com/feedback" in content
        assert "Feedback Verein Herren" in content
        assert "Feedback Verein Damen" in content
        entries = {entry.team.pk: entry for entry in response.context["team_entries"]}
        assert [league.name for league in entries[self.team.pk].leagues] == [
            "Kreisliga"
        ]
        assert "Kreisliga" in content
        assert "Erwachsene" in content
        assert "Spielende" in content
        assert response.context["metrics"]["players"] == 0

    # query-assertion-exempt: page content outcome; page budget pinned in ClubDetailTest
    def test_live_games_show_scores_and_full_liveticker_link(self):
        response = self.client.get(club_url(self.club))
        content = response.content.decode()

        cards = response.context["live_games"]
        assert len(cards) == 1
        assert cards[0].home_score == 13
        assert cards[0].away_score == 5
        expected_url = reverse(
            "liveticker-v2-game",
            kwargs={"gameday_id": self.gameday.pk, "game_id": self.game.pk},
        )
        assert cards[0].url == expected_url
        assert cards[0].home_name == "Feedback Verein Herren"
        assert cards[0].away_name == "Feedback Verein Damen"
        assert expected_url in content
        assert "13 : 5" in content
        assert "Feedback Verein Herren" in content
        assert "Feedback Verein Damen" in content

    # query-assertion-exempt: page content outcome; page budget pinned in ClubDetailTest
    def test_live_game_duplicate_brand_uses_descriptions_not_roman_ids(self):
        club = ClubFactory(name="Munich Spatzen")
        first = TeamFactory(
            name="Spatz", description="Munich Spatzen", club=club, category=""
        )
        second = TeamFactory(
            name="Spatz2", description="Munich Spatzen 2", club=club, category=""
        )
        gameday = GamedayFactory(
            season=self.season, league=self.league, name="Spatzen Spieltag"
        )
        game = GameinfoFactory(
            gameday=gameday,
            officials=first,
            status="1. Halbzeit",
            stage="Gruppe",
        )
        GameresultFactory(gameinfo=game, team=first, fh=1, sh=0, isHome=True)
        GameresultFactory(gameinfo=game, team=second, fh=0, sh=0, isHome=False)

        response = self.client.get(club_url(club))
        card = next(
            item for item in response.context["live_games"] if item.game_id == game.pk
        )

        assert card.home_name == "Munich Spatzen"
        assert card.away_name == "Munich Spatzen 2"
        assert "Munich Spatzen XX" not in response.content.decode()

    # query-assertion-exempt: page content outcome; page budget pinned in ClubDetailTest
    def test_live_game_prefers_a_teams_explicit_display_name(self):
        self.team.display_name = "Lions Herren"
        self.team.save()

        response = self.client.get(club_url(self.club))
        card = response.context["live_games"][0]

        assert card.home_name == "Lions Herren"
        assert card.away_name == "Feedback Verein Damen"

    # query-assertion-exempt: page content outcome; page budget pinned in ClubDetailTest
    def test_header_buttons_are_icon_buttons_with_desktop_labels(self):
        self.client.force_login(self.staff)
        response = self.client.get(club_url(self.club))
        content = response.content.decode()

        assert reverse("club-edit", kwargs={"slug": self.club.slug}) in content
        assert reverse("club-history", kwargs={"slug": self.club.slug}) in content
        assert "bi-pencil-square" in content
        assert "bi-clock-history" in content
        assert "btn-primary" in content
        assert "btn-secondary" in content
        assert "d-none d-md-inline" in content
        assert "Verein bearbeiten" in content
        assert "Verlauf" in content
        assert (
            reverse("team-leave-rename-create", kwargs={"team_id": self.team.pk})
            in content
        )
        assert "Team umbenennen oder verschieben" in content

    # query-assertion-exempt: page content outcome; page budget pinned in ClubDetailTest
    def test_referee_section_has_license_badges_sorting_and_profile_links(self):
        self.client.force_login(self.staff)
        response = self.client.get(club_url(self.club))
        content = response.content.decode()

        assert response.context["can_view_referees"] is True
        group = next(
            group
            for group in response.context["referee_groups"]
            if group.team.pk == self.team.pk
        )
        assert [ref.official_id for ref in group.referees] == [
            self.ref_f1.pk,
            self.ref_f2.pk,
            self.ref_expired.pk,
        ]
        assert group.referees[0].display_name == "Alpha, Anna"
        assert group.referees[0].license == "F1"
        assert group.referees[0].is_valid is True
        assert group.referees[1].is_valid is True
        assert group.referees[2].license == "F2"
        assert group.referees[2].is_valid is False
        stats = {stat.key: stat.count for stat in group.stats}
        assert stats == {
            "total": 2,
            "F1": 1,
            "F2": 1,
            "F3": 0,
            "F4": 0,
            "no_license": 0,
        }
        assert group.total == 2
        assert (
            reverse(
                "view-officials-profile-gamelist",
                kwargs={"pk": self.ref_f1.pk, "season": 2031},
            )
            in content
        )
        assert "gültig bis" in content
        assert "abgelaufen am" in content
        assert "bg-primary" in content
        assert "bg-danger" in content
        assert "Zuweisen" in content
        assert "Alpha, Anna" in content

    # query-assertion-exempt: page content outcome; page budget pinned in ClubDetailTest
    def test_license_that_has_not_started_is_not_called_expired(self):
        OfficialLicenseHistory.objects.filter(official=self.ref_expired).update(
            created_at=date(2099, 1, 1)
        )
        self.client.force_login(self.staff)
        content = self.client.get(club_url(self.club)).content.decode()

        assert "F2 · gültig ab 01.01.2099" in content
        assert "abgelaufen am" not in content

    # query-assertion-exempt: page content outcome; page budget pinned in ClubDetailTest
    def test_anonymous_sees_metric_but_no_referee_section(self):
        response = self.client.get(club_url(self.club))
        content = response.content.decode()

        assert response.context["metrics"]["referees"] == 2
        assert response.context["can_view_referees"] is False
        assert "Alpha, Anna" not in content
        assert "Offizielle des Vereins" not in content
        assert "Zuweisen" not in content
        assert "Team umbenennen oder verschieben" not in content

    # query-assertion-exempt: page budget pinned in ClubDetailTest
    def test_dummy_team_is_hidden_from_a_real_club_page(self):
        dummy_team = TeamFactory(
            name="Dummy Club Team",
            description="Dummy Club Team",
            club=self.club,
            location="dummy",
        )
        self.client.get(club_url(self.club))  # warm the process-wide caches
        response = self.client.get(club_url(self.club))
        entries = {entry.team.pk for entry in response.context["team_entries"]}
        assert dummy_team.pk not in entries
        assert "Dummy Club Team" not in response.content.decode()

    # query-assertion-exempt: 404 outcome, no page payload rendered
    def test_dummy_club_page_is_not_found(self):
        dummy = ClubFactory(name="dummy", slug="dummy")
        self.client.get(club_url(dummy))  # warm the process-wide caches
        with self.assertNumQueries(2):
            response = self.client.get(club_url(dummy))
        assert response.status_code == 404


class ClubDetailRound2FeedbackTest(TestCase):
    """Navigation, linked profile/lists/badges and referee filters."""

    @classmethod
    def setUpTestData(cls):
        cls.association = AssociationFactory(abbr="BHV", name="Bayerischer Verband")
        cls.club = ClubFactory(
            name="Runde Zwei Verein",
            association=cls.association,
            homepage="https://runde-zwei.example",
            email="info@runde-zwei.example",
            facebook="https://facebook.example/rzv",
            instagram="https://instagram.example/rzv",
            youtube="https://youtube.example/rzv",
            street="Musterweg 1",
            postal_code="86150",
            city="Augsburg",
            country="Deutschland",
            venue_name="Sportpark Süd",
            venue_street="Stadionallee 5",
            venue_postal_code="86159",
            venue_city="Augsburg",
            venue_country="Deutschland",
            venue_latitude=Decimal("48.994882"),
            venue_longitude=Decimal("8.378030"),
        )
        cls.league = LeagueFactory(name="Runde Liga")
        cls.season = SeasonFactory(name="2032")
        cls.season.slug = "2032"
        cls.season.save()
        cls.team = TeamFactory(
            name="RZV Herren",
            description="Runde Zwei Herren",
            club=cls.club,
            category=TeamCategory.ADULTS,
        )
        cls.other_team = TeamFactory(
            name="RZV Damen",
            description="Runde Zwei Damen",
            club=cls.club,
            category=TeamCategory.WOMEN,
        )
        SeasonLeagueTeamFactory(
            season=cls.season,
            league=cls.league,
            teams=[cls.team, cls.other_team],
        )
        cls.gameday = GamedayFactory(
            season=cls.season,
            league=cls.league,
            name="Runde Spieltag",
            address="Sportpark Süd, Stadionallee 5, 86159 Augsburg",
            status=Gameday.STATUS_PUBLISHED,
        )
        cls.other_gameday = GamedayFactory(
            season=cls.season,
            league=cls.league,
            name="Auswärts",
            address="Andere Halle",
            status=Gameday.STATUS_PUBLISHED,
        )
        cls.draw_gameday = GamedayFactory(
            season=cls.season,
            league=cls.league,
            name="Unentschieden",
            address="Andere Halle",
            status=Gameday.STATUS_PUBLISHED,
        )
        cls.draft_gameday = GamedayFactory(
            season=cls.season,
            league=cls.league,
            name="Entwurf",
            address="Sportpark Süd",
            status=Gameday.STATUS_DRAFT,
        )
        cls.win_game = GameinfoFactory(
            gameday=cls.gameday,
            officials=cls.team,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Gruppe",
        )
        GameresultFactory(gameinfo=cls.win_game, team=cls.team, fh=7, sh=0, isHome=True)
        GameresultFactory(
            gameinfo=cls.win_game, team=cls.other_team, fh=0, sh=0, isHome=False
        )
        cls.loss_game = GameinfoFactory(
            gameday=cls.other_gameday,
            officials=cls.team,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Gruppe",
        )
        GameresultFactory(
            gameinfo=cls.loss_game, team=cls.team, fh=0, sh=0, isHome=False
        )
        GameresultFactory(
            gameinfo=cls.loss_game, team=cls.other_team, fh=6, sh=0, isHome=True
        )
        cls.draw_game = GameinfoFactory(
            gameday=cls.draw_gameday,
            officials=cls.team,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Gruppe",
        )
        GameresultFactory(
            gameinfo=cls.draw_game, team=cls.team, fh=3, sh=0, isHome=True
        )
        GameresultFactory(
            gameinfo=cls.draw_game, team=cls.other_team, fh=3, sh=0, isHome=False
        )
        f1 = OfficialLicense.objects.create(name="F1")
        f2 = OfficialLicense.objects.create(name="F2")
        today = date.today()
        cls.ref_f1 = Official.objects.create(
            first_name="Anna", last_name="Alpha", team=cls.team
        )
        cls.ref_expired = Official.objects.create(
            first_name="Berta", last_name="Beta", team=cls.team
        )
        cls.ref_none = Official.objects.create(
            first_name="Clara", last_name="Gamma", team=cls.team
        )
        OfficialLicenseHistory.objects.create(
            official=cls.ref_f1, license=f1, created_at=today
        )
        OfficialLicenseHistory.objects.create(
            official=cls.ref_expired,
            license=f2,
            created_at=today - timedelta(days=400),
        )
        cls.staff = User.objects.create_user("round2-staff", is_staff=True)

    def get_club(self):
        return self.client.get(club_url(self.club))

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in ClubDetailTest
    def test_club_page_uses_dashboard_layout_team_cards_and_gameday_section(self):
        response = self.get_club()
        content = response.content.decode()

        assert content.index("td-clubnav") < content.index("td-hero")
        assert content.index("td-club-profile") < content.index("td-club-figures-title")
        assert "td-hero" in content
        assert "td-hero--plain" in content
        assert "bi-diagram-3" in content
        assert "bi-house-door" in content
        assert '<span class="td-badge">BHV</span>' not in content
        assert "td-metrics" in content
        assert "td-metric--link" in content
        assert "td-metric__hint" in content
        assert "td-team-grid" in content
        assert "td-team-card" in content
        assert "td-gameday-grid" in content
        assert "td-badge--muted" in content
        gamedays = response.context["gamedays"]
        assert gamedays["gameday_count"] == 3
        assert gamedays["last"]["gameday_name"] in content
        assert gamedays["all_url"] == reverse(
            "club-season-games", kwargs={"slug": self.club.slug}
        )

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in ClubDetailTest
    def test_navigation_and_linked_profile_addresses_and_metric_cards(self):
        self.get_club()  # warm the process-wide caches
        response = self.get_club()
        content = response.content.decode()

        assert "Vereinsnavigation" in content
        assert "td-clubnav" in content
        assert "bi-house-door" in content
        assert club_url(self.club) in content
        assert (
            f"/club/{self.other_team.club.slug}/team/{self.other_team.pk}/list/"
            in content
        )
        assert "rounded-pill" in content
        assert_linked(content, "https://runde-zwei.example")
        assert "mailto:info@runde-zwei.example" in content
        assert "https://facebook.example/rzv" in content
        assert "https://instagram.example/rzv" in content
        assert "https://youtube.example/rzv" in content

        club_line = "Musterweg 1, 86150 Augsburg, Deutschland"
        venue_line = "Sportpark Süd, Stadionallee 5, 86159 Augsburg, Deutschland"
        assert response.context["club_address"] == club_line
        assert response.context["venue_address"] == venue_line
        assert (
            f"https://www.openstreetmap.org/search?query={quote_plus(club_line)}"
            in content
        )
        assert (
            f"https://www.openstreetmap.org/search?query={quote_plus(venue_line)}"
            in content
        )
        assert f">{club_line}</a>" in content
        assert f">{venue_line}</a>" in content
        assert (
            reverse("club-venue-gamedays", kwargs={"slug": self.club.slug}) in content
        )
        assert reverse("club-season-games", kwargs={"slug": self.club.slug}) in content
        assert (
            reverse("view-officials-list-for-team", kwargs={"pk": self.team.pk})
            in content
        )
        assert (
            reverse("view-officials-list-for-team", kwargs={"pk": self.other_team.pk})
            in content
        )
        assert "Offizielle" in content
        venue_map = response.context["venue_map"]
        assert venue_map["latitude"] == 48.994882
        assert venue_map["longitude"] == 8.37803
        assert venue_map["embed_url"].startswith(
            "https://www.openstreetmap.org/export/embed.html?"
        )
        assert "marker=48.994882,8.378030" in venue_map["embed_url"]
        assert "layer=mapnik" in venue_map["embed_url"]
        assert "bbox=" in venue_map["embed_url"]
        assert "https://www.openstreetmap.org/?mlat=48.994882&mlon=8.378030" in (
            venue_map["url"]
        )
        assert "openstreetmap.org/export/embed.html" in content
        assert 'class="card venue-osm-card' in content
        assert "data-venue-map-frame" in content
        assert "data-src=" in content
        assert 'height="320"' in content
        assert 'loading="lazy"' not in content
        assert content.index('class="card venue-osm-card') > content.index(venue_line)

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in ClubDetailTest
    def test_league_badges_link_to_the_current_season_table(self):
        response = self.get_club()
        content = response.content.decode()
        entries = {entry.team.pk: entry for entry in response.context["team_entries"]}
        badge = entries[self.team.pk].leagues[0]
        expected = reverse(
            LEAGUE_TABLE_OVERALL_TABLE_BY_SLUG_AND_LEAGUE,
            kwargs={"league": self.league.slug, "season": self.season.slug},
        )
        assert badge.name == "Runde Liga"
        assert badge.url == expected
        assert f'href="{expected}"' in content

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in ClubDetailTest
    def test_referee_cards_and_rows_expose_license_filter_attributes(self):
        self.client.force_login(self.staff)
        response = self.get_club()
        content = response.content.decode()

        group = next(
            group
            for group in response.context["referee_groups"]
            if group.team.pk == self.team.pk
        )
        assert [stat.key for stat in group.stats] == [
            "total",
            "F1",
            "F2",
            "F3",
            "F4",
            "no_license",
        ]
        by_id = {referee.official_id: referee for referee in group.referees}
        assert by_id[self.ref_f1.pk].license_key == "F1"
        assert by_id[self.ref_expired.pk].license_key == "F2"
        assert by_id[self.ref_expired.pk].is_valid is False
        assert by_id[self.ref_none.pk].license_key == "no_license"
        assert {stat.key: stat.count for stat in group.stats} == {
            "total": 1,
            "F1": 1,
            "F2": 0,
            "F3": 0,
            "F4": 0,
            "no_license": 1,
        }
        assert group.total == 1
        for key in ("total", "F1", "F2", "F3", "F4", "no_license"):
            assert f'data-referee-filter="{key}"' in content
        assert f'data-referee-group="{self.team.pk}"' in content
        assert 'data-referee-license="F1"' in content
        assert 'data-referee-license="F2"' in content
        assert 'data-referee-license="no_license"' in content
        assert 'aria-pressed="false"' in content
        assert "Offizielle des Vereins" in content
        assert (
            f'<a href="{reverse("view-officials-list-for-team", kwargs={"pk": self.team.pk})}">Runde Zwei Herren</a>'
            in content
        )
        assert "applyFilter(group" in content
        assert 'key === "total"' in content
        assert "current === key" in content
        assert "groups.forEach(function (other)" in content

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in ClubDetailTest
    def test_venue_gamedays_list_links_the_seasons_published_gamedays(self):
        self.client.get(reverse("club-venue-gamedays", kwargs={"slug": self.club.slug}))
        response = self.client.get(
            reverse("club-venue-gamedays", kwargs={"slug": self.club.slug})
        )
        content = response.content.decode()
        gameday = reverse("league-gameday-detail", kwargs={"pk": self.gameday.pk})
        assert response.status_code == 200
        assert [row.pk for row in response.context["gamedays"]] == [self.gameday.pk]
        assert gameday in content
        assert "Runde Spieltag" in content
        assert self.draft_gameday.name not in content
        assert "Auswärts" not in content
        assert content.count(f'href="{club_url(self.club)}"') >= 2
        assert "bi-arrow-left" in content

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in ClubDetailTest
    def test_season_games_list_groups_by_team_and_links_gameday_and_opponent(self):
        self.client.get(reverse("club-season-games", kwargs={"slug": self.club.slug}))
        response = self.client.get(
            reverse("club-season-games", kwargs={"slug": self.club.slug})
        )
        content = response.content.decode()
        groups = {group["team"].pk: group for group in response.context["team_games"]}
        assert set(groups) == {self.team.pk, self.other_team.pk}
        own_games = groups[self.team.pk]["games"]
        assert len(own_games) == 3
        expected_gamedays = {
            "Runde Spieltag": reverse(
                "league-gameday-detail", kwargs={"pk": self.gameday.pk}
            ),
            "Auswärts": reverse(
                "league-gameday-detail", kwargs={"pk": self.other_gameday.pk}
            ),
            "Unentschieden": reverse(
                "league-gameday-detail", kwargs={"pk": self.draw_gameday.pk}
            ),
        }
        assert {
            game["gameday_name"]: game["gameday_url"] for game in own_games
        } == expected_gamedays
        assert {game["gameday_name"]: game["outcome"] for game in own_games} == {
            "Runde Spieltag": "win",
            "Auswärts": "loss",
            "Unentschieden": "draw",
        }
        expected_opponent_url = reverse(
            ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
            kwargs={"pk": self.other_team.pk, "season_id": self.season.pk},
        )
        assert all(game["opponent_url"] == expected_opponent_url for game in own_games)
        assert (
            reverse("league-gameday-detail", kwargs={"pk": self.gameday.pk}) in content
        )
        assert (
            reverse("league-gameday-detail", kwargs={"pk": self.other_gameday.pk})
            in content
        )
        assert (
            reverse("league-gameday-detail", kwargs={"pk": self.draw_gameday.pk})
            in content
        )
        assert expected_opponent_url in content
        assert "Runde Zwei Herren" in content
        assert "Runde Zwei Damen" in content
        assert content.count(f'href="{club_url(self.club)}"') >= 2
        assert "bi-arrow-left" in content

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in ClubDetailTest
    def test_venue_gamedays_handles_missing_venue_and_missing_season(self):
        club_no_venue = ClubFactory(name="Ohne Spielort")
        response = self.client.get(
            reverse("club-venue-gamedays", kwargs={"slug": club_no_venue.slug})
        )
        assert response.status_code == 200
        assert response.context["gamedays"] == []

        club_no_season = ClubFactory(
            name="Spielort Ohne Saison", venue_name="Sportpark Süd"
        )
        response = self.client.get(
            reverse("club-venue-gamedays", kwargs={"slug": club_no_season.slug})
        )
        assert response.status_code == 200
        assert [row.pk for row in response.context["gamedays"]] == [self.gameday.pk]

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in ClubDetailTest
    def test_season_games_handles_empty_club_and_club_without_results(self):
        club_empty = ClubFactory(name="Leerer Verein")
        response = self.client.get(
            reverse("club-season-games", kwargs={"slug": club_empty.slug})
        )
        assert response.status_code == 200
        assert response.context["team_games"] == []

        club_no_games = ClubFactory(name="Verein Ohne Spiele")
        team = TeamFactory(
            name="VOS Herren",
            description="Verein Ohne Spiele Herren",
            club=club_no_games,
            category=TeamCategory.ADULTS,
        )
        season = SeasonFactory(name="2033")
        season.slug = "2033"
        season.save()
        SeasonLeagueTeamFactory(season=season, league=self.league, teams=[team])
        response = self.client.get(
            reverse("club-season-games", kwargs={"slug": club_no_games.slug})
        )
        assert response.status_code == 200
        assert response.context["season"] == season
        assert response.context["team_games"] == []

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in ClubDetailTest
    def test_live_games_with_missing_team_and_missing_side(self):
        missing_team_game = GameinfoFactory(
            gameday=self.gameday,
            officials=self.team,
            status="2. Halbzeit",
            stage="Gruppe",
        )
        GameresultFactory(
            gameinfo=missing_team_game, team=self.team, fh=2, sh=0, isHome=True
        )
        missing_team_game.gameresult_set.create(team=None, fh=0, sh=0, isHome=False)
        lone_result_game = GameinfoFactory(
            gameday=self.gameday,
            officials=self.team,
            status="1. Halbzeit",
            stage="Gruppe 2",
        )
        GameresultFactory(
            gameinfo=lone_result_game, team=self.team, fh=6, sh=0, isHome=True
        )

        response = self.get_club()
        cards = {card.game_id: card for card in response.context["live_games"]}
        assert cards[missing_team_game.pk].home_score == 2
        assert cards[missing_team_game.pk].away_score == 0
        assert cards[missing_team_game.pk].away_name == "—"
        assert cards[lone_result_game.pk].home_score == 6
        assert cards[lone_result_game.pk].away_score == 0
        assert cards[lone_result_game.pk].away_name == "—"
