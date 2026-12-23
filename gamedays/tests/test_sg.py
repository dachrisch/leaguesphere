"""Spielgemeinschaft (SG) model, validation and audit (#3243)."""

import tempfile
from pathlib import Path

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase

from gamedays.models import Club, ClubHistoryEntry, Team, TeamCategory
from gamedays.service.sg_service import (
    SGError,
    set_sg_clubs,
    team_belongs_to_club,
    validate_sg_clubs,
    validate_sg_team,
)
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import ClubFactory, TeamFactory


def make_sg(clubs=(), **kwargs):
    defaults = {
        "name": "SG Alpha",
        "description": "SG Alpha",
        "location": "x",
        "is_sg": True,
        "category": TeamCategory.ADULTS,
    }
    defaults.update(kwargs)
    team = TeamFactory(**defaults)
    if clubs:
        team.sg_clubs.add(*clubs)
    return team


class TestSGModel(TestCase):
    def setUp(self):
        self.club_a = ClubFactory(name="Club A")
        self.club_b = ClubFactory(name="Club B")
        self.club_c = ClubFactory(name="Club C")

    # query-assertion-exempt: display helper truth table over fixtures; the helpers issue no query
    def test_sg_has_own_identity_and_never_uses_a_member_club_logo(self):
        self.club_a.logo = "teammanager/club_logos/a.png"
        self.club_a.save(update_fields=["logo"])
        team = make_sg([self.club_a, self.club_b])
        # Even a stray in-memory club cannot make display helpers fall back.
        team.club = self.club_a

        # query-assertion-exempt: RBAC decision matrix outcome; query budgets are pinned in predicate and policy tests
        assert team.club_name == "SG Alpha"
        assert team.fan_display_name == "SG Alpha"
        assert team.display_logo is None
        with (
            tempfile.TemporaryDirectory() as media_root,
            self.settings(MEDIA_ROOT=media_root),
        ):
            path = Path(media_root) / "teammanager/logos/sg.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"image")
            team.logo = "teammanager/logos/sg.png"
            assert team.display_logo.name == "teammanager/logos/sg.png"

    def test_clean_handles_unsaved_sg_and_normal_teams(self):
        unsaved = Team(name="New SG", description="New SG", location="x", is_sg=True)
        with self.assertNumQueries(0):
            unsaved.clean()
        normal = TeamFactory(name="Normal Clean", description="Normal Clean")
        with self.assertNumQueries(0):
            normal.clean()

    def test_clean_accepts_two_to_five_distinct_clubs(self):
        team = make_sg([self.club_a, self.club_b])
        with self.assertNumQueries(1):
            team.clean()

        team.sg_clubs.add(self.club_c)
        with self.assertNumQueries(1):
            team.clean()

        with self.assertRaises(ValidationError):
            set_sg_clubs(team, [self.club_a, self.club_a])

    def test_clean_rejects_one_or_six_member_clubs(self):
        team = make_sg([self.club_a])
        with self.assertNumQueries(1):
            with pytest.raises(ValidationError):
                team.clean()

        extra = [ClubFactory(name=f"Extra {i}") for i in range(5)]
        team.sg_clubs.set([self.club_a, self.club_b, self.club_c, *extra])
        with self.assertNumQueries(1):
            with pytest.raises(ValidationError):
                team.clean()

    def test_clean_rejects_a_single_club_field_on_an_sg(self):
        team = make_sg([self.club_a, self.club_b])
        team.club_id = self.club_a.pk
        with self.assertNumQueries(0):
            with pytest.raises(ValidationError):
                team.clean()

    def test_db_constraint_refuses_a_single_club_on_an_sg(self):
        # SAVEPOINT, failed INSERT, ROLLBACK TO, RELEASE
        with self.assertNumQueries(4):
            with transaction.atomic():
                with pytest.raises(IntegrityError):
                    Team.objects.create(
                        name="Bad SG",
                        description="Bad SG",
                        location="x",
                        is_sg=True,
                        club=self.club_a,
                    )

    def test_team_belongs_to_club_covers_own_and_sg_memberships(self):
        own = TeamFactory(name="Own", description="Own", club=self.club_a)
        sg = make_sg([self.club_a, self.club_b])
        outsider = TeamFactory(
            name="Outsider", description="Outsider", club=self.club_c
        )
        bare_sg = make_sg([], name="Bare SG", description="Bare SG")

        with self.assertNumQueries(0):
            assert team_belongs_to_club(own, self.club_a) is True
            assert team_belongs_to_club(own, self.club_b) is False
            assert team_belongs_to_club(None, self.club_a) is False
            assert team_belongs_to_club(own, None) is False
        with self.assertNumQueries(3):
            assert team_belongs_to_club(sg, self.club_a) is True
            assert team_belongs_to_club(sg, self.club_b) is True
            assert team_belongs_to_club(sg, self.club_c) is False
        with self.assertNumQueries(1):
            assert team_belongs_to_club(bare_sg, self.club_a) is False
        with self.assertNumQueries(0):
            assert team_belongs_to_club(outsider, self.club_b) is False


