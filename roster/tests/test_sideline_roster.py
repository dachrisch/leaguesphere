"""Phase 6: a sideline entry is not a player.

A ``Playerlist`` row with a ``sideline_role`` (Trainer, Physio, ...) needs no
jersey, never counts toward player strength or eligibility, and is split out of
the player lists -- on the roster page and in the passcheck.
"""

from datetime import timedelta

from django.test import TestCase

from gamedays.models import Gameday
from gamedays.service.team_permission import UserRequestPermission
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from passcheck.service.passcheck_service import PasscheckService
from passcheck.tests.setup_factories.factories_passcheck import EligibilityRuleFactory
from roster.models import PlayerBan, Playerlist, SidelineRole
from roster.service.roster_service import RosterService
from roster.tests.setup_factories.db_setup_roster import (
    DbSetupRoster,
    create_sideline_roles,
)
from roster.tests.setup_factories.factories_roster import PlayerlistFactory

SEEDED_ROLES = [
    "Trainer",
    "Physio",
    "Teamarzt",
    "Betreuer",
    "Cheerleader",
    "Social-Media",
    "Sonstiges",
]


class SidelineFixture(TestCase):
    def setUp(self):
        # --nomigrations skips 0007's role seed in CI, so seed it here.
        create_sideline_roles()
        self.physio = SidelineRole.objects.get(name="Physio")
        self.league = LeagueFactory(name="Sideline League")
        self.season = SeasonFactory(name="Sideline Season")
        self.team = TeamFactory(name="SidelineTeam", description="SidelineTeam")
        SeasonLeagueTeamFactory(
            season=self.season, league=self.league, teams=[self.team]
        )
        self.gameday: Gameday = DBSetup().create_empty_gameday()
        self.gameday.league = self.league
        self.gameday.season = self.season
        self.gameday.save(update_fields=["league", "season"])
        home = TeamFactory(name="SidelineHome", description="SidelineHome")
        game = GameinfoFactory(gameday=self.gameday, officials=self.team)
        GameresultFactory(gameinfo=game, team=home, isHome=True)
        self.rule = EligibilityRuleFactory(
            league=self.league,
            eligible_in=[self.league],
            max_gamedays=99,
            minimum_player_strength=0,
        )
        _, self.female, self.young, self.old = DbSetupRoster.create_playerlist_for_team(
            self.team, [self.gameday]
        )
        self.physio_row = PlayerlistFactory(
            team=self.team,
            jersey_number=None,
            sideline_role=self.physio,
            season=self.season,
            player__person__first_name="Petra",
            player__person__last_name="Physio",
            player__pass_number=424242,
        )


class TestSidelineModel(SidelineFixture):
    def test_the_seeded_roles_exist(self):
        with self.assertNumQueries(1):
            names = list(
                SidelineRole.objects.order_by("sort_order", "name").values_list(
                    "name", flat=True
                )
            )
        assert names == SEEDED_ROLES

    def test_a_sideline_entry_needs_no_jersey(self):
        assert self.physio_row.jersey_number is None
        assert self.physio_row.sideline_role == self.physio

    def test_a_sideline_entry_may_not_carry_a_jersey(self):
        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PlayerlistFactory(
                    team=self.team,
                    jersey_number=12,
                    sideline_role=self.physio,
                )


class TestRosterPageSplitsSideline(SidelineFixture):
    def test_the_page_shows_players_and_sideline_separately(self):
        with self.assertNumQueries(6):
            context = RosterService(
                user_permission=UserRequestPermission(is_user=True, is_staff=False)
            ).get_roster(self.team.pk, self.season)
        roster_ids = {row["id"] for row in context["team"]["roster"]}
        sideline_ids = {row["id"] for row in context["team"]["sideline"]}
        assert self.physio_row.pk in sideline_ids
        assert self.physio_row.pk not in roster_ids
        assert {self.female.pk, self.young.pk, self.old.pk} <= roster_ids
        assert [row["sideline_role_name"] for row in context["team"]["sideline"]] == [
            "Physio"
        ]


