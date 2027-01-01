"""Flag & Fun registration model constraints and relations (#3134)."""

from datetime import date, timedelta

import pytest
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from gamedays.models import (
    Association,
    FlagFunEvent,
    FlagFunRegistration,
    FlagFunRegistrationReferee,
    FlagFunRegistrationTeam,
    Team,
)


class FlagFunModelTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.association = Association.objects.create(abbr="FF", name="Flag & Fun")
        cls.other_association = Association.objects.create(
            abbr="FF2", name="Flag & Fun Two"
        )
        cls.team = Team.objects.create(
            name="Team A",
            description="Team A",
            location="x",
            association=cls.association,
        )
        cls.other_team = Team.objects.create(
            name="Team B",
            description="Team B",
            location="x",
            association=cls.association,
        )
        cls.user = User.objects.create_user("flagfun-model-user")

    def make_registration(self, **overrides):
        values = {
            "team": self.team,
            "association": self.association,
            "tournament_name": "Spring Cup",
            "date_from": date(2026, 5, 1),
            "contact_name": "Model User",
            "created_by": self.user,
        }
        values.update(overrides)
        return FlagFunRegistration.objects.create(**values)

    # query-assertion-exempt: asserts DB constraints, not a query budget
    def test_date_range_constraint(self):
        self.make_registration(date_to=None)
        self.make_registration(
            tournament_name="One Day",
            date_from=date(2026, 5, 2),
            date_to=date(2026, 5, 2),
        )
        self.make_registration(
            tournament_name="Three Days",
            date_from=date(2026, 5, 3),
            date_to=date(2026, 5, 5),
        )
        with pytest.raises(IntegrityError), transaction.atomic():
            self.make_registration(
                tournament_name="Backwards",
                date_from=date(2026, 5, 5),
                date_to=date(2026, 5, 4),
            )
        assert FlagFunRegistration.objects.count() == 3

    # query-assertion-exempt: asserts DB constraints, not a query budget
    def test_additional_team_is_exactly_team_or_free_text_name(self):
        registration = self.make_registration()
        known = FlagFunRegistrationTeam.objects.create(
            registration=registration, team=self.other_team
        )
        free = FlagFunRegistrationTeam.objects.create(
            registration=registration, name="Guest Team"
        )
        assert known.name == ""
        assert free.team is None
        for bad in (
            dict(team=self.other_team, name="Both"),
            dict(team=None, name=""),
        ):
            with (
                self.subTest(bad=bad),
                pytest.raises(IntegrityError),
                transaction.atomic(),
            ):
                FlagFunRegistrationTeam.objects.create(registration=registration, **bad)
        assert (
            FlagFunRegistrationTeam.objects.filter(registration=registration).count()
            == 2
        )

    # query-assertion-exempt: asserts DB constraints, not a query budget
    def test_additional_referee_needs_official_or_name(self):
        registration = self.make_registration()
        known = FlagFunRegistrationReferee.objects.create(
            registration=registration, official_id=42
        )
        name_only = FlagFunRegistrationReferee.objects.create(
            registration=registration, name="Referee Free Text"
        )
        both = FlagFunRegistrationReferee.objects.create(
            registration=registration, official_id=7, name="Ref Snapshot"
        )
        assert known.name == ""
        assert name_only.official_id is None
        assert both.official_id == 7 and both.name == "Ref Snapshot"
        with pytest.raises(IntegrityError), transaction.atomic():
            FlagFunRegistrationReferee.objects.create(
                registration=registration, official_id=None, name=""
            )
        assert (
            FlagFunRegistrationReferee.objects.filter(registration=registration).count()
            == 3
        )

    # query-assertion-exempt: cascade truth table over fixed rows
    def test_deleting_registration_cascades_children_but_keeps_events(self):
        registration = self.make_registration()
        FlagFunRegistrationTeam.objects.create(registration=registration, name="Guest")
        FlagFunRegistrationReferee.objects.create(
            registration=registration, official_id=3
        )
        event = FlagFunEvent.objects.create(
            actor_user=self.user, action=FlagFunEvent.ACTION_CREATED
        )
        registration_pk = registration.pk

        registration.delete()

        assert not FlagFunRegistration.objects.filter(pk=registration_pk).exists()
        assert not FlagFunRegistrationTeam.objects.filter(
            registration_id=registration_pk
        ).exists()
        assert not FlagFunRegistrationReferee.objects.filter(
            registration_id=registration_pk
        ).exists()
        assert FlagFunEvent.objects.filter(pk=event.pk).exists()

    # query-assertion-exempt: PROTECT truth table over fixed rows
    def test_team_and_association_are_protected_while_referenced(self):
        registration = self.make_registration()
        FlagFunRegistrationTeam.objects.create(
            registration=registration, team=self.other_team
        )

        with pytest.raises(ProtectedError):
            self.team.delete()
        with pytest.raises(ProtectedError):
            self.association.delete()
        with pytest.raises(ProtectedError), transaction.atomic():
            self.other_team.delete()
        assert FlagFunRegistration.objects.filter(pk=registration.pk).exists()

    # query-assertion-exempt: ordering and manager truth table, reads asserted in service tests
    def test_active_manager_ordering_and_properties(self):
        older = self.make_registration(
            tournament_name="Older", date_from=date(2026, 5, 1)
        )
        newer = self.make_registration(
            tournament_name="Newer", date_from=date(2026, 6, 1)
        )
        withdrawn = self.make_registration(
            tournament_name="Withdrawn",
            date_from=date(2026, 7, 1),
            withdrawn_at=timezone.now(),
        )
        assert older.is_active and not older.is_withdrawn
        assert withdrawn.is_withdrawn and not withdrawn.is_active
        assert list(
            FlagFunRegistration.objects.active().values_list("pk", flat=True)
        ) == [newer.pk, older.pk]
        assert list(FlagFunRegistration.objects.values_list("pk", flat=True)) == [
            withdrawn.pk,
            newer.pk,
            older.pk,
        ]
        assert str(older) == f"{self.team.pk}: Older (2026-05-01)"

    # query-assertion-exempt: model __str__ and child ordering truth table
    def test_child_and_event_display_strings_and_ordering(self):
        registration = self.make_registration()
        first_free = FlagFunRegistrationTeam.objects.create(
            registration=registration, name="First"
        )
        second = FlagFunRegistrationTeam.objects.create(
            registration=registration, team=self.other_team
        )
        ref = FlagFunRegistrationReferee.objects.create(
            registration=registration, official_id=9
        )
        event = FlagFunEvent.objects.create(action=FlagFunEvent.ACTION_EDITED)
        assert list(
            FlagFunRegistrationTeam.objects.filter(
                registration=registration
            ).values_list("pk", flat=True)
        ) == [first_free.pk, second.pk]
        assert str(second) == f"{registration.pk}: {self.other_team.pk}"
        assert str(first_free) == f"{registration.pk}: First"
        assert str(ref) == f"{registration.pk}: 9"
        assert str(event) == f"edited/success ({event.created_at})"
        assert event.outcome == FlagFunEvent.OUTCOME_SUCCESS
        assert event.metadata == {}
        assert event.reason == ""

    # query-assertion-exempt: constraint outcome over fixed rows
    def test_registration_defaults_and_same_day_range(self):
        start = date(2026, 5, 1)
        registration = FlagFunRegistration.objects.create(
            team=self.team,
            association=self.association,
            tournament_name="Defaults",
            date_from=start,
            date_to=start + timedelta(days=0),
        )
        assert registration.date_to == start + timedelta(days=0)
        assert registration.comment == ""
        assert registration.is_international is False
        assert registration.withdrawn_at is None
        assert registration.withdrawn_by is None
        assert registration.contact_user is None
        assert registration.contact_name == ""
