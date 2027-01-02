"""Association history page: gated, paginated, query-flat audit trail (#3556)."""

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from gamedays.models import Association, AssociationHistoryEntry
from gamedays.service.association_history_service import AssociationHistoryService
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from teammanager.association_history import (
    ASSOCIATION_HISTORY_PAGE_SIZE,
    history_changes,
)


class AssociationHistoryFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.association = Association.objects.create(abbr="AFVD", name="AFVD")
        cls.other = Association.objects.create(abbr="OTHER", name="Other")
        cls.admin = User.objects.create_user("assoc-history-admin")
        Grant.objects.grant(
            cls.admin,
            preset="ASSOCIATION_ADMIN",
            association=cls.association,
            by=SYSTEM,
        )
        cls.other_admin = User.objects.create_user("assoc-history-other-admin")
        Grant.objects.grant(
            cls.other_admin,
            preset="ASSOCIATION_ADMIN",
            association=cls.other,
            by=SYSTEM,
        )
        cls.regular = User.objects.create_user("assoc-history-regular")
        cls.staff = User.objects.create_user("assoc-history-staff", is_staff=True)

    def setUp(self):
        pin_request_path_caches()
        set_rollout(league="platform", area="associations", mode="on")
        self.entry = AssociationHistoryService.record(
            actor=self.admin,
            action="updated",
            association=self.association,
            changes={
                "name": {"old": "Alt", "new": "AFVD"},
                "custom": "Wert",
                "parent": {"old": "", "new": "Other"},
            },
            note="Korrektur",
        )

    def url(self, association=None):
        return reverse(
            "association-history",
            kwargs={"slug": (association or self.association).slug},
        )

    # query-assertion-exempt: access matrix outcome; page budget pinned below
    def test_history_requires_association_manage(self):
        assert self.client.get(self.url()).status_code == 302
        for user in (self.regular, self.other_admin):
            self.client.force_login(user)
            assert self.client.get(self.url()).status_code == 403
        self.client.force_login(self.admin)
        assert self.client.get(self.url()).status_code == 200
        self.client.force_login(self.other_admin)
        assert self.client.get(self.url(self.association)).status_code == 403

    # query-assertion-exempt: legacy staff rule while the area is off
    def test_staff_legacy_rule_while_area_is_off(self):
        set_rollout(league="platform", area="associations", mode="off")
        self.client.force_login(self.staff)
        assert self.client.get(self.url()).status_code == 200

    # query-assertion-exempt: rendered diff outcome; page budget pinned below
    def test_renders_diff_actor_and_action(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.url())
        assert response.status_code == 200
        content = response.content.decode()
        assert "assoc-history-admin" in content
        assert "Name: Alt → AFVD" in content
        assert "Korrektur" in content
        assert len(response.context["entries"]) == 1

    # query-assertion-exempt: pagination outcome; page budget pinned below
    def test_history_is_paginated(self):
        extra = ASSOCIATION_HISTORY_PAGE_SIZE + 4
        AssociationHistoryEntry.objects.bulk_create(
            [
                AssociationHistoryEntry(
                    association=self.association,
                    actor=self.admin,
                    action="updated",
                    changes={},
                )
                for _ in range(extra)
            ]
        )
        self.client.force_login(self.admin)
        first = self.client.get(self.url())
        second = self.client.get(self.url(), {"page": 2})
        assert first.context["is_paginated"] is True
        assert len(first.context["entries"]) == ASSOCIATION_HISTORY_PAGE_SIZE
        assert (
            len(second.context["entries"]) == extra + 1 - ASSOCIATION_HISTORY_PAGE_SIZE
        )
        assert "?page=2" in first.content.decode()

    def test_page_query_count_is_flat(self):
        self.client.force_login(self.admin)
        self.client.get(self.url())  # warm one-time caches
        extra = ASSOCIATION_HISTORY_PAGE_SIZE - 1
        AssociationHistoryEntry.objects.bulk_create(
            [
                AssociationHistoryEntry(
                    association=self.association,
                    actor=self.admin,
                    action="updated",
                    changes={},
                )
                for _ in range(extra)
            ]
        )
        with self.assertNumQueries(8):
            response = self.client.get(self.url())
        assert response.status_code == 200
        assert len(response.context["entries"]) == ASSOCIATION_HISTORY_PAGE_SIZE

    # query-assertion-exempt: pure diff-rendering helper outcome
    def test_history_changes_handles_subject_scalar_and_unknown_fields(self):
        entry = AssociationHistoryEntry(
            changes={
                "parent": {"id": 7, "name": "Oberverband"},
                "custom": "Wert",
                "name": {"old": "A", "new": "B"},
            }
        )
        rows = history_changes(entry)
        assert ("Überverband", "", "Oberverband (#7)") in rows
        assert ("custom", "", "Wert") in rows
        assert ("Name", "A", "B") in rows
