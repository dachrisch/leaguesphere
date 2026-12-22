"""The public club detail page (#3241): profile, metrics and teams.

The page is a server-rendered public profile of one ``Club``: no login, no
personal player data, and one flat query count however many teams or roster
rows the club has.
"""

from html.parser import HTMLParser
from urllib.parse import urlsplit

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
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.models import Official
from roster.models import SidelineRole
from roster.tests.setup_factories.db_setup_roster import create_sideline_roles
from roster.tests.setup_factories.factories_roster import PlayerlistFactory

# One club page load: club, teams, season rows, season, officials, gamedays at
# the venue, games, roster aggregate, plus the site menu. Every test that
# renders a full club pins the same number: the page's cost is flat.
CLUB_PAGE_QUERIES = 9


def club_url(club):
    return reverse("club-detail", kwargs={"slug": club.slug})


def roster_url(team, season=None):
    if season is None:
        return reverse("roster-list", kwargs={"pk": team.pk})
    return reverse(
        "roster-list-for-season",
        kwargs={"pk": team.pk, "season_id": season.pk},
    )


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
        assert metrics["referees"] == 2
        assert metrics["gamedays_hosted"] == 1
        assert metrics["games_played"] == 1
        rows = {row.key: row for row in response.context["category_rows"]}
        assert rows["adults"].teams == 2
        assert rows["adults"].players == 2
        assert rows["adults"].sideline == 1
        assert rows["youth"].teams == 1
        assert rows["youth"].players == 1
        assert rows["youth"].sideline == 0
        assert rows["women"].teams == 0
        assert "unknown" not in rows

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
            "Men",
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
        with self.assertNumQueries(5):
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
        assert metrics == {"referees": 0, "gamedays_hosted": 0, "games_played": 0}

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
            "x": "Anna Alpha" in content,
            "x_masked": "A****A****" in content,
            "y": "Cara Gamma" in content,
            "y_masked": "C****G****" in content,
            "other": "Dora Delta" in content,
        }

    # query-assertion-exempt: masking outcome per actor; the page budget is pinned below
    def test_anonymous_sees_masked_names_grouped_by_team(self):
        self.client.get(self.url())  # warm the process-wide caches
        with self.assertNumQueries(8):
            response = self.client.get(self.url())

        assert response.status_code == 200
        groups = response.context["referee_groups"]
        assert [group.team.description for group in groups] == ["X", "Y"]
        assert [ref.display_name for ref in groups[0].referees] == [
            "A****A****",
            "B****B****",
        ]
        assert [ref.display_name for ref in groups[1].referees] == ["C****G****"]
        content = response.content.decode()
        assert "Anna Alpha" not in content
        assert "Cara Gamma" not in content
        assert "Dora Delta" not in content
        assert "A****A****" in content
        assert "C****G****" in content
        assert "X" in content and "Y" in content

    # query-assertion-exempt: masking outcome per actor; the page budget is pinned below
    def test_staff_legacy_off_sees_unmasked_names(self):
        self.client.force_login(self.staff)
        pin_request_path_caches()
        content = self.client.get(self.url()).content.decode()
        assert "Anna Alpha" in content
        assert "Cara Gamma" in content
        assert "Dora Delta" not in content
        assert "A****A****" not in content

    # query-assertion-exempt: masking outcome per actor; the page budget is pinned below
    def test_on_unmasks_per_team_for_team_manager_club_manager_and_league_admin(self):
        self.officials_on()
        for user, expected in (
            (self.team_manager, {"x": True, "y": False}),
            (self.manager, {"x": True, "y": True}),
            (self.league_admin, {"x": True, "y": True}),
            (self.coordinator, {"x": True, "y": True}),
            (self.other_manager, {"x": False, "y": False}),
            (self.regular, {"x": False, "y": False}),
        ):
            self.client.force_login(user)
            pin_request_path_caches()
            content = self.client.get(self.url()).content.decode()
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
        assert "Anna Alpha" not in content
        assert "A****A****" in content

    # query-assertion-exempt: page budget pinned by the flat-query test below
    @override_settings(AUTHZ_CONTEXT=False)
    def test_query_count_is_flat_with_more_teams_and_referees(self):
        self.officials_on()
        self.client.force_login(self.manager)
        pin_request_path_caches()
        self.client.get(self.url())  # warm the process-wide caches
        with self.assertNumQueries(13):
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
        with self.assertNumQueries(13):
            self.client.get(self.url())

    # query-assertion-exempt: template shape; the page budget is pinned above
    def test_empty_referee_section_renders_its_empty_state(self):
        club = ClubFactory(name="Keine Schiris")
        response = self.client.get(club_url(club))
        assert response.status_code == 200
        assert response.context["referee_groups"] == []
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
        assert "B****B****" in content  # area officials is off: legacy mask
        assert "Nicht mit Moodle verknüpft" in content

        self.client.force_login(self.regular)
        content = self.client.get(self.url()).content.decode()
        assert (
            reverse("club-referee-reassign", kwargs={"slug": self.club.slug})
            not in content
        )
        assert "Nicht mit Moodle verknüpft" not in content
        assert "Anna Alpha" not in content
