"""Flag & Fun registration service tests (#3134)."""

from datetime import date, datetime
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from unittest.mock import patch

from access.models import SYSTEM, Grant
from access.tests.world import World
from core.authz import ANONYMOUS, Actor
from gamedays.models import (
    Association,
    FlagFunEvent,
    FlagFunRegistration,
    FlagFunRegistrationReferee,
    FlagFunRegistrationTeam,
    Team,
)
from gamedays.service.flagfun_events import (
    NAME_KIND_EXACT,
    NAME_KIND_NEW,
    NAME_KIND_VARIANT,
    ROLE_ADMIN,
    ROLE_ASSOCIATION,
    ROLE_TEAM,
)
from gamedays.service.flagfun_service import (
    AlreadyWithdrawnError,
    InvalidAssociationError,
    InvalidRegistrationError,
    NotAllowedError,
    active_registration_count,
    active_registrations_for_association,
    active_registrations_for_team,
    actor_role_for,
    can_edit_registration,
    can_register_team,
    can_withdraw_registration,
    contact_name_for,
    create_registration,
    manageable_teams,
    name_kind_for,
    normalize_name,
    tournament_name_suggestions,
    update_registration,
    variant_key,
    withdraw_registration,
)


class FlagFunServiceBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        Team.objects.filter(pk=cls.w.x.pk).update(association=cls.w.association)
        cls.w.x.association = cls.w.association
        Team.objects.filter(pk=cls.w.z.pk).update(association=cls.w.association2)
        cls.w.z.association = cls.w.association2

        cls.submitter = cls.w.user_with(
            "submitter", preset="TEAM_MANAGER", team=cls.w.x
        )
        cls.team_account = cls.w.user_with(
            "team-account", preset="TEAM_ACCOUNT", team=cls.w.x
        )
        cls.manual_manager = cls.w.user_with(
            "manual-manager", preset="TEAM_MANAGER", team=cls.w.y
        )
        cls.other_team_manager = cls.w.user_with(
            "other-team-manager", preset="TEAM_MANAGER", team=cls.w.z
        )
        cls.sys_admin = cls.w.user_with("flagfun-sa", preset="SYSTEM_ADMIN")
        cls.assoc_manager = cls.w.user_with(
            "flagfun-am",
            preset="ASSOCIATION_MANAGER",
            association=cls.w.association,
        )
        cls.assoc_manager_other = cls.w.user_with(
            "flagfun-am2",
            preset="ASSOCIATION_MANAGER",
            association=cls.w.association2,
        )
        cls.league_admin = cls.w.user_with(
            "flagfun-la", preset="LEAGUE_ADMIN", league=cls.w.a
        )
        cls.unrelated = Actor(user=User.objects.create_user("flagfun-unrelated"))

        cls.full_name_user = User.objects.create_user(
            "full-name-user", first_name="Alice", last_name="Manager"
        )
        Grant.objects.grant(
            cls.full_name_user,
            preset="TEAM_MANAGER",
            team=cls.w.x,
            by=SYSTEM,
        )
        cls.full_name_actor = Actor(user=cls.full_name_user)

    @staticmethod
    def fresh(actor):
        return Actor(user=actor.user)

    def make_registration(self, **overrides):
        values = {
            "team": self.w.x,
            "association": self.w.association,
            "tournament_name": "Spring Cup",
            "date_from": date(2026, 5, 1),
            "contact_user": self.submitter.user,
            "contact_name": "Submitter",
            "created_by": self.submitter.user,
        }
        values.update(overrides)
        return FlagFunRegistration.objects.create(**values)


class TestManageableTeams(FlagFunServiceBase):
    def test_team_manager_and_team_account_see_only_their_team(self):
        with self.assertNumQueries(2):
            manager_rows = list(manageable_teams(self.fresh(self.submitter)))
        with self.assertNumQueries(2):
            account_rows = list(manageable_teams(self.fresh(self.team_account)))
        assert manager_rows == [self.w.x]
        assert account_rows == [self.w.x]

    def test_system_admin_sees_all_public_teams_ordered_by_description(self):
        with self.assertNumQueries(2):
            rows = list(manageable_teams(self.fresh(self.sys_admin)))
        assert rows == [self.w.x, self.w.y, self.w.z]

    # query-assertion-exempt: permission-scope matrix over a fixed world
    def test_actors_without_register_scope_see_none(self):
        for actor in (
            self.fresh(self.assoc_manager),
            self.fresh(self.league_admin),
            self.fresh(self.unrelated),
        ):
            with self.assertNumQueries(1):
                assert list(manageable_teams(actor)) == []
        with self.assertNumQueries(0):
            assert list(manageable_teams(ANONYMOUS)) == []


