"""Association read services across gamedays/roster/officials (#3564)."""

from datetime import date

from django.test import TestCase

from gamedays.models import Association, Club, Gameday, League, Season, Team
from gamedays.service.association_metrics import (
    association_gamedays,
    child_associations,
    last_completed_gameday,
    member_clubs,
    owned_leagues,
    representative_teams,
    upcoming_gamedays,
)
from gamedays.tests.setup_factories.factories import (
    AssociationFactory,
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
)
from officials.models import Official, OfficialLicenseHistory, OfficialLicense
from officials.service.association_officials_metrics import (
    association_license_breakdown,
    association_officials_queryset,
)
from roster.models import Playerlist
from roster.service.association_roster_metrics import association_category_counts


class AssociationMetricsTestBase(TestCase):
    def setUp(self):
        self.assoc = AssociationFactory(abbr="AFVD", name="AFVD")
        self.child = AssociationFactory(abbr="AFVBy", name="AFVBy", parent=self.assoc)
        self.league = LeagueFactory(name="DFFL", association=self.assoc)
        self.club = Club.objects.create(name="Munich Spatzen", association=self.assoc)
        self.rep_club = Club.objects.create(
            name="Deutschland (AFVD)", association=self.assoc, is_representative=True
        )
        self.team = Team.objects.create(
            name="Spatzen", description="Spatzen", location="x", club=self.club
        )
        self.rep_team = Team.objects.create(
            name="Deutschland U19",
            description="Deutschland U19",
            location="x",
            club=self.rep_club,
        )
        self.season = SeasonFactory(name="2030")


class TestGamedaysAssociationMetrics(AssociationMetricsTestBase):
    def test_owned_member_child_and_representative_sets(self):
        with self.assertNumQueries(1):
            assert list(owned_leagues(self.assoc)) == [self.league]
        with self.assertNumQueries(1):
            assert list(member_clubs(self.assoc)) == [self.club]
        with self.assertNumQueries(1):
            assert list(child_associations(self.assoc)) == [self.child]
        with self.assertNumQueries(1):
            assert list(representative_teams(self.assoc)) == [self.rep_team]

    def test_gameday_union_hides_drafts_and_supports_upcoming_last(self):
        owned = GamedayFactory(
            league=self.league, season=self.season, date=date(2030, 5, 1)
        )
        draft = GamedayFactory(
            league=self.league,
            season=self.season,
            date=date(2030, 5, 2),
            status=Gameday.STATUS_DRAFT,
        )
        other_league = LeagueFactory(name="Other")
        participating = GamedayFactory(
            league=other_league, season=self.season, date=date(2030, 5, 3)
        )
        from gamedays.models import Gameinfo, Gameresult

        game = Gameinfo.objects.create(
            gameday=participating,
            scheduled="10:00",
            field=1,
            officials=self.team,
            stage="G",
            standing="1",
        )
        Gameresult.objects.create(gameinfo=game, team=self.team, isHome=True)
        with self.assertNumQueries(1):
            ids = set(association_gamedays(self.assoc).values_list("pk", flat=True))
        assert owned.pk in ids and participating.pk in ids and draft.pk not in ids
        with self.assertNumQueries(1):
            season_ids = set(
                association_gamedays(self.assoc, self.season).values_list(
                    "pk", flat=True
                )
            )
        assert owned.pk in season_ids and draft.pk not in season_ids
        with self.assertNumQueries(1):
            assert list(upcoming_gamedays(self.assoc, limit=1)) == [owned]

    def test_last_completed_gameday(self):
        done = GamedayFactory(
            league=self.league,
            season=self.season,
            date=date(2030, 4, 1),
            status=Gameday.STATUS_COMPLETED,
        )
        GamedayFactory(
            league=self.league,
            season=self.season,
            date=date(2030, 4, 2),
            status=Gameday.STATUS_PUBLISHED,
        )
        with self.assertNumQueries(1):
            assert last_completed_gameday(self.assoc) == done


class TestRosterAssociationMetrics(AssociationMetricsTestBase):
    def test_category_counts_include_member_and_representative_teams(self):
        self.team.category = "u19"
        self.team.save(update_fields=["category"])
        self.rep_team.category = "u19"
        self.rep_team.save(update_fields=["category"])
        season_row = self.season
        # Playerlist season scope follows SeasonLeagueTeam; use the roster year.
        with self.assertNumQueries(1):
            counts = association_category_counts(self.assoc, None)
        assert counts["youth"]["teams"] == 2


