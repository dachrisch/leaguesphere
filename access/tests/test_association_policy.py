"""Association presets, policy reach and the officials consumers (#3555)."""

import datetime

import pytest
from django.contrib.auth.models import User
from django.test import TestCase

from access import actions as catalogue
from access.models import SYSTEM, Grant, GrantError
from access.policy import can, scopes_for
from access.tests.world import World
from core.authz import Actor, Scopes
from gamedays.models import (
    Association,
    Club,
    Gameday,
    Gameinfo,
    Gameresult,
    League,
    Season,
    SeasonLeagueTeam,
    Team,
)
from officials.models import (
    Official,
    OfficialGamedaySignup,
    OfficialLicense,
    OfficialLicenseHistory,
)
from officials.service.name_masking import (
    ACTION,
    GameRef,
    kernel_reveals,
    kernel_reveals_teams,
)
from officials.service.visibility import signup_q


def _game(gameday, teams, officials):
    game = Gameinfo.objects.create(
        gameday=gameday,
        scheduled=datetime.time(10),
        field=1,
        officials=officials,
    )
    for index, team in enumerate(teams):
        Gameresult.objects.create(gameinfo=game, team=team, isHome=index == 0)
    return Gameinfo.objects.select_related("gameday").get(pk=game.pk)


def _ref(game):
    return GameRef(
        game_id=game.pk,
        gameday_id=game.gameday_id,
        gameday_date=game.gameday.date,
        league_id=game.gameday.league_id,
        officiating_team_id=game.officials_id,
    )


