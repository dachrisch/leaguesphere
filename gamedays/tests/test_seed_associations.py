"""seed_associations hierarchy and explicit league mapping (#3563)."""

from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from gamedays.models import Association, Club, League, Team
from gamedays.tests.setup_factories.factories import (
    AssociationFactory,
    ClubFactory,
    LeagueFactory,
    TeamFactory,
)


def run(*args):
    out = StringIO()
    call_command("seed_associations", *args, stdout=out)
    return out.getvalue()


class TestSeedAssociations(TestCase):
    def setUp(self):
        self.bavaria = AssociationFactory(abbr="AFVBy", name="AFV Bayern")
        self.lux = AssociationFactory(abbr="LUX", name="Luxembourg")
        self.ohne = AssociationFactory(abbr="OHNE", name="Ohne Verband")
        self.dffl = LeagueFactory(name="DFFL Herren")
        self.schul = LeagueFactory(name="AFVD Schul Flag Bowl")
        self.state = LeagueFactory(name="Landesliga Bayern")
        self.ambiguous = LeagueFactory(name="Regionalliga")
        self.team = TeamFactory(name="Unassigned Team", description="Unassigned Team")
        self.club = ClubFactory(name="Unassigned Club")

    # query-assertion-exempt: management command outcome, not a query budget
    def test_hierarchy_and_explicit_mapping_are_idempotent(self):
        output = run()
        assert "associations:" in output
        assert "unassigned:" in output
        ifaf = Association.objects.get(abbr="IFAF")
        afvd = Association.objects.get(abbr="AFVD")
        assert afvd.parent == ifaf
        assert ifaf.parent is None
        assert Association.objects.get(abbr="AFVBy").parent == afvd
        assert Association.objects.get(abbr="LUX").parent == ifaf
        assert Association.objects.get(abbr="OHNE").parent is None
        assert League.objects.get(pk=self.dffl.pk).association == afvd
        assert League.objects.get(pk=self.schul.pk).association == afvd
        assert League.objects.get(pk=self.state.pk).association.abbr == "AFVBy"
        assert League.objects.get(pk=self.ambiguous.pk).association is None
        intermediate_count = Association.objects.count()

        run()
        assert Association.objects.count() == intermediate_count
        assert League.objects.get(pk=self.dffl.pk).association == afvd

    # query-assertion-exempt: management command outcome, not a query budget
    def test_dry_run_writes_nothing(self):
        output = run("--dry-run")
        assert "DFFL Herren" in output
        assert "unassigned:" in output
        assert not Association.objects.filter(abbr__in=["IFAF", "AFVD"]).exists()
        assert League.objects.get(pk=self.dffl.pk).association is None
        self.lux.refresh_from_db()
        assert self.lux.parent is None

    # query-assertion-exempt: management command report outcome, not a query budget
    def test_report_lists_unassigned_entities_and_ohne_stays_parentless(self):
        output = run()
        assert "Regionalliga" in output
        assert "unassigned:" in output
        assert Association.objects.get(abbr="OHNE").parent is None

    # query-assertion-exempt: management command outcome, not a query budget
    def test_dry_run_plans_parent_fixes_and_skips_unknown_association(self):
        AssociationFactory(abbr="IFAF", name="IFAF")
        federal = AssociationFactory(abbr="AFVD", name="AFVD", parent=self.bavaria)
        self.bavaria.parent = self.ohne
        self.bavaria.save(update_fields=["parent"])
        self.ohne.parent = self.bavaria
        self.ohne.save(update_fields=["parent"])
        LeagueFactory(name="Landesliga Berlin")
        output = run("--dry-run")
        assert "unknown association AFVBerlin" in output
        federal.refresh_from_db()
        self.bavaria.refresh_from_db()
        self.ohne.refresh_from_db()
        assert federal.parent_id == self.bavaria.pk
        assert self.bavaria.parent == self.ohne
        assert self.ohne.parent_id == self.bavaria.pk

    # query-assertion-exempt: management command outcome, not a query budget
    def test_normal_run_clears_ohne_parent_and_saves_parents(self):
        self.ohne.parent = self.bavaria
        self.ohne.save(update_fields=["parent"])
        run()
        self.ohne.refresh_from_db()
        self.bavaria.refresh_from_db()
        assert self.ohne.parent_id is None
        assert self.bavaria.parent.abbr == "AFVD"

    # query-assertion-exempt: management command report outcome, not a query budget
    def test_report_other_associations_when_none_exist(self):
        self.bavaria.delete()
        self.lux.delete()
        self.ohne.delete()
        output = run()
        lines = output.strip().splitlines()
        assert any("created" in line for line in lines)
        assert not any(
            line.startswith("associations: ") and "created" not in line
            for line in lines
        )
