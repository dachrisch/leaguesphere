"""The public team dashboard at ``/club/<slug>/team/<pk>/list/season/<season>/``.

Public read with the roster guest masking rule; the roster tabs stay the
management surface for people allowed to edit. Every section (live ticker,
key figures, Officials tab, gamedays, standings) is filled for the
selected season.
"""

from datetime import date, timedelta
from http import HTTPStatus

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from access.models import SYSTEM, Grant
from access.service.rollout import seed_rows, set_rollout
from access.tests.world import World
from gamedays.models import (
    FlagFunRegistration,
    FlagFunRegistrationReferee,
    FlagFunRegistrationTeam,
    Gameday,
    Gameinfo,
    SeasonLeagueTeam,
    TeamCategory,
)
from gamedays.tests.setup_factories.factories import (
    AssociationFactory,
    ClubFactory,
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from league_table.models import LeagueRulesetTieBreak
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
    TieBreakStepFactory,
)
from officials.models import Official, OfficialLicense, OfficialLicenseHistory
from roster.constants import ROSTER_TEAM_GAMEDAYS_FOR_SEASON
from roster.models import SidelineRole
from roster.tests.setup_factories.db_setup_roster import create_sideline_roles
from roster.tests.setup_factories.factories_roster import PlayerlistFactory


def dashboard_url(team, season, club=None):
    club = club or team.club
    return reverse(
        "club-team-dashboard-season",
        kwargs={"slug": club.slug, "pk": team.pk, "season_id": season.pk},
    )


def dashboard_url_for_team(team, club=None):
    club = club or team.club
    return reverse("club-team-dashboard", kwargs={"slug": club.slug, "pk": team.pk})


class TeamDashboardFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        create_sideline_roles()
        cls.club = ClubFactory(
            name="Munich Spatzen",
            email="info@spatzen.example",
            homepage="https://spatzen.example",
        )
        cls.other_club = ClubFactory(name="Other Club")
        cls.league = LeagueFactory(name="Kreisliga", slug="kreisliga")
        cls.season = SeasonFactory(name="2026", slug="2026")
        cls.team = TeamFactory(
            name="Spatzen Herren",
            description="Munich Spatzen Herren",
            club=cls.club,
            category=TeamCategory.ADULTS,
        )
        cls.opponent = TeamFactory(
            name="Opponent",
            description="Other Club Herren",
            club=cls.other_club,
            category=TeamCategory.ADULTS,
        )
        SeasonLeagueTeamFactory(
            season=cls.season,
            league=cls.league,
            teams=[cls.team, cls.opponent],
        )
        cls.player = PlayerlistFactory(
            team=cls.team,
            season=cls.season,
            jersey_number=7,
            player__person__first_name="Mia",
            player__person__last_name="Muster",
            player__pass_number=7777777,
        )
        cls.trainer = PlayerlistFactory(
            team=cls.team,
            season=cls.season,
            jersey_number=None,
            sideline_role=SidelineRole.objects.get(name="Trainer"),
            player__person__first_name="Tina",
            player__person__last_name="Trainer",
        )
        cls.official = Official.objects.create(
            first_name="Olaf", last_name="Official", team=cls.team
        )
        license_f1 = OfficialLicense.objects.create(name="F1")
        OfficialLicenseHistory.objects.create(
            official=cls.official,
            license=license_f1,
            created_at=date.today() - timedelta(days=30),
        )
        cls.past_gameday = GamedayFactory(
            season=cls.season,
            league=cls.league,
            name="Spieltag Rückblick",
            date=date.today() - timedelta(days=14),
            address="Sportpark Süd",
        )
        past_game = GameinfoFactory(
            gameday=cls.past_gameday,
            officials=cls.team,
            status=Gameinfo.STATUS_COMPLETED,
            scheduled="11:00",
        )
        GameresultFactory(
            gameinfo=past_game, team=cls.team, fh=13, sh=7, pa=6, isHome=True
        )
        GameresultFactory(
            gameinfo=past_game, team=cls.opponent, fh=3, sh=3, pa=20, isHome=False
        )
        cls.future_gameday = GamedayFactory(
            season=cls.season,
            league=cls.league,
            name="Spieltag Ausblick",
            date=date.today() + timedelta(days=14),
            address="Auswärtsplatz",
        )
        future_game = GameinfoFactory(
            gameday=cls.future_gameday,
            officials=cls.opponent,
            status=Gameinfo.STATUS_PUBLISHED,
            scheduled="15:30",
        )
        GameresultFactory(gameinfo=future_game, team=cls.team, isHome=False)
        GameresultFactory(gameinfo=future_game, team=cls.opponent, isHome=True)
        cls.draft_gameday = GamedayFactory(
            season=cls.season,
            league=cls.league,
            name="Entwurf Spieltag",
            date=date.today() + timedelta(days=21),
            status=Gameday.STATUS_DRAFT,
        )
        draft_game = GameinfoFactory(
            gameday=cls.draft_gameday,
            officials=cls.team,
            status=Gameinfo.STATUS_PUBLISHED,
        )
        GameresultFactory(gameinfo=draft_game, team=cls.team, isHome=True)
        cls.staff = User.objects.create_user("dashboard-staff", is_staff=True)
        cls.outsider = User.objects.create_user("dashboard-outsider")

    def setUp(self):
        self.url = dashboard_url(self.team, self.season)


