"""Roster owns its tables: shape, table names and constraints mirror the domain."""

from datetime import date

from django.db import IntegrityError, models, transaction
from django.test import SimpleTestCase, TestCase

from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    PersonFactory,
    TeamFactory,
)
from roster.models import (
    LEFT_REASON_CHOICES,
    Player,
    PlayerHistoryEntry,
    Playerlist,
    PlayerlistGameday,
    PlayerlistTransfer,
)


def field_names(model):
    return {field.name for field in model._meta.concrete_fields}


class TestRosterModelShape(SimpleTestCase):
    """Metadata only -- no database, so these stay SimpleTestCase."""

    def test_tables_are_owned_by_the_roster_app(self):
        assert Player._meta.db_table == "roster_player"
        assert Playerlist._meta.db_table == "roster_playerlist"
        assert PlayerlistGameday._meta.db_table == "roster_playerlist_gamedays"
        assert PlayerlistTransfer._meta.db_table == "roster_playerlisttransfer"
        assert PlayerHistoryEntry._meta.db_table == "roster_playerhistoryentry"

    def test_player_mirrors_the_domain(self):
        assert field_names(Player) == {
            "id",
            "person",
            "pass_number",
            "foreigner_marker",
            "has_youth_pass",
        }
        person = Player._meta.get_field("person")
        assert person.remote_field.model.__name__ == "Person"
        assert person.remote_field.on_delete is models.CASCADE

    def test_playerlist_mirrors_the_domain(self):
        assert field_names(Playerlist) == {
            "id",
            "team",
            "player",
            "jersey_number",
            "joined_on",
            "left_on",
            "left_reason",
            "season",
            "sideline_role",
        }
        team = Playerlist._meta.get_field("team")
        assert team.remote_field.model.__name__ == "Team"
        assert team.remote_field.on_delete is models.DO_NOTHING
        assert Playerlist._meta.get_field("left_reason").choices == LEFT_REASON_CHOICES
        season = Playerlist._meta.get_field("season")
        assert season.null is True
        assert season.remote_field.on_delete is models.PROTECT
        assert season.remote_field.related_name == "roster_entries"
        sideline_role = Playerlist._meta.get_field("sideline_role")
        assert sideline_role.null is True
        assert sideline_role.remote_field.on_delete is models.PROTECT

    def test_playerlist_gameday_mirrors_the_domain(self):
        assert field_names(PlayerlistGameday) == {
            "id",
            "playerlist",
            "gameday",
            "gameday_jersey",
        }
        assert (
            PlayerlistGameday._meta.get_field("playerlist").remote_field.on_delete
            is models.CASCADE
        )

    def test_transfer_mirrors_the_domain(self):
        assert field_names(PlayerlistTransfer) == {
            "id",
            "created_at",
            "current_team",
            "new_team",
            "season",
            "approved_by",
            "approval_date",
            "status",
            "note",
            "initiated_by",
            "team_confirmed_at",
            "release_note",
            "accepted_by",
            "accepted_at",
            "acceptance_note",
            "hardship_note",
        }
        assert PlayerlistTransfer._meta.get_field("created_at").auto_now_add is True

    def test_history_is_append_only_and_newest_first(self):
        assert field_names(PlayerHistoryEntry) == {
            "id",
            "player",
            "playerlist",
            "actor",
            "action",
            "changes",
            "note",
            "created_at",
        }
        assert PlayerHistoryEntry._meta.ordering == ["-created_at"]
        assert PlayerHistoryEntry._meta.get_field("playerlist").null is True
        assert PlayerHistoryEntry._meta.get_field("changes").default is dict

    def test_constraint_names_are_unique_to_the_roster_tables(self):
        # SQLite keeps index names per database, so a roster constraint may not
        # reuse passcheck's names (it still owns its own tables during alpha).
        names = {
            constraint.name
            for model in (Playerlist, PlayerlistGameday)
            for constraint in model._meta.constraints
        }
        assert names == {
            "roster_unique_team_jersey_number",
            "roster_jersey_number_btw_0_and_99",
            "roster_gameday_jersey_number_btw_0_and_99",
            "roster_sideline_entry_has_no_jersey",
        }

    def test_the_active_jersey_constraint_is_declared_with_its_condition(self):
        # MySQL/MariaDB skip conditional unique indexes (W036) -- declared for
        # SQLite/Postgres parity, enforced by the forms on our database.
        unique = next(
            constraint
            for constraint in Playerlist._meta.constraints
            if constraint.name == "roster_unique_team_jersey_number"
        )
        assert unique.fields == ("team", "jersey_number")
        assert unique.condition is not None

    def test_reverse_accessors_do_not_clash_with_passchecks_frozen_models(self):
        # fields.E304 would stop the whole project from starting.
        assert Playerlist._meta.get_field("team").remote_field.get_accessor_name() == (
            "roster_entries"
        )
        assert (
            PlayerlistGameday._meta.get_field(
                "gameday"
            ).remote_field.get_accessor_name()
            == "roster_participations"
        )
        assert (
            PlayerlistTransfer._meta.get_field(
                "approved_by"
            ).remote_field.get_accessor_name()
            == "roster_approved_transfers"
        )