class TestPermissions(FlagFunServiceBase):
    # query-assertion-exempt: permission decision matrix over fixed objects
    def test_register_team_permission_matrix(self):
        assert can_register_team(self.fresh(self.submitter), self.w.x)
        assert can_register_team(self.fresh(self.team_account), self.w.x)
        assert not can_register_team(self.fresh(self.submitter), self.w.y)
        assert not can_register_team(self.fresh(self.assoc_manager), self.w.x)
        assert not can_register_team(self.fresh(self.league_admin), self.w.x)
        assert not can_register_team(self.fresh(self.unrelated), self.w.x)
        assert can_register_team(self.fresh(self.sys_admin), self.w.y)

    # query-assertion-exempt: permission decision matrix over fixed objects
    def test_edit_and_withdraw_permission_matrix(self):
        registration = self.make_registration()
        assert can_edit_registration(self.fresh(self.submitter), registration)
        assert can_withdraw_registration(self.fresh(self.submitter), registration)
        assert can_edit_registration(self.fresh(self.sys_admin), registration)
        assert can_withdraw_registration(self.fresh(self.sys_admin), registration)
        assert can_edit_registration(self.fresh(self.assoc_manager), registration)
        assert can_withdraw_registration(self.fresh(self.assoc_manager), registration)
        assert not can_edit_registration(
            self.fresh(self.assoc_manager_other), registration
        )
        assert not can_withdraw_registration(
            self.fresh(self.assoc_manager_other), registration
        )
        assert not can_edit_registration(self.fresh(self.league_admin), registration)
        assert not can_withdraw_registration(
            self.fresh(self.league_admin), registration
        )
        assert not can_edit_registration(self.fresh(self.unrelated), registration)
        assert not can_edit_registration(ANONYMOUS, registration)

    # query-assertion-exempt: permission decision outcome, no writes
    def test_league_admin_and_unrelated_are_refused_on_create(self):
        for actor in (
            self.fresh(self.league_admin),
            self.fresh(self.assoc_manager),
            self.fresh(self.unrelated),
            self.fresh(self.other_team_manager),
        ):
            with pytest.raises(NotAllowedError):
                create_registration(
                    actor,
                    actor.user,
                    team=self.w.x,
                    tournament_name="Cup",
                    date_from=date(2026, 5, 1),
                )
        assert FlagFunRegistration.objects.count() == 0
        assert FlagFunEvent.objects.count() == 0


