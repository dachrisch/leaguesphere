"""Association officials aggregate branches (#3564)."""

from datetime import date, timedelta

from django.test import TestCase

from gamedays.models import Association, Club, Team
from officials.models import Official, OfficialLicense, OfficialLicenseHistory
from officials.service.association_officials_metrics import (
    association_license_breakdown,
    association_officials_queryset,
)


class AssociationOfficialsMetricsBranchTest(TestCase):
    def setUp(self):
        self.today = date.today()
        self.association = Association.objects.create(abbr="AFX", name="AFX")
        self.club = Club.objects.create(name="Club", association=self.association)
        self.team = Team.objects.create(
            name="Team",
            description="Team",
            location="x",
            club=self.club,
            association=self.association,
        )

    def official(self, first, license_name, created):
        official = Official.objects.create(
            first_name=first,
            last_name="Test",
            team=self.team,
            association=self.association,
        )
        licence = OfficialLicense.objects.get_or_create(name=license_name)[0]
        OfficialLicenseHistory.objects.create(
            official=official, license=licence, created_at=created
        )
        return official

    def test_empty_association_breakdown_is_all_zero(self):
        empty = Association.objects.create(abbr="EMPTY", name="Empty")
        with self.assertNumQueries(1):
            assert association_license_breakdown(empty, self.today.year) == {
                "total": 0,
                "F1": 0,
                "F2": 0,
                "F3": 0,
                "F4": 0,
                "no_license": 0,
            }

    # query-assertion-exempt: count differs with queryset prefetch; branch outcome asserted
    def test_valid_expired_and_non_matching_licences_are_counted(self):
        self.official("Valid", "F1", self.today)
        self.official("Expired", "F1", self.today - timedelta(days=400))
        self.official("Other", "C-Lizenz", self.today)
        breakdown = association_license_breakdown(
            self.association, self.today.year, today=self.today
        )
        assert breakdown == {
            "total": 3,
            "F1": 1,
            "F2": 0,
            "F3": 0,
            "F4": 0,
            "no_license": 2,
        }

    # query-assertion-exempt: filter branches of the queryset; outcomes asserted
    def test_queryset_default_unlicensed_all_and_invalid_year(self):
        valid = self.official("Valid", "F1", self.today)
        expired = self.official("Expired", "F2", self.today - timedelta(days=400))
        other = self.official("Other", "C-Lizenz", self.today)
        unlicensed = Official.objects.create(
            first_name="No",
            last_name="History",
            team=self.team,
            association=self.association,
        )
        assert list(association_officials_queryset(self.association, "bad-year")) == [
            valid
        ]
        assert list(
            association_officials_queryset(
                self.association, self.today.year, license_filter="all"
            )
        ) == sorted(
            [valid, expired, other, unlicensed],
            key=lambda o: (o.last_name, o.first_name, o.pk),
        )
        assert list(
            association_officials_queryset(
                self.association, self.today.year, license_filter="unlicensed"
            )
        ) == sorted(
            [expired, other, unlicensed],
            key=lambda o: (o.last_name, o.first_name, o.pk),
        )