class TeamDashboardAccessTest(TeamDashboardFixture):
    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_anonymous_visitor_gets_the_public_dashboard_with_masked_roster(self):
        response = self.client.get(self.url)
        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "Munich Spatzen Herren" in content
        assert "Passnummer" not in content
        assert "7777777" not in content
        assert "Person hinzufügen" not in content
        assert "Spieler importieren" not in content

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_outsider_gets_the_masked_page_when_the_rosters_area_is_on(self):
        seed_rows()
        set_rollout(league="all", area="all", mode="on")
        self.client.force_login(self.outsider)
        pin_request_path_caches()
        response = self.client.get(self.url)
        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "Passnummer" not in content
        assert "7777777" not in content

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_staff_sees_roster_management_actions_and_pass_numbers(self):
        self.client.force_login(self.staff)
        pin_request_path_caches()
        response = self.client.get(self.url)
        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "Passnummer" in content
        assert "7777777" in content
        assert "Person hinzufügen" in content
        assert "Spieler importieren" in content

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_old_roster_urls_redirect_to_the_new_canonical_url(self):
        pin_request_path_caches()
        old_tests = [
            f"/roster/team/{self.team.pk}/list/season/{self.season.pk}/",
            f"/roster/team/{self.team.pk}/list/",
            f"/roster/team/{self.team.pk}/list/2026/",
        ]
        for old in old_tests:
            response = self.client.get(old)
            assert response.status_code == HTTPStatus.MOVED_PERMANENTLY
            assert response.url == self.url, old

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_wrong_club_slug_is_not_found(self):
        url = reverse(
            "club-team-dashboard-season",
            kwargs={
                "slug": self.other_club.slug,
                "pk": self.team.pk,
                "season_id": self.season.pk,
            },
        )
        response = self.client.get(url)
        assert response.status_code == HTTPStatus.NOT_FOUND

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_unknown_team_is_not_found(self):
        url = reverse(
            "club-team-dashboard-season",
            kwargs={"slug": self.club.slug, "pk": 999999, "season_id": self.season.pk},
        )
        response = self.client.get(url)
        assert response.status_code == HTTPStatus.NOT_FOUND

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_sg_team_resolves_under_a_member_club_slug(self):
        sg = TeamFactory(
            name="Spatzen SG",
            description="Spatzen SG",
            is_sg=True,
            club=None,
            category=TeamCategory.ADULTS,
        )
        sg.sg_clubs.set([self.club, self.other_club])
        SeasonLeagueTeam.objects.get(season=self.season, league=self.league).teams.add(
            sg
        )
        url = dashboard_url(sg, self.season, club=self.other_club)
        response = self.client.get(url)
        assert response.status_code == HTTPStatus.OK
        assert "Spatzen SG" in response.content.decode()

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_no_season_url_renders_the_current_season(self):
        url = reverse(
            "club-team-dashboard",
            kwargs={"slug": self.club.slug, "pk": self.team.pk},
        )
        response = self.client.get(url)
        assert response.status_code == HTTPStatus.OK
        assert response.context["season"] == self.season
        assert "Munich Spatzen Herren" in response.content.decode()

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_unknown_season_is_not_found(self):
        url = reverse(
            "club-team-dashboard-season",
            kwargs={"slug": self.club.slug, "pk": self.team.pk, "season_id": 999999},
        )
        assert self.client.get(url).status_code == HTTPStatus.NOT_FOUND

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_dummy_team_is_not_found(self):
        dummy = TeamFactory(location="dummy")
        url = reverse(
            "club-team-dashboard",
            kwargs={"slug": dummy.club.slug, "pk": dummy.pk},
        )
        assert self.client.get(url).status_code == HTTPStatus.NOT_FOUND

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_dummy_club_is_not_found(self):
        club = ClubFactory(name="dummy")
        team = TeamFactory(club=club)
        url = reverse(
            "club-team-dashboard",
            kwargs={"slug": club.slug, "pk": team.pk},
        )
        assert self.client.get(url).status_code == HTTPStatus.NOT_FOUND

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_dummy_club_slug_is_not_found_for_a_real_team(self):
        dummy = ClubFactory(name="dummy")
        url = reverse(
            "club-team-dashboard",
            kwargs={"slug": dummy.slug, "pk": self.team.pk},
        )
        assert self.client.get(url).status_code == HTTPStatus.NOT_FOUND