class TestOfficialsAssociationMetrics(AssociationMetricsTestBase):
    def setUp(self):
        super().setUp()
        self.lic = OfficialLicense.objects.create(name="F1")
        self.officials = []
        for i in range(3):
            off = Official.objects.create(
                first_name=f"First{i}",
                last_name=f"Last{i}",
                team=self.team,
                association=self.assoc,
            )
            self.officials.append(off)
        OfficialLicenseHistory.objects.create(
            official=self.officials[0],
            license=self.lic,
            created_at=date.today(),
        )

    def test_default_valid_only_and_all_widens(self):
        # query-assertion-exempt: valid-licence lookup then officials fetch, flat per call
        assert list(association_officials_queryset(self.assoc, 2027)) == [
            self.officials[0]
        ]
        # query-assertion-exempt: "all" widens without a licence lookup
        assert (
            len(
                list(
                    association_officials_queryset(
                        self.assoc, 2027, license_filter="all"
                    )
                )
            )
            == 3
        )

    def test_breakdown_counts_total_levels_and_no_license(self):
        breakdown = association_license_breakdown(self.assoc, 2027)
        assert breakdown == {
            "total": 3,
            "F1": 1,
            "F2": 0,
            "F3": 0,
            "F4": 0,
            "no_license": 2,
        }


class TestAfvdNoMemberClubsAndBranches(AssociationMetricsTestBase):
    def test_afvd_world_without_member_clubs_keeps_owned_league_gamedays(self):
        afvd = Association.objects.create(abbr="AFVD2", name="AFVD ohne Vereine")
        league = League.objects.create(name="DFFL flag", association=afvd)
        gameday = GamedayFactory(league=league, season=self.season)
        assert list(member_clubs(afvd)) == []
        with self.assertNumQueries(1):
            assert list(association_gamedays(afvd).values_list("pk", flat=True)) == [
                gameday.pk
            ]

    def test_season_scope_counts_players_and_sideline_entries(self):
        from roster.models import SidelineRole
        from roster.tests.setup_factories.factories_roster import (
            PlayerFactory,
            PlayerlistFactory,
        )

        self.team.category = "u19"
        self.team.save(update_fields=["category"])
        role, _ = SidelineRole.objects.get_or_create(
            name="Trainer", defaults={"sort_order": 0}
        )
        player = PlayerFactory()
        PlayerlistFactory(team=self.team, player=player, season=self.season)
        PlayerlistFactory(
            team=self.team,
            player=PlayerFactory(),
            jersey_number=None,
            sideline_role=role,
            season=self.season,
        )
        with self.assertNumQueries(2):
            counts = association_category_counts(self.assoc, self.season)
        assert counts["youth"] == {"teams": 1, "players": 1, "sideline": 1}

    # query-assertion-exempt: filter branches of the metrics helper, not a query budget
    def test_officials_unlicensed_filter_invalid_year_and_licence_ranks(self):
        from officials.models import OfficialLicense, OfficialLicenseHistory

        f1 = OfficialLicense.objects.create(name="F1")
        f2 = OfficialLicense.objects.create(name="F2")
        other = OfficialLicense.objects.create(name="C-Lizenz")
        official = Official.objects.create(
            first_name="A", last_name="A", team=self.team, association=self.assoc
        )
        unlicensed = Official.objects.create(
            first_name="B", last_name="B", team=self.team, association=self.assoc
        )
        OfficialLicenseHistory.objects.create(official=official, license=f2)
        OfficialLicenseHistory.objects.create(official=official, license=f1)
        OfficialLicenseHistory.objects.create(official=official, license=other)
        OfficialLicenseHistory.objects.create(official=unlicensed, license=other)
        assert list(association_officials_queryset(self.assoc, "not-a-year")) == [
            official
        ]
        assert list(
            association_officials_queryset(
                self.assoc, 2027, license_filter="unlicensed"
            )
        ) == [unlicensed]
        breakdown = association_license_breakdown(self.assoc, 2027)
        assert breakdown["F1"] == 1
        assert breakdown["F2"] == 0
        assert breakdown["no_license"] == 1