class TestPasscheckExcludesSideline(SidelineFixture):
    def payload(self):
        service = PasscheckService(UserRequestPermission(is_staff=True, is_user=True))
        return service.get_roster_with_validation(self.team.pk, self.gameday.pk)

    def test_the_player_list_excludes_the_sideline_entry(self):
        payload = self.payload()
        assert self.physio_row.pk not in {
            row["id"] for row in payload["team"]["roster"]
        }
        assert self.physio_row.pk in {row["id"] for row in payload["team"]["sideline"]}

    def test_the_sideline_entry_carries_no_strength_or_eligibility_verdict(self):
        # A rule that would reject every player does not touch the sideline:
        # it is not a player and never reaches the validator.
        self.rule.max_gamedays = 0
        self.rule.save(update_fields=["max_gamedays"])
        payload = self.payload()
        sideline = {row["id"]: row for row in payload["team"]["sideline"]}
        assert "validationError" not in sideline[self.physio_row.pk]
        assert "isBanned" not in sideline[self.physio_row.pk]

    def test_the_sideline_entry_has_its_role_and_presence(self):
        payload = self.payload()
        sideline = {row["id"]: row for row in payload["team"]["sideline"]}
        assert sideline[self.physio_row.pk]["role"] == "Physio"
        assert sideline[self.physio_row.pk]["present"] is False

    def test_an_unticked_entry_reopens_unticked(self):
        # B1 at the passcheck GET level: a stored present=False row must not
        # come back as a ticked box.
        from roster.models import SidelinePresence

        SidelinePresence.objects.create(
            playerlist=self.physio_row, gameday=self.gameday, present=False
        )
        with self.assertNumQueries(8):
            payload = self.payload()
        sideline = {row["id"]: row for row in payload["team"]["sideline"]}
        assert sideline[self.physio_row.pk]["present"] is False

    def test_a_banned_sideline_carries_the_ban_message(self):
        PlayerBan.objects.create(
            player=self.physio_row.player,
            ban_type="disciplinary",
            start_date=self.gameday.date - timedelta(days=1),
            end_date=self.gameday.date + timedelta(days=1),
            rule_reference="§147",
        )
        with self.assertNumQueries(8):
            payload = self.payload()
        sideline = {row["id"]: row for row in payload["team"]["sideline"]}
        assert "§147" in sideline[self.physio_row.pk]["validationError"]
        assert sideline[self.physio_row.pk]["isBanned"] is True
        # The other entries stay without either field.
        players = {row["id"]: row for row in payload["team"]["roster"]}
        assert "validationError" not in players[self.young.pk]
        assert "isBanned" not in players[self.young.pk]


class TestSidelineForm(SidelineFixture):
    def test_the_form_still_requires_a_jersey_for_a_player(self):
        # B2: the add_error path (a player without a jersey) must stay covered.
        from roster.forms import PlayerlistCreateForm

        user = DBSetup().create_new_user(self.team.name)
        form = PlayerlistCreateForm(
            data={
                "team": self.team.pk,
                "first_name": "Peer",
                "last_name": "Player",
                "year_of_birth": 1990,
                "sex": 1,
                "pass_number": 123457,
            },
            initial={"user": user},
        )
        with self.assertNumQueries(2):
            assert not form.is_valid()
        assert "jersey_number" in form.errors

    # query-assertion-exempt: asserts the sideline conversion clears the jersey, not a budget
    def test_a_team_manager_converting_a_player_clears_the_jersey(self):
        from roster.forms import PlayerlistUpdateForm

        row = PlayerlistFactory(
            team=self.team,
            season=self.season,
            jersey_number=97,
            player__person__first_name="Mara",
            player__person__last_name="Player",
            player__pass_number=123459,
        )
        form = PlayerlistUpdateForm(
            data={
                "team": self.team.pk,
                "jersey_number": 97,
                "sideline_role": self.physio.pk,
                "first_name": "Mara",
                "last_name": "Player",
                "year_of_birth": 1990,
                "sex": 1,
                "pass_number": 123459,
            },
            instance=row,
            initial={"user": DBSetup().create_new_user(self.team.name)},
        )
        assert form.is_valid(), form.errors
        form.save()
        row.refresh_from_db()
        assert row.sideline_role == self.physio
        assert row.jersey_number is None

    def test_the_form_clears_the_jersey_of_a_sideline_entry(self):
        from roster.forms import PlayerlistCreateForm

        user = DBSetup().create_new_user(self.team.name)
        form = PlayerlistCreateForm(
            data={
                "team": self.team.pk,
                "jersey_number": 97,
                "sideline_role": self.physio.pk,
                "first_name": "Petra",
                "last_name": "Physio",
                "year_of_birth": 1990,
                "sex": 1,
                "pass_number": 123456,
            },
            initial={"user": user},
        )
        assert form.is_valid(), form.errors
        assert form.cleaned_data["jersey_number"] is None
        row = form.save()
        assert row.sideline_role == self.physio
        assert row.jersey_number is None