@override_settings(AUTHZ_CONTEXT=True)
class TeamDashboardRbacRosterReadTest(TeamDashboardFixture):
    """Roster-read masking follows the RBAC kernel when the area is on."""

    def setUp(self):
        super().setUp()
        seed_rows()
        set_rollout(league="all", area="all", mode="on")

    def _user(self, name, **grant):
        user = User.objects.create_user(name)
        Grant.objects.grant(user, by=SYSTEM, **grant)
        return user

    def _content(self, user):
        self.client.force_login(user)
        pin_request_path_caches()
        response = self.client.get(self.url)
        assert response.status_code == HTTPStatus.OK
        return response.content.decode()

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_a_roster_read_grant_sees_clear_names_and_pass_numbers(self):
        reader = self._user("roster-reader", action="roster.read", team=self.team)
        content = self._content(reader)
        assert "Mia" in content
        assert "Muster" in content
        assert "Passnummer" in content
        assert "7777777" in content
        assert "Person hinzufügen" not in content

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_a_team_manager_preset_sees_clear_names_and_edit_controls(self):
        manager = self._user("roster-manager", preset="TEAM_MANAGER", team=self.team)
        content = self._content(manager)
        assert "Mia" in content
        assert "Passnummer" in content
        assert "7777777" in content
        assert "Person hinzufügen" in content

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_a_roster_edit_only_grant_stays_masked(self):
        editor = self._user("roster-editor", action="roster.edit", team=self.team)
        content = self._content(editor)
        assert "Passnummer" not in content
        assert "7777777" not in content
        assert "Mia" not in content
        assert "Person hinzufügen" in content

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_staff_without_a_grant_is_masked_when_the_area_is_on(self):
        content = self._content(self.staff)
        assert "Passnummer" not in content
        assert "7777777" not in content
        assert "Mia" not in content

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_a_team_name_account_without_a_grant_is_masked_when_the_area_is_on(self):
        account = User.objects.create_user(self.team.name)
        content = self._content(account)
        assert "Passnummer" not in content
        assert "7777777" not in content

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_a_team_account_is_unmasked_when_the_area_is_off(self):
        set_rollout(league="all", area="rosters", mode="off")
        account = User.objects.create_user(self.team.name)
        content = self._content(account)
        assert "Passnummer" in content
        assert "7777777" in content