class AssociationPolicyWorld(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.season = Season.objects.create(name="2030")
        cls.ifaf = Association.objects.create(abbr="IFAF", name="International")
        cls.afvd = Association.objects.create(
            abbr="AFVD", name="Germany", parent=cls.ifaf
        )
        cls.afvby = Association.objects.create(
            abbr="AFVBy", name="Bavaria", parent=cls.afvd
        )
        cls.grandchild = Association.objects.create(
            abbr="GC", name="Grandchild", parent=cls.afvby
        )
        cls.unrelated = Association.objects.create(
            abbr="OTHER", name="Other", parent=cls.ifaf
        )
        cls.dffl = League.objects.create(name="DFFL", association=cls.afvd)
        cls.bayern = League.objects.create(name="Bayernliga", association=cls.afvby)
        cls.foreign = League.objects.create(name="Foreign", association=cls.unrelated)
        cls.club_afvd = Club.objects.create(
            name="AFVD National", association=cls.afvd, is_representative=True
        )
        cls.club_munich = Club.objects.create(
            name="Munich Spatzen", association=cls.afvby
        )
        cls.club_other = Club.objects.create(
            name="Other Club", association=cls.unrelated
        )
        cls.team_national = Team.objects.create(
            name="AFVD National Team",
            description="AFVD National Team",
            location="x",
            club=cls.club_afvd,
        )
        cls.team_munich = Team.objects.create(
            name="Munich Spatzen",
            description="Munich Spatzen",
            location="x",
            club=cls.club_munich,
        )
        cls.team_other = Team.objects.create(
            name="Other Team",
            description="Other Team",
            location="x",
            club=cls.club_other,
        )
        cls.team_other2 = Team.objects.create(
            name="Other Team Two",
            description="Other Team Two",
            location="x",
            club=cls.club_other,
        )
        for league, teams in (
            (cls.dffl, (cls.team_munich, cls.team_other, cls.team_other2)),
            (cls.bayern, (cls.team_munich,)),
            (cls.foreign, (cls.team_other, cls.team_other2)),
        ):
            row = SeasonLeagueTeam.objects.create(season=cls.season, league=league)
            row.teams.add(*teams)
        cls.author = User.objects.create_user("assoc-author")
        cls.date = datetime.date(2030, 5, 4)
        cls.dffl_gd = cls._gameday(cls.dffl, cls.date)
        cls.dffl_other_gd = cls._gameday(cls.dffl, cls.date)
        cls.bayern_gd = cls._gameday(cls.bayern, cls.date)
        cls.foreign_gd = cls._gameday(cls.foreign, cls.date)
        cls.dffl_game = _game(
            cls.dffl_gd, (cls.team_munich, cls.team_other), cls.team_other2
        )
        cls.dffl_other_game = _game(
            cls.dffl_other_gd,
            (cls.team_other, cls.team_other2),
            cls.team_other2,
        )
        cls.bayern_game = _game(
            cls.bayern_gd, (cls.team_munich, cls.team_other), cls.team_other2
        )
        cls.foreign_game = _game(
            cls.foreign_gd,
            (cls.team_other, cls.team_other2),
            cls.team_other2,
        )
        cls.official = Official.objects.create(
            first_name="Max", last_name="Mustermann", team=cls.team_munich
        )
        licence = OfficialLicense.objects.get_or_create(name="F2")[0]
        OfficialLicenseHistory.objects.create(
            official=cls.official,
            license=licence,
            created_at=cls.date - datetime.timedelta(days=30),
        )
        for gameday in (
            cls.dffl_gd,
            cls.dffl_other_gd,
            cls.bayern_gd,
            cls.foreign_gd,
        ):
            OfficialGamedaySignup.objects.create(gameday=gameday, official=cls.official)

    @classmethod
    def _gameday(cls, league, date):
        return Gameday.objects.create(
            name="gd",
            season=cls.season,
            league=league,
            date=date,
            start=datetime.time(10),
            author=cls.author,
            status=Gameday.STATUS_PUBLISHED,
        )

    def actor(self, name, preset, association):
        user = User.objects.create_user(name)
        Grant.objects.grant(user, preset=preset, association=association, by=SYSTEM)
        return Actor(user=user)


class PresetCatalogueTest(TestCase):
    # query-assertion-exempt: catalogue constants only
    def test_new_presets_actions_and_scopes(self):
        admin = catalogue.PRESETS["ASSOCIATION_ADMIN"]
        officials = catalogue.PRESETS["ASSOCIATION_OFFICIALS"]
        assert admin.scope == catalogue.ASSOCIATION
        assert admin.actions == {
            "association.manage",
            "people.manage",
            "officials.read_unmasked",
        }
        assert officials.scope == catalogue.ASSOCIATION
        assert officials.actions == {"officials.manage", "officials.read_unmasked"}
        assert catalogue.ACTIONS["association.manage"].scopes == (
            catalogue.ASSOCIATION,
        )
        assert catalogue.ASSOCIATION in catalogue.ACTIONS["people.manage"].scopes
        assert catalogue.ASSOCIATION in catalogue.ACTIONS["officials.manage"].scopes
        assert (
            catalogue.ASSOCIATION in catalogue.ACTIONS["officials.read_unmasked"].scopes
        )
        assert catalogue.ACTION_AREA["association.manage"] in catalogue.AREAS
        assert set(catalogue.ASSOCIATION_PRESETS) == {
            "ASSOCIATION_MANAGER",
            "ASSOCIATION_ADMIN",
            "ASSOCIATION_OFFICIALS",
        }


class AssociationReachTest(AssociationPolicyWorld):
    def test_association_admin_reaches_own_content_not_child_content(self):
        admin = self.actor("afvd-admin", "ASSOCIATION_ADMIN", self.afvd)
        with self.assertNumQueries(1):
            assert can(admin, "association.manage", self.afvd)
            assert can(admin, "people.manage", self.afvd)
            assert can(admin, "people.manage", self.afvby)
            assert not can(admin, "people.manage", self.grandchild)
            assert not can(admin, "association.manage", self.afvby)
            assert not can(admin, "association.manage", self.unrelated)
            assert not can(admin, "officials.read_unmasked", self.afvby)
            assert can(admin, "association.manage", self.dffl)
            assert can(admin, "association.manage", self.club_afvd)
        with self.assertNumQueries(4):
            # owned leagues, member teams, the games' participants (cached)
            assert can(admin, "officials.read_unmasked", self.dffl_game)
            assert can(admin, "officials.read_unmasked", self.dffl_other_game)
            assert not can(admin, "officials.read_unmasked", self.bayern_game)
            assert not can(admin, "officials.read_unmasked", self.foreign_game)
        with self.assertNumQueries(2):
            # the member clubs, the bayern gameday's teams
            assert can(admin, "officials.read_unmasked", self.dffl_gd)
            assert not can(admin, "officials.read_unmasked", self.bayern_gd)
            assert not can(admin, "officials.read_unmasked", self.team_munich)
            assert can(admin, "officials.read_unmasked", self.team_national)

    def test_teams_playing_is_cached_for_the_same_game(self):
        admin = self.actor("afvd-teams-cache", "ASSOCIATION_ADMIN", self.afvd)
        with self.assertNumQueries(4):
            assert not can(admin, "association.manage", self.bayern_game)
            assert not can(admin, "association.manage", self.bayern_game)

    def test_child_association_reads_its_owned_league_and_member_teams(self):
        admin = self.actor("afvby-admin", "ASSOCIATION_ADMIN", self.afvby)
        with self.assertNumQueries(6):
            assert can(admin, "officials.read_unmasked", self.bayern_game)
            assert can(admin, "officials.read_unmasked", self.dffl_game)
            assert not can(admin, "officials.read_unmasked", self.dffl_other_game)
            assert not can(admin, "officials.read_unmasked", self.foreign_game)
        assert not can(admin, "officials.read_unmasked", self.dffl)
        with self.assertNumQueries(1):
            assert can(admin, "officials.read_unmasked", self.team_munich)
            assert not can(admin, "officials.read_unmasked", self.team_national)
            assert not can(admin, "officials.read_unmasked", self.team_other)

    def test_association_officals_coordinator_is_narrow(self):
        actor = self.actor("afvd-officials", "ASSOCIATION_OFFICIALS", self.afvd)
        with self.assertNumQueries(1):
            assert can(actor, "officials.manage", self.afvd)
            assert not can(actor, "officials.manage", self.afvby)
            assert not can(actor, "association.manage", self.afvd)
            assert not can(actor, "people.manage", self.afvd)
            assert not can(actor, "flagfun.manage", self.afvd)
        assert can(actor, "officials.read_unmasked", self.dffl_gd)

    def test_association_manager_preset_is_unchanged(self):
        actor = self.actor("afvd-flagfun", "ASSOCIATION_MANAGER", self.afvd)
        with self.assertNumQueries(1):
            assert can(actor, "flagfun.manage", self.afvd)
            assert not can(actor, "flagfun.manage", self.afvby)
            assert not can(actor, "officials.read_unmasked", self.afvd)
        assert not can(actor, "officials.read_unmasked", self.dffl_game)

    # query-assertion-exempt: predicate branch truth table, query budgets pinned above
    def test_association_rule_branches(self):
        from types import SimpleNamespace

        admin = self.actor("afvd-branches", "ASSOCIATION_ADMIN", self.afvd)
        assert not can(admin, "association.manage", self.club_munich)
        assert not can(admin, "association.manage", self.team_munich)
        assert not can(admin, "association.manage", None)
        assert can(admin, "association.manage", None, self.dffl)
        assert not can(admin, "association.manage", None, self.bayern)
        # no gameday/game of the association's member clubs in a foreign league?
        # the national team's gameday is reached by its member club
        national_gd = self._gameday(self.foreign, self.date)
        national_game = _game(
            national_gd, (self.team_national, self.team_other), self.team_other2
        )
        assert can(admin, "association.manage", national_gd)
        assert can(admin, "association.manage", national_game)
        assert not can(admin, "association.manage", self.foreign_game)
        # an association row matches only for own association, not a child
        flag_row = SimpleNamespace(association_id=self.afvd.pk)
        flag_manager = self.actor("afvd-flag-branch", "ASSOCIATION_MANAGER", self.afvd)
        assert can(flag_manager, "flagfun.manage", flag_row)
        assert not can(flag_manager, "flagfun.manage", self.afvby)
        assert not can(admin, "association.manage", flag_row)
        # an association with no member-club teams reaches no gameday by teams
        empty = Association.objects.create(abbr="EMPTY", name="Empty")
        empty_admin = self.actor("empty-admin", "ASSOCIATION_ADMIN", empty)
        assert not can(empty_admin, "association.manage", self.dffl_gd)
        assert not can(empty_admin, "association.manage", self.dffl_game)

    def test_scopes_for_populates_association_ids_for_new_presets(self):
        admin = self.actor("afvd-scopes", "ASSOCIATION_ADMIN", self.afvd)
        with self.assertNumQueries(1):
            assert scopes_for(admin, "association.manage") == Scopes(
                False,
                frozenset(),
                frozenset(),
                frozenset(),
                frozenset({self.afvd.pk}),
            )
            assert scopes_for(admin, "people.manage").association_ids == frozenset(
                {self.afvd.pk}
            )
            assert scopes_for(
                admin, "officials.read_unmasked"
            ).association_ids == frozenset({self.afvd.pk})
        officials = self.actor(
            "afvd-official-scopes", "ASSOCIATION_OFFICIALS", self.afvd
        )
        with self.assertNumQueries(1):
            assert scopes_for(officials, "officials.manage").association_ids == {
                self.afvd.pk
            }


class AssociationConsumersTest(AssociationPolicyWorld):
    def test_signup_visibility_honors_association_scope(self):
        afvd = self.actor("afvd-signups", "ASSOCIATION_ADMIN", self.afvd)
        with self.assertNumQueries(2):
            visible = set(
                OfficialGamedaySignup.objects.visible_to(afvd).values_list(
                    "gameday_id", flat=True
                )
            )
        assert visible == {self.dffl_gd.pk, self.dffl_other_gd.pk}
        afvby = self.actor("afvby-signups", "ASSOCIATION_ADMIN", self.afvby)
        with self.assertNumQueries(2):
            visible = set(
                OfficialGamedaySignup.objects.visible_to(afvby).values_list(
                    "gameday_id", flat=True
                )
            )
        assert visible == {self.dffl_gd.pk, self.bayern_gd.pk}
        # the query object is also what the model queryset filters with
        assert "gameday__league__association_id" in str(signup_q(afvd))

    def test_name_masking_games_honors_association_scope(self):
        games = [
            self.dffl_game,
            self.dffl_other_game,
            self.bayern_game,
            self.foreign_game,
        ]
        afvd = self.actor("afvd-mask", "ASSOCIATION_ADMIN", self.afvd)
        with self.assertNumQueries(4):
            revealed = kernel_reveals(afvd, [_ref(game) for game in games])
        assert revealed == {
            self.dffl_game.pk: True,
            self.dffl_other_game.pk: True,
            self.bayern_game.pk: False,
            self.foreign_game.pk: False,
        }
        for game in games:
            assert revealed[game.pk] == can(
                afvd, ACTION, Gameinfo.objects.select_related("gameday").get(pk=game.pk)
            )
        afvby = self.actor("afvby-mask", "ASSOCIATION_ADMIN", self.afvby)
        with self.assertNumQueries(4):
            revealed = kernel_reveals(afvby, [_ref(game) for game in games])
        assert revealed == {
            self.dffl_game.pk: True,
            self.dffl_other_game.pk: False,
            self.bayern_game.pk: True,
            self.foreign_game.pk: False,
        }

    def test_name_masking_teams_honors_association_scope(self):
        teams = [self.team_national, self.team_munich, self.team_other]
        afvd = self.actor("afvd-team-mask", "ASSOCIATION_ADMIN", self.afvd)
        with self.assertNumQueries(2):
            revealed = kernel_reveals_teams(afvd, teams, {})
        assert revealed == {
            self.team_national.pk: True,
            self.team_munich.pk: False,
            self.team_other.pk: False,
        }
        afvby = self.actor("afvby-team-mask", "ASSOCIATION_ADMIN", self.afvby)
        with self.assertNumQueries(2):
            revealed = kernel_reveals_teams(afvby, teams, {})
        assert revealed == {
            self.team_national.pk: False,
            self.team_munich.pk: True,
            self.team_other.pk: False,
        }

    # query-assertion-exempt: shared account preset rule outcome, not a query budget
    def test_shared_association_account_cannot_hold_people_manage_preset(self):
        account = User.objects.create_user("AFVBy")
        with pytest.raises(GrantError):
            Grant.objects.grant(
                account,
                preset="ASSOCIATION_ADMIN",
                association=self.afvby,
                by=SYSTEM,
            )
        grant, created = Grant.objects.grant(
            account,
            preset="ASSOCIATION_OFFICIALS",
            association=self.afvby,
            by=SYSTEM,
        )
        assert created and grant.association_id == self.afvby.pk
        assert not Grant.objects.filter(
            user=account, preset="ASSOCIATION_ADMIN"
        ).exists()


class AssociationLastHolderTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.sa = User.objects.create_user("sa")
        Grant.objects.grant(cls.sa, preset="SYSTEM_ADMIN", by=SYSTEM)

    # query-assertion-exempt: R66 rule outcome; the query budget is covered by grant tests
    def test_association_admin_counts_as_a_people_manage_holder(self):
        from access import policy
        from access.service.role_queries import active_association_holders

        sole_admin = User.objects.create_user("sole-admin")
        grant, _ = Grant.objects.grant(
            sole_admin,
            preset="ASSOCIATION_ADMIN",
            association=self.w.association,
            by=SYSTEM,
        )
        assert active_association_holders(self.w.association.pk) == {grant.pk}
        with pytest.raises(policy.DelegationError):
            Grant.objects.revoke(grant, by=self.sa)
        assert Grant.objects.filter(pk=grant.pk).exists()