class TestCreateRegistration(FlagFunServiceBase):
    def test_derives_association_contact_and_records_safe_event_with_all_shapes(
        self,
    ):
        actor = self.fresh(self.submitter)
        with self.assertNumQueries(10):
            registration = create_registration(
                actor,
                actor.user,
                team=self.w.x,
                tournament_name="  Spring Cup  ",
                date_from=date(2026, 5, 1),
                date_to=date(2026, 5, 3),
                comment="  Please seed us  ",
                is_international=True,
                additional_teams=[
                    {"team": self.w.y},
                    {"name": "  Guest Team  "},
                    self.w.z,
                    "Bare Free Team",
                    (None, "ignored"),
                ],
                additional_referees=[
                    {"official_id": 5, "name": "  Ref Snapshot  "},
                    {"name": "Free Ref"},
                    (8, "Tuple Ref"),
                    "Bare Ref",
                    9,
                    SimpleNamespace(official_id=10, name="Obj Ref"),
                ],
            )
        assert registration.team == self.w.x
        assert registration.association == self.w.association
        assert registration.tournament_name == "Spring Cup"
        assert registration.date_from == date(2026, 5, 1)
        assert registration.date_to == date(2026, 5, 3)
        assert registration.comment == "Please seed us"
        assert registration.is_international is True
        assert registration.contact_user == self.submitter.user
        assert registration.contact_name == "submitter"
        assert registration.created_by == self.submitter.user
        assert registration.withdrawn_at is None
        teams = list(registration.additional_teams.all())
        assert [(row.team_id, row.name) for row in teams] == [
            (self.w.y.pk, ""),
            (None, "Guest Team"),
            (self.w.z.pk, ""),
            (None, "Bare Free Team"),
            (None, "ignored"),
        ]
        referees = list(registration.additional_referees.all())
        assert [(row.official_id, row.name) for row in referees] == [
            (5, "Ref Snapshot"),
            (None, "Free Ref"),
            (8, "Tuple Ref"),
            (None, "Bare Ref"),
            (9, ""),
            (10, "Obj Ref"),
        ]
        event = FlagFunEvent.objects.get()
        assert event.actor_user == actor.user
        assert event.action == FlagFunEvent.ACTION_CREATED
        assert event.outcome == FlagFunEvent.OUTCOME_SUCCESS
        assert event.metadata == {
            "association_id": self.w.association.pk,
            "team_id": self.w.x.pk,
            "is_international": True,
            "additional_teams_total": 5,
            "additional_teams_known": 2,
            "additional_teams_free_text": 3,
            "additional_referees_total": 6,
            "additional_referees_known": 4,
            "additional_referees_free_text": 2,
            "lead_days": (registration.date_from - registration.created_at.date()).days,
            "name_kind": NAME_KIND_NEW,
            "actor_role": ROLE_TEAM,
        }
        assert "Guest Team" not in str(event.metadata)
        assert "Please seed us" not in str(event.metadata)

    # query-assertion-exempt: associated write cost covered by the main create test
    def test_team_without_association_allows_manual_association_and_defaults(self):
        from access.models import Grant, SYSTEM

        # manual_manager manages w.y's team but must also manage the chosen
        # association under "restrict to managed".
        Grant.objects.grant(
            self.manual_manager.user,
            preset="ASSOCIATION_MANAGER",
            association=self.w.association,
            by=SYSTEM,
        )
        actor = self.fresh(self.manual_manager)
        registration = create_registration(
            actor,
            actor.user,
            team=self.w.y,
            association=self.w.association,
            tournament_name="Manual Association Cup",
            date_from=date(2026, 6, 1),
            additional_teams=[SimpleNamespace(team=None, name="Free Object Team")],
            additional_referees=None,
        )
        assert registration.association == self.w.association
        assert registration.date_to is None
        assert registration.comment == ""
        assert registration.is_international is False
        assert list(registration.additional_teams.values_list("name", flat=True)) == [
            "Free Object Team"
        ]
        assert list(registration.additional_referees.all()) == []
        event = FlagFunEvent.objects.get()
        assert event.metadata["additional_teams_total"] == 1
        assert event.metadata["additional_teams_free_text"] == 1
        assert event.metadata["additional_referees_total"] == 0

    # query-assertion-exempt: validation outcome, no writes
    def test_association_derivation_and_validation(self):
        actor = self.fresh(self.manual_manager)
        for bad in (None, "association", Association(abbr="X", name="Unsaved")):
            with pytest.raises(InvalidAssociationError):
                create_registration(
                    actor,
                    actor.user,
                    team=self.w.y,
                    association=bad,
                    tournament_name="Cup",
                    date_from=date(2026, 5, 1),
                )
        x_actor = self.fresh(self.submitter)
        for bad in (self.w.association2, "association"):
            with pytest.raises(InvalidAssociationError):
                create_registration(
                    x_actor,
                    x_actor.user,
                    team=self.w.x,
                    association=bad,
                    tournament_name="Cup",
                    date_from=date(2026, 5, 1),
                )
        matching = create_registration(
            x_actor,
            x_actor.user,
            team=self.w.x,
            association=self.w.association,
            tournament_name="Matching Association",
            date_from=date(2026, 5, 1),
        )
        assert matching.association == self.w.association
        assert FlagFunRegistration.objects.count() == 1
        assert FlagFunEvent.objects.count() == 1

    # query-assertion-exempt: restriction outcome, no write when unmanaged
    def test_create_without_association_requires_managed_association(self):
        # manual_manager holds flagfun.register on w.y (no association) but does
        # not manage w.association, so choosing it must be refused.
        actor = self.fresh(self.manual_manager)
        with pytest.raises(InvalidAssociationError):
            create_registration(
                actor,
                actor.user,
                team=self.w.y,
                association=self.w.association,
                tournament_name="Unmanaged Cup",
                date_from=date(2026, 6, 1),
            )
        assert FlagFunRegistration.objects.count() == 0
        assert FlagFunEvent.objects.count() == 0

    # query-assertion-exempt: restriction outcome, write when managed
    def test_create_without_association_allows_managed_association(self):
        from access.models import Grant, SYSTEM

        # Give manual_manager the association-manage scope on w.association.
        Grant.objects.grant(
            self.manual_manager.user,
            preset="ASSOCIATION_MANAGER",
            association=self.w.association,
            by=SYSTEM,
        )
        actor = self.fresh(self.manual_manager)
        registration = create_registration(
            actor,
            actor.user,
            team=self.w.y,
            association=self.w.association,
            tournament_name="Managed Cup",
            date_from=date(2026, 6, 1),
        )
        assert registration.association == self.w.association
        assert FlagFunRegistration.objects.count() == 1
        assert FlagFunEvent.objects.count() == 1

    # query-assertion-exempt: write cost covered by the main create test
    def test_contact_name_prefers_full_name(self):
        actor = self.fresh(self.full_name_actor)
        registration = create_registration(
            actor,
            actor.user,
            team=self.w.x,
            tournament_name="Full Name Cup",
            date_from=date(2026, 5, 1),
        )
        assert registration.contact_name == "Alice Manager"

    # query-assertion-exempt: write cost covered by the main create test
    def test_shared_team_account_falls_back_to_username(self):
        actor = self.fresh(self.team_account)
        registration = create_registration(
            actor,
            actor.user,
            team=self.w.x,
            tournament_name="Team Account Cup",
            date_from=date(2026, 5, 1),
        )
        assert registration.contact_name == "team-account"

    # query-assertion-exempt: pure helper truth table
    def test_contact_name_truncates_and_accepts_long_full_name(self):
        fake = SimpleNamespace(
            get_full_name=lambda: "  " + "A" * 300 + " ",
            username="fallback",
        )
        assert len(contact_name_for(fake)) == 255

    # query-assertion-exempt: validation outcome, no writes
    def test_field_validation_errors(self):
        actor = self.fresh(self.submitter)
        valid = dict(
            team=self.w.x,
            tournament_name="Cup",
            date_from=date(2026, 5, 1),
        )
        bad_cases = [
            dict(valid, tournament_name=None),
            dict(valid, tournament_name="   "),
            dict(valid, tournament_name=3),
            dict(valid, tournament_name="x" * 201),
            dict(valid, date_from=None),
            dict(valid, date_from="2026-05-01"),
            dict(valid, date_from=datetime(2026, 5, 1, 10, 0)),
            dict(valid, date_to="2026-05-02"),
            dict(valid, date_to=datetime(2026, 5, 2, 10, 0)),
            dict(valid, date_to=date(2026, 4, 30)),
            dict(valid, comment=3),
        ]
        for kwargs in bad_cases:
            with self.subTest(kwargs=kwargs), pytest.raises(InvalidRegistrationError):
                create_registration(actor, actor.user, **kwargs)
        assert FlagFunRegistration.objects.count() == 0
        assert FlagFunEvent.objects.count() == 0

    # query-assertion-exempt: validation outcome, no writes
    def test_additional_team_validation_errors(self):
        actor = self.fresh(self.submitter)
        unsaved_team = Team(name="Unsaved", description="Unsaved", location="x")
        bad_lists = [
            [{"team": self.w.y, "name": "Both"}],
            [{}],
            [{"name": "   "}],
            [{"team": self.w.x}],
            [{"team": self.w.y}, {"team": self.w.y}],
            [{"team": 3}],
            [{"team": unsaved_team}],
            [{"name": 7}],
            [{"name": "x" * 256}],
        ]
        for additional_teams in bad_lists:
            with (
                self.subTest(additional_teams=additional_teams),
                pytest.raises(InvalidRegistrationError),
            ):
                create_registration(
                    actor,
                    actor.user,
                    team=self.w.x,
                    tournament_name="Cup",
                    date_from=date(2026, 5, 1),
                    additional_teams=additional_teams,
                )
        assert FlagFunRegistration.objects.count() == 0

    # query-assertion-exempt: validation outcome, no writes
    def test_additional_referee_validation_errors(self):
        actor = self.fresh(self.submitter)
        bad_lists = [
            [{}],
            [{"name": "   "}],
            [{"official_id": 0}],
            [{"official_id": -2}],
            [{"official_id": "5"}],
            [{"official_id": True}],
            [{"official_id": 5, "name": 3}],
            [{"name": "x" * 256}],
        ]
        for additional_referees in bad_lists:
            with (
                self.subTest(additional_referees=additional_referees),
                pytest.raises(InvalidRegistrationError),
            ):
                create_registration(
                    actor,
                    actor.user,
                    team=self.w.x,
                    tournament_name="Cup",
                    date_from=date(2026, 5, 1),
                    additional_referees=additional_referees,
                )
        assert FlagFunRegistration.objects.count() == 0

    # query-assertion-exempt: best-effort event failure is the outcome under test
    def test_event_insert_failure_does_not_break_create(self):
        actor = self.fresh(self.submitter)
        with patch.object(
            FlagFunEvent.objects,
            "create",
            side_effect=RuntimeError("analytics offline"),
        ):
            registration = create_registration(
                actor,
                actor.user,
                team=self.w.x,
                tournament_name="Resilient Cup",
                date_from=date(2026, 5, 1),
                additional_teams=[{"name": "Guest"}],
            )
        assert registration.pk is not None
        assert FlagFunRegistration.objects.filter(pk=registration.pk).exists()
        assert list(registration.additional_teams.values_list("name", flat=True)) == [
            "Guest"
        ]
        assert FlagFunEvent.objects.count() == 0