class TeamDashboardSectionsTest(TeamDashboardFixture):
    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_key_figures_are_scoped_to_the_team_and_season(self):
        response = self.client.get(self.url)
        metrics = response.context["metrics"]
        assert metrics["players"] == 1
        assert metrics["officials"] == 1
        assert metrics["gamedays"] == 2
        assert metrics["games_played"] == 1
        content = response.content.decode()
        assert "Spieler:innen" in content
        assert "Sideline-Personal" in content
        assert "Offizielle" in content

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_gamedays_split_into_upcoming_and_last_played(self):
        response = self.client.get(self.url)
        gamedays = response.context["gamedays"]
        assert [g["gameday_name"] for g in gamedays["upcoming"]] == [
            "Spieltag Ausblick"
        ]
        assert "Entwurf Spieltag" not in response.content.decode()
        assert gamedays["last"]["gameday_name"] == "Spieltag Rückblick"
        assert gamedays["last"]["games"][0]["outcome"] == "win"
        assert gamedays["last"]["games"][0]["own_score"] == 20
        assert gamedays["last"]["games"][0]["opponent_score"] == 6

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_live_ticker_only_shows_the_teams_live_games(self):
        response = self.client.get(self.url)
        assert response.context["live_games"] == []
        live_gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            name="Live Spieltag",
            date=date.today(),
        )
        live_game = GameinfoFactory(
            gameday=live_gameday,
            officials=self.team,
            status="1. Halbzeit",
        )
        GameresultFactory(gameinfo=live_game, team=self.team, fh=13, sh=0, isHome=True)
        GameresultFactory(
            gameinfo=live_game, team=self.opponent, fh=5, sh=0, isHome=False
        )
        response = self.client.get(self.url)
        assert len(response.context["live_games"]) == 1
        card = response.context["live_games"][0]
        assert card.home_score == 13
        assert card.away_score == 5
        expected_link = reverse(
            "liveticker-v2-game",
            kwargs={"gameday_id": live_gameday.pk, "game_id": live_game.pk},
        )
        assert expected_link in response.content.decode()

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_a_stale_live_game_from_the_past_is_not_shown(self):
        stale_gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            name="Gundbach Bowl I",
            date=date(2022, 4, 23),
        )
        stale_game = GameinfoFactory(
            gameday=stale_gameday,
            officials=self.team,
            status="2. Halbzeit",
        )
        GameresultFactory(gameinfo=stale_game, team=self.team, fh=14, sh=7, isHome=True)
        GameresultFactory(
            gameinfo=stale_game, team=self.opponent, fh=0, sh=0, isHome=False
        )

        response = self.client.get(self.url)

        assert response.context["live_games"] == []
        assert "Gundbach Bowl I" not in response.content.decode()

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_standings_show_the_team_position_and_full_table_link(self):
        config = LeagueSeasonConfigFactory(league=self.league, season=self.season)
        config.leagues_for_league_points.add(self.league)
        for order, key in enumerate(("win_quotient", "name_ascending"), start=1):
            LeagueRulesetTieBreak.objects.get_or_create(
                ruleset=config.ruleset,
                step=TieBreakStepFactory(key=key),
                defaults={
                    "order": order,
                    "sort_order": "ascending" if order == 2 else "descending",
                },
            )
        response = self.client.get(self.url)
        tables = response.context["standings"]
        assert len(tables) == 1
        rows = tables[0]["rows"]
        assert rows[0]["rank"] == 1
        assert rows[0]["team_id"] == self.team.pk
        assert rows[0]["is_own"] is True
        content = response.content.decode()
        assert "Kreisliga" in content
        table_url = reverse(
            "league-table-overall-table-by-slug-and-table",
            kwargs={"league": self.league.slug, "season": self.season.slug},
        )
        assert table_url in content

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_officials_tab_shows_table_and_officiated_games_only_when_logged_in(self):
        gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            name="Geleiteter Spieltag",
            date=date.today() - timedelta(days=3),
        )
        game = GameinfoFactory(gameday=gameday, officials=self.team)
        GameresultFactory(gameinfo=game, team=self.team, isHome=True)
        GameresultFactory(gameinfo=game, team=self.opponent, isHome=False)

        anonymous = self.client.get(self.url)
        assert len(anonymous.context["officials"]["officials_list"]) == 1
        assert "Olaf" not in anonymous.content.decode()
        assert "Geleitete Spiele" not in anonymous.content.decode()

        self.client.force_login(self.outsider)
        pin_request_path_caches()
        logged_in = self.client.get(self.url)
        content = logged_in.content.decode()
        officials_section_url = reverse(
            "view-officials-officiated-games-team-dashboard",
            kwargs={"pk": self.team.pk, "season": 2026},
        )
        # The officiated-games table is lazy-loaded via the fragment endpoint
        # (#3472), so the initial page load stays flat: no "Geleitete Spiele"
        # in the initial HTML, but the section URL is present.
        assert "Geleitete Spiele" not in content
        assert officials_section_url in content
        # The fragment endpoint carries the table.
        fragment = self.client.get(officials_section_url)
        assert fragment.status_code == 200
        assert "Geleitete Spiele" in fragment.content.decode()
        assert "Geleiteter Spieltag" in fragment.content.decode()
        assert "Olaf" not in fragment.content.decode()

        self.client.force_login(self.staff)
        staff_response = self.client.get(self.url)
        assert "Olaf" in staff_response.content.decode()

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_club_contact_section_is_not_rendered(self):
        response = self.client.get(self.url)
        content = response.content.decode()
        assert "Verein &amp; Kontakt" not in content
        assert "mailto:info@spatzen.example" not in content
        assert "https://spatzen.example" not in content
        assert "contact" not in response.context
        assert reverse("club-detail", kwargs={"slug": self.club.slug}) in content

    def test_page_query_count_is_flat(self):
        self.client.get(self.url)
        pin_request_path_caches()
        with self.assertNumQueries(28):
            response = self.client.get(self.url)
        assert response.status_code == HTTPStatus.OK

    def test_page_query_count_does_not_grow_with_more_rows(self):
        for index in range(5):
            PlayerlistFactory(
                team=self.team,
                season=self.season,
                jersey_number=20 + index,
            )
        Official.objects.create(
            first_name="Extra", last_name="Official", team=self.team
        )
        extra_gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            name="Zusatz Spieltag",
            date=date.today() + timedelta(days=28),
        )
        extra_game = GameinfoFactory(gameday=extra_gameday, officials=self.team)
        GameresultFactory(gameinfo=extra_game, team=self.team, isHome=True)
        GameresultFactory(gameinfo=extra_game, team=self.opponent, isHome=False)
        self.client.get(self.url)
        pin_request_path_caches()
        with self.assertNumQueries(28):
            response = self.client.get(self.url)
        assert response.status_code == HTTPStatus.OK

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_standings_section_is_hidden_without_a_table(self):
        response = self.client.get(self.url)
        assert response.context["standings"] == []
        assert "td-standing-table" not in response.content.decode()

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_gamedays_with_only_upcoming_games_have_no_last_gameday(self):
        from teammanager.team_dashboard_data import build_gameday_context

        team = TeamFactory(
            name="Zukunft Team", description="Zukunft Team", club=self.club
        )
        gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            name="Nur Zukunft",
            date=date.today() + timedelta(days=10),
        )
        game = GameinfoFactory(gameday=gameday, officials=team)
        GameresultFactory(gameinfo=game, team=team, isHome=True)
        context = build_gameday_context(team, self.season)
        assert context["last"] is None
        assert len(context["upcoming"]) == 1

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_gameday_context_without_a_season_is_empty(self):
        from teammanager.team_dashboard_data import build_gameday_context

        context = build_gameday_context(self.team, None)
        assert context["upcoming"] == []
        assert context["last"] is None
        assert context["gameday_count"] == 0

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_a_game_day_today_is_past_once_completed(self):
        from teammanager.team_dashboard_data import build_gameday_context

        gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            name="Heute fertig",
            date=date.today(),
        )
        game = GameinfoFactory(
            gameday=gameday,
            officials=self.team,
            status=Gameinfo.STATUS_COMPLETED,
        )
        GameresultFactory(gameinfo=game, team=self.team, fh=7, sh=0, isHome=True)
        GameresultFactory(gameinfo=game, team=self.opponent, fh=3, sh=0, isHome=False)
        context = build_gameday_context(self.team, self.season)
        assert context["last"]["gameday_name"] == "Heute fertig"
        assert context["past_count"] == 2

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_removed_contact_section_stays_absent_with_contact_data(self):
        response = self.client.get(self.url)
        assert "Verein &amp; Kontakt" not in response.content.decode()
        assert "td-contact" not in response.content.decode()

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_english_translation_renders_key_labels(self):
        response = self.client.get(self.url, HTTP_ACCEPT_LANGUAGE="en")
        content = response.content.decode()
        assert "Key figures" in content
        assert "Players" in content
        assert "Gamedays" in content

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_header_has_home_icon_and_association_with_diagram_icon(self):
        association = AssociationFactory(abbr="BHV", name="Bayerischer Verband")
        self.club.association = association
        self.club.save(update_fields=["association"])
        response = self.client.get(self.url)
        content = response.content.decode()
        assert "bi-house-door" in content
        assert "bi-diagram-3" in content
        assert "BHV" in content
        assert "Bayerischer Verband" in content
        assert "td-breadcrumb" not in content
        assert "Munich Spatzen" in content

    @override_settings(SITEMAP_DOMAIN="example.com")
    def test_header_offers_the_team_calendar_subscription(self):
        self.client.get(self.url)  # warm the process-wide caches
        pin_request_path_caches()
        with self.assertNumQueries(28):
            response = self.client.get(self.url)

        feed = f"/liveticker/calendar/team/{self.team.pk}.ics"
        self.assertContains(response, f'href="webcal://example.com{feed}"')
        self.assertContains(response, f'data-calendar-url="https://example.com{feed}"')
        self.assertContains(response, "Google Kalender am Computer")
        self.assertContains(response, "Im Kalender abonnieren")
        self.assertContains(response, "Link kopieren")

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_team_dashboard_links_to_team_gamedays_and_uses_team_nav(self):
        other = TeamFactory(
            name="Spatzen Damen",
            description="Munich Spatzen Damen",
            club=self.club,
            category=TeamCategory.WOMEN,
        )
        response = self.client.get(self.url)
        content = response.content.decode()
        team_gamedays_url = reverse(
            ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
            kwargs={"pk": self.team.pk, "season_id": self.season.pk},
        )
        assert team_gamedays_url in content
        assert content.count(f'href="{team_gamedays_url}"') >= 2
        assert "td-clubnav" in content
        assert (
            reverse(
                "view-officials-game-officials-appearance-for-team",
                kwargs={"pk": self.team.pk},
            )
            in content
        )
        other_url = dashboard_url_for_team(other)
        assert other_url in content

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_seasons_use_a_compact_dropdown_switcher(self):
        response = self.client.get(self.url)
        content = response.content.decode()
        assert "td-season-toggle" in content
        assert "td-season-menu" in content
        assert 'class="td-season is-active"' not in content
        assert "td-season-toggle" in content

    # query-assertion-exempt: page content outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_many_seasons_use_a_compact_dropdown_switcher(self):
        for index in range(5):
            season = SeasonFactory(name=f"Saison 202{index}", slug=f"202{index}")
            SeasonLeagueTeam.objects.create(
                season=season, league=self.league
            ).teams.add(self.team)
        response = self.client.get(self.url)
        content = response.content.decode()
        assert "td-season-toggle" in content
        assert "td-season-menu" in content
        assert 'class="td-season is-active"' not in content

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_a_team_without_officials_renders_the_empty_state(self):
        team = TeamFactory(
            name="Spatzen Damen",
            description="Munich Spatzen Damen",
            club=self.club,
            category=TeamCategory.WOMEN,
        )
        url = dashboard_url(team, self.season)
        response = self.client.get(url)
        assert response.status_code == HTTPStatus.OK
        assert response.context["officials"]["valid_officials"] == 0
        assert response.context["officials"]["officials_list"] == []

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_a_game_without_an_opponent_row_uses_a_dash(self):
        gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            name="Offener Spieltag",
            date=date.today() - timedelta(days=1),
        )
        game = GameinfoFactory(
            gameday=gameday,
            officials=self.team,
            status=Gameinfo.STATUS_COMPLETED,
        )
        GameresultFactory(gameinfo=game, team=self.team, fh=1, sh=0, pa=5, isHome=True)
        response = self.client.get(self.url)
        assert response.context["gamedays"]["last"]["games"][0]["opponent"] == "—"
        assert response.context["gamedays"]["last"]["games"][0]["outcome"] == "loss"