class TestRosterConstraints(TestCase):
    def setUp(self):
        self.team = TeamFactory(name="Constraint team")
        self.player = Player.objects.create(
            person=PersonFactory(), pass_number="1000001"
        )

    def test_a_jersey_above_99_is_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Playerlist.objects.create(
                    team=self.team, player=self.player, jersey_number=100
                )
        with self.assertNumQueries(1):
            assert Playerlist.objects.count() == 0

    def test_a_left_entry_frees_its_jersey(self):
        # The conditional unique index is not created on MySQL/MariaDB (W036),
        # so this asserts the documented behaviour, not database enforcement.
        Playerlist.objects.create(
            team=self.team,
            player=self.player,
            jersey_number=7,
            left_on=date(2024, 2, 1),
        )
        other = Player.objects.create(person=PersonFactory(), pass_number="1000002")
        reuse = Playerlist.objects.create(team=self.team, player=other, jersey_number=7)
        with self.assertNumQueries(1):
            assert Playerlist.objects.filter(pk=reuse.pk).exists()

    def test_a_gameday_jersey_above_99_is_rejected(self):
        entry = Playerlist.objects.create(
            team=self.team, player=self.player, jersey_number=7
        )
        gameday = GamedayFactory()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PlayerlistGameday.objects.create(
                    playerlist=entry, gameday=gameday, gameday_jersey=100
                )
        with self.assertNumQueries(1):
            assert PlayerlistGameday.objects.count() == 0

    def test_deleting_a_player_removes_its_roster_entries(self):
        entry = Playerlist.objects.create(
            team=self.team, player=self.player, jersey_number=7
        )
        PlayerlistGameday.objects.create(
            playerlist=entry, gameday=GamedayFactory(), gameday_jersey=7
        )
        self.player.delete()
        with self.assertNumQueries(1):
            assert Playerlist.objects.count() == 0
        with self.assertNumQueries(1):
            assert PlayerlistGameday.objects.count() == 0


class TestRosterModelStrings(TestCase):
    def test_a_roster_entry_renders_team_player_and_jersey(self):
        team = TeamFactory(name="String team", description="String team")
        player = Player.objects.create(
            person=PersonFactory(first_name="Nora", last_name="Neumann"),
            pass_number="1000001",
        )
        entry = Playerlist.objects.create(team=team, player=player, jersey_number=7)
        with self.assertNumQueries(1):
            entry = Playerlist.objects.select_related("team", "player__person").get(
                pk=entry.pk
            )
        assert str(entry) == "String team: Nora Neumann (1000001) #7"

    def test_a_transfer_renders_both_teams_and_its_status(self):
        team = TeamFactory(name="From team")
        other = TeamFactory(name="To team")
        player = Player.objects.create(person=PersonFactory(), pass_number="1000001")
        entry = Playerlist.objects.create(team=team, player=player, jersey_number=7)
        transfer = PlayerlistTransfer.objects.create(current_team=entry, new_team=other)
        with self.assertNumQueries(1):
            transfer = PlayerlistTransfer.objects.select_related(
                "current_team__team", "current_team__player__person", "new_team"
            ).get(pk=transfer.pk)
        assert str(transfer) == (f"{entry} -> To team (pending)")
