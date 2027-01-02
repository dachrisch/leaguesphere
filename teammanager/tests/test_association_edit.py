"""Association profile edit UI, parent rule and audit trail (#3556)."""

import io
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from gamedays.models import Association, AssociationHistoryEntry
from teammanager.association_edit import AssociationForm, _is_sysadmin
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


def png_upload(name="association.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (2, 2), (0, 128, 0)).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class AssociationEditFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.association = Association.objects.create(abbr="AFVD", name="AFVD")
        cls.other = Association.objects.create(abbr="OTHER", name="Other")
        cls.admin = User.objects.create_user("assoc-edit-admin")
        Grant.objects.grant(
            cls.admin,
            preset="ASSOCIATION_ADMIN",
            association=cls.association,
            by=SYSTEM,
        )
        cls.other_admin = User.objects.create_user("assoc-edit-other-admin")
        Grant.objects.grant(
            cls.other_admin,
            preset="ASSOCIATION_ADMIN",
            association=cls.other,
            by=SYSTEM,
        )
        cls.sa = User.objects.create_user("assoc-edit-sa")
        Grant.objects.grant(cls.sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        cls.regular = User.objects.create_user("assoc-edit-regular")
        cls.staff = User.objects.create_user("assoc-edit-staff", is_staff=True)

    def setUp(self):
        pin_request_path_caches()
        set_rollout(league="platform", area="associations", mode="on")
        self.media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)
        media_override = override_settings(MEDIA_ROOT=self.media_root)
        media_override.enable()
        self.addCleanup(media_override.disable)

    def url(self, association=None):
        return reverse(
            "association-edit",
            kwargs={"slug": (association or self.association).slug},
        )

    def detail_url(self, association=None):
        return reverse(
            "association-detail",
            kwargs={"slug": (association or self.association).slug},
        )

    def form_data(self, **overrides):
        data = {
            "name": self.association.name,
            "abbr": self.association.abbr,
            "slug": self.association.slug,
            "homepage": "https://new.example",
            "facebook": "https://facebook.com/afvd",
            "instagram": "https://instagram.com/afvd",
            "youtube": "https://youtube.com/@afvd",
        }
        data.update(overrides)
        return data


class AssociationEditAccessTest(AssociationEditFixture):
    # query-assertion-exempt: access matrix outcome; the page budget is pinned in test_query_budget
    def test_access_matrix_and_parent_field_visibility(self):
        self.client.force_login(self.admin)
        page = self.client.get(self.url())
        assert page.status_code == 200
        assert "parent" not in page.context["form"].fields
        assert self.client.get(self.url(self.other)).status_code == 403
        self.client.force_login(self.other_admin)
        assert self.client.get(self.url()).status_code == 403
        self.client.force_login(self.regular)
        assert self.client.get(self.url()).status_code == 403
        self.client.logout()
        response = self.client.get(self.url())
        assert response.status_code == 302
        assert response["Location"].startswith(reverse("login"))
        self.client.force_login(self.sa)
        sa_page = self.client.get(self.url())
        assert sa_page.status_code == 200
        assert "parent" in sa_page.context["form"].fields
        # staff stays the legacy answer while the area is off
        set_rollout(league="platform", area="associations", mode="off")
        self.client.force_login(self.staff)
        assert self.client.get(self.url()).status_code == 200

    # query-assertion-exempt: access rule outcome; an invalid save writes nothing
    def test_direct_post_by_a_non_holder_is_refused(self):
        self.client.force_login(self.other_admin)
        response = self.client.post(self.url(), self.form_data(name="Hijacked"))
        assert response.status_code == 403
        self.association.refresh_from_db()
        assert self.association.name == "AFVD"
        assert not AssociationHistoryEntry.objects.exists()

    # query-assertion-exempt: parent rule outcome; no write on the refusal
    def test_parent_change_is_refused_for_association_admin(self):
        self.client.force_login(self.admin)
        response = self.client.post(self.url(), self.form_data(parent=self.other.pk))
        assert response.status_code == 403
        self.association.refresh_from_db()
        assert self.association.parent_id is None
        assert not AssociationHistoryEntry.objects.exists()

    # query-assertion-exempt: dashboard button markup outcome
    def test_dashboard_shows_edit_and_history_buttons_only_for_holders(self):
        detail = self.detail_url()
        account = self.client.get(detail).content.decode()
        assert self.url() not in account
        assert (
            reverse("association-history", kwargs={"slug": self.association.slug})
            not in account
        )
        self.client.force_login(self.admin)
        manager = self.client.get(detail).content.decode()
        assert self.url() in manager
        assert (
            reverse("association-history", kwargs={"slug": self.association.slug})
            in manager
        )
        self.client.force_login(self.other_admin)
        other = self.client.get(detail).content.decode()
        assert self.url() not in other


class AssociationEditWriteTest(AssociationEditFixture):
    # query-assertion-exempt: successful edit writes fields and an audit entry
    def test_edit_saves_fields_logo_and_records_history_diff(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            self.url(),
            self.form_data(name="AFVD Neu", logo=png_upload(), parent=""),
        )
        assert response.status_code == 302
        assert response["Location"] == self.detail_url()
        self.association.refresh_from_db()
        assert self.association.name == "AFVD Neu"
        assert self.association.homepage == "https://new.example"
        assert self.association.logo.name.startswith("association_logos/")
        entry = AssociationHistoryEntry.objects.get(association=self.association)
        assert entry.actor == self.admin
        assert entry.action == "updated"
        assert entry.changes["name"] == {"old": "AFVD", "new": "AFVD Neu"}
        assert entry.changes["logo"]["new"] == self.association.logo.name
        assert entry.note

    # query-assertion-exempt: parent rule outcome; sysadmin change audited
    def test_system_admin_can_change_parent_and_it_is_audited(self):
        self.client.force_login(self.sa)
        response = self.client.post(self.url(), self.form_data(parent=self.other.pk))
        assert response.status_code == 302
        self.association.refresh_from_db()
        assert self.association.parent == self.other
        entry = AssociationHistoryEntry.objects.get(association=self.association)
        assert entry.action == "parent_changed"
        assert entry.changes["parent"] == {"old": "", "new": "OTHER"}
        assert entry.actor == self.sa

    # query-assertion-exempt: an invalid form saves nothing and records no audit
    def test_invalid_url_shows_form_errors_and_does_not_audit(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            self.url(), self.form_data(homepage="ftp://invalid.example")
        )
        assert response.status_code == 200
        assert response.context["form"].errors["homepage"]
        self.association.refresh_from_db()
        assert self.association.homepage == ""
        assert not AssociationHistoryEntry.objects.exists()

    def test_edit_page_query_budget_is_flat(self):
        self.client.force_login(self.admin)
        self.client.get(self.url())  # warm one-time caches
        with self.assertNumQueries(6):
            response = self.client.get(self.url())
        assert response.status_code == 200

    # query-assertion-exempt: server-side write recheck outcome
    def test_post_rechecks_allowed_before_saving(self):
        from unittest import mock

        from teammanager.association_edit import AssociationEditView

        self.client.force_login(self.admin)
        with mock.patch.object(AssociationEditView, "_allowed", return_value=False):
            response = self.client.post(self.url(), self.form_data(name="Hijacked"))
        assert response.status_code == 403
        self.association.refresh_from_db()
        assert self.association.name == "AFVD"
        assert not AssociationHistoryEntry.objects.exists()

    def test_form_default_and_sysadmin_helper_branches(self):
        with self.assertNumQueries(0):
            assert (
                "parent"
                in AssociationForm(instance=Association(), sysadmin=True).fields
            )
            assert "parent" not in AssociationForm(user=self.admin).fields
            from types import SimpleNamespace

            request = RequestFactory().post("/")
            request.user = SimpleNamespace(is_superuser=True)
            assert _is_sysadmin(request) is True
            request.user = SimpleNamespace(is_authenticated=False, is_superuser=False)
            assert _is_sysadmin(request) is False
