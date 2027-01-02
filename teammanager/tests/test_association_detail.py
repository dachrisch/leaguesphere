"""Public association dashboard at ``/association/<slug>/`` (#3566)."""

from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.serializer_utils import Obfuscator
from gamedays.models import (
    Association,
    Club,
    Gameday,
    Gameinfo,
    Gameresult,
    League,
    SeasonLeagueTeam,
    Team,
)
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
)
from officials.models import Official, OfficialLicense, OfficialLicenseHistory
from teammanager.association_detail import association_detail_context


class AssociationDetailFixture(TestCase):
    def setUp(self):
        self.association = Association.objects.create(abbr="AFVD", name="AFVD")
        self.child = Association.objects.create(
            abbr="AFVBy", name="AFV Bayern", parent=self.association
        )
        self.season = SeasonFactory(name="2027")
        self.league = LeagueFactory(name="DFFL", association=self.association)
        self.member_club = Club.objects.create(
            name="Munich Spatzen", association=self.association
        )
        self.member_team = Team.objects.create(
            name="Spatzen U19",
            description="Spatzen U19",
            location="Munich",
            club=self.member_club,
            association=self.association,
            category="u19",
        )
        SeasonLeagueTeam.objects.create(
            season=self.season, league=self.league
        ).teams.add(self.member_team)
        self.rep_club = Club.objects.create(
            name="Deutschland (AFVD)",
            association=self.association,
            is_representative=True,
        )
        self.rep_team = Team.objects.create(
            name="Deutschland U19",
            description="Deutschland U19",
            location="x",
            club=self.rep_club,
            association=self.association,
        )
        self.upcoming = GamedayFactory(
            league=self.league,
            season=self.season,
            date=date(2027, 6, 1),
            name="Kommender Spieltag",
        )
        self.completed = GamedayFactory(
            league=self.league,
            season=self.season,
            date=date(2027, 1, 1),
            name="Letzter Spieltag",
            status=Gameday.STATUS_COMPLETED,
        )
        self.draft = GamedayFactory(
            league=self.league,
            season=self.season,
            date=date(2027, 7, 1),
            name="Entwurf Spieltag",
            status=Gameday.STATUS_DRAFT,
        )
        game = Gameinfo.objects.create(
            gameday=self.completed,
            scheduled="10:00",
            field=1,
            officials=self.member_team,
            stage="G",
            standing="1",
        )
        Gameresult.objects.create(
            gameinfo=game, team=self.member_team, isHome=True, fh=21, sh=7
        )
        Gameresult.objects.create(
            gameinfo=game, team=self.rep_team, isHome=False, fh=14, sh=0
        )
        self.license = OfficialLicense.objects.create(name="F1")
        self.official = Official.objects.create(
            first_name="Anna",
            last_name="Muster",
            team=self.member_team,
            association=self.association,
        )
        OfficialLicenseHistory.objects.create(
            official=self.official,
            license=self.license,
            created_at=date(2027, 1, 1),
        )