class TestSGServiceValidation(SimpleTestCase):
    def clubs(self, count):
        return [Club(pk=index) for index in range(1, count + 1)]

    def test_validate_sg_clubs_requires_two_to_five_distinct_clubs(self):
        assert validate_sg_clubs(self.clubs(2)) == self.clubs(2)
        assert validate_sg_clubs(self.clubs(5)) == self.clubs(5)
        for clubs in (
            [],
            self.clubs(1),
            self.clubs(6),
            [Club(pk=1), Club(pk=1)],
        ):
            with pytest.raises(SGError):
                validate_sg_clubs(clubs)

    def test_validate_sg_clubs_requires_saved_clubs(self):
        with pytest.raises(SGError):
            validate_sg_clubs([None, Club(pk=1)])
        with pytest.raises(SGError):
            validate_sg_clubs([Club(), Club(pk=1)])


class TestSGMigration(SimpleTestCase):
    def test_sg_migration_is_additive_only(self):
        import importlib

        migration = importlib.import_module("gamedays.migrations.0061_team_sg")
        names = [type(op).__name__ for op in migration.Migration.operations]
        assert names == ["AddField", "AddField", "AddConstraint"]
        assert all(
            not type(op).__name__.startswith("Run")
            for op in migration.Migration.operations
        )


class TestSGMembershipAudit(TestCase):
    def setUp(self):
        self.club_a = ClubFactory(name="Audit A")
        self.club_b = ClubFactory(name="Audit B")
        self.club_c = ClubFactory(name="Audit C")
        self.team = make_sg()
        self.actor = DBSetup().create_new_user("sg-actor", is_staff=True)

    def test_set_sg_clubs_records_added_and_removed_per_member_club(self):
        with self.assertNumQueries(7):
            set_sg_clubs(self.team, [self.club_a, self.club_b], actor=self.actor)
        entries = list(
            ClubHistoryEntry.objects.order_by("club_id").values_list(
                "club_id", "action", "actor_id", "changes"
            )
        )
        assert [(c, a, actor) for c, a, actor, _ in entries] == [
            (self.club_a.pk, "sg_member_added", self.actor.pk),
            (self.club_b.pk, "sg_member_added", self.actor.pk),
        ]
        assert entries[0][3]["team"] == {
            "id": self.team.pk,
            "name": "SG Alpha",
        }

        with self.assertNumQueries(8):
            set_sg_clubs(self.team, [self.club_a, self.club_c], actor=self.actor)
        assert set(
            ClubHistoryEntry.objects.filter(club=self.club_b).values_list(
                "action", flat=True
            )
        ) == {"sg_member_added", "sg_member_removed"}
        assert ClubHistoryEntry.objects.filter(
            club=self.club_c, action="sg_member_added"
        ).exists()

    def test_set_sg_clubs_is_the_only_supported_membership_write_path(self):
        with self.assertNumQueries(7):
            set_sg_clubs(self.team, [self.club_a, self.club_b], actor=self.actor)
        with self.assertNumQueries(0):
            with pytest.raises(SGError):
                set_sg_clubs(self.team, [self.club_a])
        with self.assertNumQueries(1):
            assert set(self.team.sg_clubs.values_list("pk", flat=True)) == {
                self.club_a.pk,
                self.club_b.pk,
            }

    def test_set_sg_clubs_refuses_invalid_or_normal_team_changes(self):
        normal = TeamFactory(name="No SG", description="No SG")
        unsaved = Team(is_sg=True)
        with self.assertNumQueries(0):
            with pytest.raises(SGError):
                set_sg_clubs(unsaved, [self.club_a, self.club_b])
            with pytest.raises(SGError):
                set_sg_clubs(normal, [self.club_a, self.club_b])
            with pytest.raises(SGError):
                set_sg_clubs(self.team, [self.club_a])
        self.team.club_id = self.club_a.pk
        with self.assertNumQueries(0):
            with pytest.raises(SGError):
                set_sg_clubs(self.team, [self.club_a, self.club_b])
            with pytest.raises(SGError):
                validate_sg_team(self.team)
        self.team.club_id = None
        normal.sg_clubs.add(self.club_a, self.club_b)
        with self.assertNumQueries(1):
            with pytest.raises(SGError):
                validate_sg_team(normal)
        plain = TeamFactory(name="Plain Team", description="Plain Team")
        with self.assertNumQueries(1):
            assert validate_sg_team(plain) == []
        with self.assertNumQueries(0):
            assert validate_sg_team(self.team, [self.club_a, self.club_b]) == [
                self.club_a,
                self.club_b,
            ]

    def test_clearing_memberships_of_a_former_sg_is_audited(self):
        set_sg_clubs(self.team, [self.club_a, self.club_b], actor=self.actor)
        Team.objects.filter(pk=self.team.pk).update(is_sg=False, club=self.club_a)
        self.team.refresh_from_db()
        with self.assertNumQueries(7):
            set_sg_clubs(self.team, [], actor=self.actor)
        assert self.team.sg_clubs.count() == 0
        assert set(
            ClubHistoryEntry.objects.filter(action="sg_member_removed").values_list(
                "club_id", flat=True
            )
        ) == {self.club_a.pk, self.club_b.pk}