class TestNamesAndReads(FlagFunServiceBase):
    # query-assertion-exempt: pure normalization truth table
    def test_normalize_and_variant_keys(self):
        assert normalize_name("  Spring   Cup\t2026 ") == "spring cup 2026"
        assert normalize_name(None) == ""
        assert variant_key("FC A-B & C!") == variant_key("fc a b c")
        assert variant_key("FC A-B") == "fc a b"

    # query-assertion-exempt: read outcome asserted below with a query budget
    def test_name_kind_exact_variant_new_withdrawal_and_exclude_pk(self):
        exact = self.make_registration(
            tournament_name="Spring Cup 2026", date_from=date(2026, 7, 1)
        )
        self.make_registration(
            tournament_name="Spring-Cup 2026", date_from=date(2026, 8, 1)
        )
        self.make_registration(
            tournament_name="Withdrawn Cup",
            date_from=date(2026, 9, 1),
            withdrawn_at=timezone.now(),
        )
        with self.assertNumQueries(1):
            assert name_kind_for("  spring   cup 2026 ") == NAME_KIND_EXACT
        with self.assertNumQueries(1):
            assert name_kind_for("SPRING CUP 2026!") == NAME_KIND_VARIANT
        with self.assertNumQueries(1):
            assert name_kind_for("Autumn Open") == NAME_KIND_NEW
        with self.assertNumQueries(1):
            assert name_kind_for("Withdrawn Cup") == NAME_KIND_NEW
        with self.assertNumQueries(1):
            assert (
                name_kind_for(exact.tournament_name, exclude_pk=exact.pk)
                == NAME_KIND_VARIANT
            )

    # query-assertion-exempt: ranking truth table plus query budget assertions below
    def test_tournament_name_suggestions_ranked_distinct_and_limited(self):
        self.make_registration(tournament_name="Old", date_from=date(2026, 1, 1))
        self.make_registration(tournament_name="Frequent", date_from=date(2026, 5, 1))
        self.make_registration(tournament_name="Frequent", date_from=date(2026, 5, 1))
        self.make_registration(tournament_name="RecentOnce", date_from=date(2026, 6, 1))
        self.make_registration(tournament_name="Newest", date_from=date(2026, 7, 1))
        self.make_registration(
            tournament_name="Hidden",
            date_from=date(2026, 12, 1),
            withdrawn_at=timezone.now(),
        )
        with self.assertNumQueries(1):
            suggestions = tournament_name_suggestions()
        assert suggestions == ["Newest", "RecentOnce", "Frequent", "Old"]
        with self.assertNumQueries(1):
            assert tournament_name_suggestions(limit=2) == ["Newest", "RecentOnce"]
        with self.assertNumQueries(0):
            assert tournament_name_suggestions(limit=0) == []

    def test_active_read_helpers_prefetch_without_n_plus_one(self):
        first = self.make_registration(
            tournament_name="First", date_from=date(2026, 5, 1)
        )
        FlagFunRegistrationTeam.objects.create(registration=first, team=self.w.y)
        FlagFunRegistrationReferee.objects.create(registration=first, official_id=4)
        second = self.make_registration(
            tournament_name="Second", date_from=date(2026, 6, 1)
        )
        self.make_registration(
            tournament_name="Withdrawn",
            date_from=date(2026, 7, 1),
            withdrawn_at=timezone.now(),
        )
        self.make_registration(
            team=self.w.z,
            association=self.w.association2,
            tournament_name="Other Association",
            date_from=date(2026, 5, 2),
        )
        with self.assertNumQueries(3):
            rows = list(active_registrations_for_team(self.w.x))
            assert [row.pk for row in rows] == [first.pk, second.pk]
            assert [
                (
                    row.tournament_name,
                    row.team.description,
                    row.association.name,
                    row.created_by.username,
                    [
                        (
                            child.team_id,
                            child.team.description if child.team else None,
                            child.name,
                        )
                        for child in row.additional_teams.all()
                    ],
                    [
                        (ref.official_id, ref.name)
                        for ref in row.additional_referees.all()
                    ],
                )
                for row in rows
            ] == [
                (
                    "First",
                    "X",
                    "World Association",
                    "submitter",
                    [(self.w.y.pk, "Y", "")],
                    [(4, "")],
                ),
                ("Second", "X", "World Association", "submitter", [], []),
            ]
        with self.assertNumQueries(3):
            associated = list(active_registrations_for_association(self.w.association))
            assert [row.pk for row in associated] == [first.pk, second.pk]
            assert [row.team.description for row in associated] == ["X", "X"]
        with self.assertNumQueries(1):
            assert active_registration_count() == 3
        with self.assertNumQueries(1):
            assert active_registration_count(team=self.w.x) == 2
        with self.assertNumQueries(1):
            assert active_registration_count(association=self.w.association) == 2
        with self.assertNumQueries(1):
            assert (
                active_registration_count(team=self.w.x, association=self.w.association)
                == 2
            )