class TeamDashboardHelpersTest(TestCase):
    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_team_urls_prefer_the_teams_club_and_fall_back_to_a_member_club(self):
        from types import SimpleNamespace

        from gamedays.service.team_urls import (
            canonical_club_for_team,
            team_dashboard_url,
        )

        club = SimpleNamespace(slug="munich-spatzen", pk=1)
        team = SimpleNamespace(pk=7, club_id=1, club=club, is_sg=False)
        assert team_dashboard_url(team) == "/club/munich-spatzen/team/7/list/"
        assert (
            team_dashboard_url(team, 6) == "/club/munich-spatzen/team/7/list/season/6/"
        )
        clipless = SimpleNamespace(pk=8, club_id=None, is_sg=False)
        assert canonical_club_for_team(clipless) is None
        assert team_dashboard_url(clipless) == ""
        sg = SimpleNamespace(pk=9, club_id=None, is_sg=True)
        member_b = SimpleNamespace(slug="b-club", pk=2, name="Beta")
        member_a = SimpleNamespace(slug="a-club", pk=3, name="alpha")
        assert canonical_club_for_team(sg, sg_clubs=[member_b, member_a]) is member_a
        assert (
            team_dashboard_url(sg, sg_clubs=[member_b, member_a])
            == "/club/a-club/team/9/list/"
        )
        assert team_dashboard_url(sg, sg_clubs=[]) == ""

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_data_helpers_cover_outcomes_and_season_year(self):
        from types import SimpleNamespace

        from teammanager.team_dashboard_data import (
            _outcome,
            _score,
            season_year,
        )

        assert _outcome(7, 3) == "win"
        assert _outcome(3, 7) == "loss"
        assert _outcome(3, 3) == "draw"
        assert _score(SimpleNamespace(fh=None, sh=4)) == 4
        assert _score(SimpleNamespace(fh=None, sh=None)) == 0
        assert season_year(SimpleNamespace(slug="saison-2027")) == 2027
        assert season_year(SimpleNamespace(slug="winter")) == date.today().year
        assert season_year(None) == date.today().year

    # query-assertion-exempt: page content/URL outcome; the flat page budget is pinned in test_page_query_count_is_flat
    def test_standings_skip_a_failing_league_and_bad_team_ids(self):
        from types import SimpleNamespace
        from unittest import mock

        from teammanager.team_dashboard_data import build_standings

        team = SimpleNamespace(pk=3)
        membership = SimpleNamespace(
            league=SimpleNamespace(slug="broken", name="Broken"),
            season=SimpleNamespace(slug="2026"),
        )
        with mock.patch(
            "teammanager.team_dashboard_data.LeagueTableService.from_league_and_season",
            side_effect=RuntimeError("boom"),
        ):
            assert build_standings(team, [membership]) == []

        membership2 = SimpleNamespace(
            league=SimpleNamespace(slug="ok", name="Ok"),
            season=SimpleNamespace(slug="2026"),
        )
        with (
            mock.patch(
                "teammanager.team_dashboard_data.LeagueTableService.from_league_and_season",
                return_value=SimpleNamespace(get_standing=lambda: None),
            ),
            mock.patch(
                "teammanager.team_dashboard_data.TableContextBuilder.build",
                return_value={
                    "table": [
                        {"rank": None},
                        {"rank": 1, "team_id": "bad", "team__description": "X"},
                    ]
                },
            ),
        ):
            tables = build_standings(team, [membership2])
        assert len(tables) == 1
        assert tables[0]["rows"][0]["is_own"] is False


