"""Association profile, hierarchy and history (#3549)."""

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils.translation import override

from gamedays.models import Association, AssociationHistoryEntry
from gamedays.service.association_history_service import AssociationHistoryService
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import AssociationFactory


class TestAssociationProfile(TestCase):
    def test_slug_is_derived_from_name_and_explicit_slug_is_kept(self):
        with self.assertNumQueries(2):
            assoc = Association.objects.create(abbr="AFVBy", name="AFV Bayern")
        assert assoc.slug == "afv-bayern"
        with self.assertNumQueries(1):
            explicit = Association.objects.create(
                abbr="X", name="Anderer Verband", slug="av"
            )
        assert explicit.slug == "av"

    # query-assertion-exempt: validation outcome, not a query budget
    def test_social_urls_are_validated(self):
        assoc = Association(abbr="V", name="Verband", homepage="ftp://example.com")
        with self.assertRaises(ValidationError):
            assoc.full_clean()
        with self.assertRaises(ValidationError):
            assoc.save()

    # query-assertion-exempt: validation outcome, not a query budget
    def test_parent_self_and_cycles_are_refused(self):
        root = AssociationFactory(abbr="ROOT", name="Root")
        root.parent = root
        with self.assertRaises(ValidationError):
            root.full_clean()

        child = AssociationFactory(abbr="CHILD", name="Child", parent=root)
        root.parent = child
        with self.assertRaises(ValidationError):
            root.full_clean()

    # query-assertion-exempt: validation outcome, not a query budget
    def test_parent_cycle_not_involving_the_node_is_refused(self):
        first = AssociationFactory(abbr="CYCLE1", name="Cycle One")
        second = AssociationFactory(abbr="CYCLE2", name="Cycle Two", parent=first)
        Association.objects.filter(pk=first.pk).update(parent=second)
        first.refresh_from_db()
        node = Association(abbr="CYCLE-NODE", name="Cycle Node", parent=first)
        with self.assertRaises(ValidationError):
            node.full_clean()
        Association(abbr="NO-PARENT", name="No parent").full_clean()

    # query-assertion-exempt: model save outcome, not a query budget
    def test_updated_at_bumps_on_save(self):
        assoc = AssociationFactory(abbr="BUMP", name="Bump")
        old = assoc.updated_at
        assoc.name = "Bump 2"
        assoc.save()
        assoc.refresh_from_db()
        assert assoc.updated_at > old


class TestAssociationHistory(TestCase):
    def test_record_appends_audited_row(self):
        assoc = AssociationFactory(abbr="HIST", name="History")
        actor = DBSetup().create_new_user("assoc-history-actor", is_staff=True)
        with self.assertNumQueries(1):
            entry = AssociationHistoryService.record(
                actor=actor,
                action="updated",
                association=assoc,
                changes={"name": {"old": "Old", "new": "New"}},
                note="Korrektur",
            )
        assert entry.association == assoc
        assert entry.actor == actor
        assert entry.action == "updated"
        assert entry.changes == {"name": {"old": "Old", "new": "New"}}
        assert entry.note == "Korrektur"

    # query-assertion-exempt: label rendering outcome, not a query budget
    def test_actions_render_in_de_and_en(self):
        assoc = AssociationFactory(abbr="LBL", name="Labels")
        with override("de"):
            entry = AssociationHistoryService.record(None, "created", assoc)
            assert entry.get_action_display() == "Angelegt"
        with override("en"):
            entry = AssociationHistoryService.record(None, "created", assoc)
            assert entry.get_action_display() == "Created"

    def test_history_is_ordered_newest_first_and_cascades(self):
        assoc = AssociationFactory(abbr="ORD", name="Order")
        first = AssociationHistoryService.record(None, "created", assoc)
        second = AssociationHistoryService.record(None, "updated", assoc)
        with self.assertNumQueries(1):
            assert list(
                AssociationHistoryEntry.objects.filter(association=assoc).values_list(
                    "pk", flat=True
                )
            ) == [second.pk, first.pk]
        assoc.delete()
        assert not AssociationHistoryEntry.objects.filter(pk=first.pk).exists()