class TestAssociationDetail(AssociationDetailFixture):
    def test_anonymous_dashboard_renders_all_sections_and_hides_drafts(self):
        url = reverse("association-detail", kwargs={"slug": self.association.slug})
        with self.assertNumQueries(26):
            response = self.client.get(url)

        assert response.status_code == 200
        self.assertTemplateUsed(response, "association_detail.html")
        self.assertContains(response, "AFVD")
        self.assertContains(response, "AFV Bayern")
        self.assertContains(response, "DFFL")
        self.assertContains(response, "Munich Spatzen")
        self.assertContains(response, "Deutschland U19")
        self.assertContains(response, "Kommender Spieltag")
        self.assertContains(response, "Letzter Spieltag")
        self.assertContains(response, "Entwurf Spieltag", count=0)
        masked = Obfuscator.obfuscate("Muster")
        self.assertContains(response, masked)
        self.assertNotContains(response, "Anna, Muster")
        self.assertNotContains(
            response,
            reverse("view-officials-association-list", kwargs={"abbr": "AFVD"}),
        )

    def test_staff_sees_unmasked_names_and_officials_link(self):
        self.client.force_login(User.objects.create_user("staff", is_staff=True))
        url = reverse("association-detail", kwargs={"slug": self.association.slug})
        with self.assertNumQueries(28):
            response = self.client.get(url)
        self.assertContains(response, "Muster, Anna")
        self.assertContains(
            response,
            reverse("view-officials-association-list", kwargs={"abbr": "AFVD"}),
        )

    def test_afvd_empty_member_clubs_section_is_hidden(self):
        self.member_club.is_representative = True
        self.member_club.save(update_fields=["is_representative"])
        context = association_detail_context(self.association)
        assert context["club_cards"] == []
        with self.assertNumQueries(25):
            response = self.client.get(
                reverse("association-detail", kwargs={"slug": self.association.slug})
            )
        self.assertNotContains(response, "td-association-clubs-title")

    def test_ohne_page_is_not_found(self):
        ohne = Association.objects.create(abbr="OHNE", name="Ohne Verband")
        with self.assertNumQueries(2):
            response = self.client.get(
                reverse("association-detail", kwargs={"slug": ohne.slug})
            )
        assert response.status_code == 404


class TestAssociationDetailBranches(AssociationDetailFixture):
    # query-assertion-exempt: branch outcomes; the page query budget is pinned above
    def test_season_year_fallback_and_empty_association_sections(self):
        from types import SimpleNamespace

        from teammanager.association_detail import (
            _category_rows,
            _gameday_cards,
            _league_cards,
            _season_year,
        )

        assert _season_year(SimpleNamespace(slug="")) == date.today().year
        assert _season_year(SimpleNamespace(slug="abc")) == date.today().year
        assert _season_year(SimpleNamespace(slug="2031")) == 2031
        empty = Association.objects.create(abbr="EMPTY", name="Empty")
        assert _league_cards(empty, None) == []
        assert len(_category_rows(empty, None, [])) == 3
        upcoming, last = _gameday_cards(empty)
        assert upcoming == [] and last is None

    # query-assertion-exempt: branch outcome; the page query budget is pinned above
    def test_league_cards_without_season_has_no_link_and_zero_counts(self):
        from teammanager.association_detail import _league_cards

        cards = _league_cards(self.association, None)
        assert len(cards) == 1
        assert cards[0].url == ""
        assert cards[0].team_count == 0
        assert cards[0].gameday_count == 0

    # query-assertion-exempt: branch outcome; the page query budget is pinned above
    def test_member_club_cards_skips_clubs_of_other_associations(self):
        from teammanager.association_detail import _member_club_cards

        other = Association.objects.create(abbr="OTHER", name="Other")
        foreign_club = Club.objects.create(name="Foreign Club", association=other)
        Team.objects.create(
            name="Foreign Team",
            description="Foreign Team",
            location="x",
            club=foreign_club,
            association=other,
        )
        cards = _member_club_cards(self.association)
        assert [card["club"].pk for card in cards] == [self.member_club.pk]

    # query-assertion-exempt: branch outcome; the page query budget is pinned above
    def test_authenticated_non_legacy_reveal_uses_the_kernel(self):
        from django.test import RequestFactory

        from teammanager.association_detail import _can_reveal_officials

        request = RequestFactory().get("/")
        request.user = User.objects.create_user("plain-dashboard-user")
        assert _can_reveal_officials(request, self.association) is False

    # query-assertion-exempt: branch outcome; the page query budget is pinned above
    def test_last_games_without_results_returns_placeholders(self):
        from teammanager.association_detail import _last_games

        gameday = GamedayFactory(
            league=self.league,
            season=self.season,
            date=date(2027, 1, 2),
            status=Gameday.STATUS_COMPLETED,
        )
        game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled="10:00",
            field=1,
            stage="G",
            standing="1",
            officials=self.member_team,
        )
        assert game.gameresult_set.count() == 0
        assert _last_games(gameday) == (
            {
                "home_name": "—",
                "away_name": "—",
                "home_score": 0,
                "away_score": 0,
            },
        )