@override_settings(AUTHZ_CONTEXT=True)
class TeamDashboardRequestAccessTest(TestCase):
    # query-assertion-exempt: template outcome, not a page budget
    def test_the_team_dashboard_does_not_offer_a_request_access_link(self):
        world = World()
        manager = world.user_with(
            "dashboard-manager", preset="TEAM_MANAGER", team=world.x
        ).user
        set_rollout(league="all", area="all", mode="on")
        set_rollout(league="all", area="rosters", mode="off")
        set_rollout(league="all", area="people", mode="on")
        self.client.force_login(manager)
        pin_request_path_caches()

        response = self.client.get(dashboard_url_for_team(world.x))

        assert response.status_code == HTTPStatus.OK
        assert "request_access" not in response.context
        assert 'id="request-access"' not in response.content.decode()


class TeamDashboardFlagFunTest(TeamDashboardFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.flagfun_association = AssociationFactory(
            abbr="FFV", name="Flag Fun Association"
        )

    def registration(self, **overrides):
        values = {
            "team": self.team,
            "association": self.flagfun_association,
            "tournament_name": "Beach Flag Cup",
            "date_from": date(2026, 7, 1),
            "date_to": date(2026, 7, 3),
            "is_international": True,
            "contact_name": "Private Contact",
            "comment": "Private comment text",
        }
        values.update(overrides)
        return FlagFunRegistration.objects.create(**values)

    # query-assertion-exempt: page content outcome; the flat page budget is pinned below
    def test_public_page_shows_active_registration_without_private_fields(self):
        creator = User.objects.create_user("secret-flagfun-creator")
        registration = self.registration(created_by=creator)
        FlagFunRegistrationTeam.objects.create(
            registration=registration, name="Secret Extra Team"
        )
        FlagFunRegistrationReferee.objects.create(
            registration=registration, name="Secret Extra Referee"
        )
        withdrawn = self.registration(tournament_name="Withdrawn Secret Cup")
        FlagFunRegistration.objects.filter(pk=withdrawn.pk).update(
            withdrawn_at="2026-04-01T10:00:00+00:00"
        )
        response = self.client.get(self.url)
        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "Beach Flag Cup" in content
        assert "Flag &amp; Fun" in content or "Flag & Fun" in content
        assert "01.07.2026" in content
        assert "03.07.2026" in content
        assert "International" in content
        for secret in (
            "Private Contact",
            "Private comment text",
            "Secret Extra Team",
            "Secret Extra Referee",
            "secret-flagfun-creator",
            "Withdrawn Secret Cup",
        ):
            assert secret not in content
        assert list(response.context["flagfun_registrations"]) == [
            {
                "tournament_name": "Beach Flag Cup",
                "date_from": date(2026, 7, 1),
                "date_to": date(2026, 7, 3),
                "is_international": True,
            }
        ]

    # query-assertion-exempt: page content/access outcome
    def test_register_link_is_only_shown_to_authorized_managers(self):
        link = reverse("flagfun-create") + f"?team={self.team.pk}"
        anonymous = self.client.get(self.url)
        assert link not in anonymous.content.decode()
        self.client.force_login(self.outsider)
        self.assertNotContains(self.client.get(self.url), link)
        manager = User.objects.create_user("flagfun-dashboard-manager")
        Grant.objects.grant(manager, preset="TEAM_MANAGER", team=self.team, by=SYSTEM)
        self.client.force_login(manager)
        response = self.client.get(self.url)
        content = response.content.decode()
        assert link in content
        assert "Team anmelden" in content

    # query-assertion-exempt: page content outcome
    def test_section_is_absent_without_registrations_or_register_grant(self):
        response = self.client.get(self.url)
        assert "td-flagfun-title" not in response.content.decode()

    def test_flagfun_section_query_count_is_flat(self):
        for index in range(2):
            self.registration(tournament_name=f"Cup {index}")
        self.client.get(self.url)
        pin_request_path_caches()
        with self.assertNumQueries(28):
            response = self.client.get(self.url)
        assert response.status_code == HTTPStatus.OK