class TestUpdateAndWithdraw(FlagFunServiceBase):
    def test_submitter_updates_full_fields_replaces_children_and_records_event(self):
        registration = self.make_registration(
            tournament_name="Old Cup",
            date_from=date(2026, 5, 1),
            date_to=date(2026, 5, 2),
            comment="Old comment",
            is_international=False,
            contact_user=self.submitter.user,
            contact_name="submitter",
        )
        FlagFunRegistrationTeam.objects.create(registration=registration, team=self.w.y)
        FlagFunRegistrationReferee.objects.create(
            registration=registration, official_id=1
        )
        actor = self.fresh(self.submitter)
        with self.assertNumQueries(14):
            updated = update_registration(
                actor,
                actor.user,
                registration,
                tournament_name="  Summer Cup  ",
                date_from=date(2026, 6, 1),
                date_to=date(2026, 6, 3),
                comment=" New comment ",
                is_international=True,
                additional_teams=[{"name": "New Guest"}, {"team": self.w.z}],
                additional_referees=[
                    {"official_id": 5, "name": "Known Ref"},
                    {"name": "New Ref"},
                ],
            )
        assert updated.pk == registration.pk
        assert updated.team == self.w.x
        assert updated.association == self.w.association
        assert updated.contact_user == self.submitter.user
        assert updated.contact_name == "submitter"
        assert updated.tournament_name == "Summer Cup"
        assert updated.date_from == date(2026, 6, 1)
        assert updated.date_to == date(2026, 6, 3)
        assert updated.comment == "New comment"
        assert updated.is_international is True
        assert [(row.team_id, row.name) for row in updated.additional_teams.all()] == [
            (None, "New Guest"),
            (self.w.z.pk, ""),
        ]
        assert [
            (row.official_id, row.name) for row in updated.additional_referees.all()
        ] == [(5, "Known Ref"), (None, "New Ref")]
        event = FlagFunEvent.objects.get()
        assert event.actor_user == actor.user
        assert event.action == FlagFunEvent.ACTION_EDITED
        assert event.metadata["changed_fields"] == [
            "additional_referees",
            "additional_teams",
            "comment",
            "date_from",
            "date_to",
            "is_international",
            "tournament_name",
        ]
        assert event.metadata["name_kind"] == NAME_KIND_NEW
        assert event.metadata["actor_role"] == ROLE_TEAM
        assert "Old comment" not in str(event.metadata)

    def test_partial_update_preserves_omitted_fields_and_children(self):
        registration = self.make_registration(
            tournament_name="Keep Name",
            date_from=date(2026, 5, 1),
            date_to=date(2026, 5, 2),
            comment="Old",
            is_international=True,
        )
        FlagFunRegistrationTeam.objects.create(
            registration=registration, name="Keep Team"
        )
        FlagFunRegistrationReferee.objects.create(
            registration=registration, official_id=2
        )
        actor = self.fresh(self.assoc_manager)
        with self.assertNumQueries(10):
            updated = update_registration(
                actor, actor.user, registration, comment="Only comment"
            )
        assert updated.tournament_name == "Keep Name"
        assert updated.date_from == date(2026, 5, 1)
        assert updated.date_to == date(2026, 5, 2)
        assert updated.comment == "Only comment"
        assert updated.is_international is True
        assert [row.name for row in updated.additional_teams.all()] == ["Keep Team"]
        assert [row.official_id for row in updated.additional_referees.all()] == [2]
        event = FlagFunEvent.objects.get()
        assert event.metadata["changed_fields"] == ["comment"]
        assert event.metadata["actor_role"] == ROLE_ASSOCIATION

    def test_unchanged_update_records_empty_changed_fields(self):
        registration = self.make_registration(
            tournament_name="Same Cup",
            date_from=date(2026, 5, 1),
            date_to=None,
            comment="Same",
            is_international=False,
        )
        FlagFunRegistrationTeam.objects.create(
            registration=registration, name="Same Team"
        )
        FlagFunRegistrationReferee.objects.create(
            registration=registration, official_id=3
        )
        actor = self.fresh(self.sys_admin)
        with self.assertNumQueries(14):
            updated = update_registration(
                actor,
                actor.user,
                registration,
                tournament_name="Same Cup",
                date_from=date(2026, 5, 1),
                date_to=None,
                comment="Same",
                is_international=False,
                additional_teams=[{"name": "Same Team"}],
                additional_referees=[{"official_id": 3}],
            )
        assert updated.tournament_name == "Same Cup"
        event = FlagFunEvent.objects.get()
        assert event.metadata["changed_fields"] == []
        assert event.metadata["actor_role"] == ROLE_ADMIN

    def test_update_recomputes_name_kind_against_other_active_registrations(self):
        registration = self.make_registration(
            tournament_name="Spring Cup", date_from=date(2026, 5, 1)
        )
        self.make_registration(tournament_name="Summer Cup", date_from=date(2026, 6, 1))
        actor = self.fresh(self.submitter)
        with self.assertNumQueries(10):
            update_registration(
                actor,
                actor.user,
                registration,
                tournament_name="summer cup",
            )
        event = FlagFunEvent.objects.get()
        assert event.metadata["name_kind"] == NAME_KIND_EXACT
        assert event.metadata["changed_fields"] == ["tournament_name"]

    # query-assertion-exempt: signature refusal, no DB write
    def test_team_and_association_are_not_update_keywords(self):
        registration = self.make_registration()
        actor = self.fresh(self.submitter)
        for keyword in ("team", "association"):
            with self.subTest(keyword=keyword), pytest.raises(TypeError):
                update_registration(
                    actor, actor.user, registration, **{keyword: self.w.y}
                )

    # query-assertion-exempt: validation outcome, row stays unchanged
    def test_update_validation_error_leaves_row_and_children_untouched(self):
        registration = self.make_registration()
        FlagFunRegistrationTeam.objects.create(
            registration=registration, name="Keep Team"
        )
        actor = self.fresh(self.submitter)
        with pytest.raises(InvalidRegistrationError):
            update_registration(actor, actor.user, registration, tournament_name="   ")
        with pytest.raises(InvalidRegistrationError):
            update_registration(
                actor,
                actor.user,
                registration,
                additional_teams=[{"team": self.w.y, "name": "Both"}],
            )
        registration.refresh_from_db()
        assert registration.tournament_name == "Spring Cup"
        assert [row.name for row in registration.additional_teams.all()] == [
            "Keep Team"
        ]
        assert FlagFunEvent.objects.count() == 0

    # query-assertion-exempt: permission/state outcome, no writes
    def test_update_denied_for_outsiders_and_withdrawn_registration(self):
        registration = self.make_registration()
        for actor in (
            self.fresh(self.assoc_manager_other),
            self.fresh(self.league_admin),
            self.fresh(self.unrelated),
        ):
            with pytest.raises(NotAllowedError):
                update_registration(actor, actor.user, registration, comment="Nope")
        withdrawn = self.make_registration(
            tournament_name="Already Gone", withdrawn_at=timezone.now()
        )
        with pytest.raises(AlreadyWithdrawnError):
            update_registration(
                self.fresh(self.submitter),
                self.submitter.user,
                withdrawn,
                comment="Nope",
            )
        assert FlagFunEvent.objects.count() == 0

    def test_withdraw_sets_fields_hides_from_active_and_records_event(self):
        registration = self.make_registration(
            tournament_name="Withdraw Cup", date_from=date(2026, 5, 1)
        )
        FlagFunRegistrationTeam.objects.create(
            registration=registration, name="Actor Team"
        )
        old_updated_at = registration.updated_at
        actor = self.fresh(self.submitter)
        with self.assertNumQueries(8):
            withdrawn = withdraw_registration(actor, actor.user, registration)
        assert withdrawn.pk == registration.pk
        assert withdrawn.withdrawn_at is not None
        assert withdrawn.withdrawn_by == actor.user
        assert withdrawn.updated_at >= old_updated_at
        assert withdrawn.is_withdrawn
        assert not withdrawn.is_active
        assert active_registration_count(team=self.w.x) == 0
        with self.assertNumQueries(1):
            assert list(active_registrations_for_team(self.w.x)) == []
        with self.assertNumQueries(1):
            assert list(active_registrations_for_association(self.w.association)) == []
        assert tournament_name_suggestions() == []
        event = FlagFunEvent.objects.get()
        assert event.action == FlagFunEvent.ACTION_WITHDRAWN
        assert event.actor_user == actor.user
        assert event.metadata["actor_role"] == ROLE_TEAM
        assert event.metadata["name_kind"] == NAME_KIND_NEW
        assert event.metadata["additional_teams_total"] == 1
        with self.assertNumQueries(0):
            with pytest.raises(AlreadyWithdrawnError):
                withdraw_registration(actor, actor.user, registration)
        assert FlagFunEvent.objects.count() == 1

    def test_manager_and_system_admin_withdraw_with_their_roles(self):
        assoc_registration = self.make_registration(
            tournament_name="Association Withdraw"
        )
        admin_registration = self.make_registration(tournament_name="Admin Withdraw")
        assoc_actor = self.fresh(self.assoc_manager)
        admin_actor = self.fresh(self.sys_admin)
        with self.assertNumQueries(8):
            withdraw_registration(assoc_actor, assoc_actor.user, assoc_registration)
        with self.assertNumQueries(8):
            withdraw_registration(admin_actor, admin_actor.user, admin_registration)
        events = list(FlagFunEvent.objects.order_by("pk"))
        assert [event.metadata["actor_role"] for event in events] == [
            ROLE_ASSOCIATION,
            ROLE_ADMIN,
        ]

    # query-assertion-exempt: permission outcome, no writes
    def test_withdraw_denied_for_outsiders(self):
        registration = self.make_registration()
        for actor in (
            self.fresh(self.assoc_manager_other),
            self.fresh(self.league_admin),
            self.fresh(self.unrelated),
        ):
            with pytest.raises(NotAllowedError):
                withdraw_registration(actor, actor.user, registration)
        registration.refresh_from_db()
        assert registration.withdrawn_at is None
        assert FlagFunEvent.objects.count() == 0

    # query-assertion-exempt: role helper truth table over a fixed row
    def test_actor_role_fallback_is_team(self):
        registration = self.make_registration()
        with self.assertNumQueries(1):
            assert actor_role_for(self.fresh(self.unrelated), registration) == ROLE_TEAM
        with self.assertNumQueries(0):
            assert actor_role_for(ANONYMOUS, registration) == ROLE_TEAM
