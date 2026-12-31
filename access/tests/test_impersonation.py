"""F5 feature (#3476): SYSTEM_ADMIN "view as user" (session swap, read-only)."""

from types import SimpleNamespace

from django.contrib.admin.sites import site
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from knox.models import AuthToken

from access import impersonation
from access.admin import ImpersonationAuditAdmin
from access.models import SYSTEM, Grant, ImpersonationAudit
from access.service.rollout import set_rollout
from access.tests.world import World
from access.views.impersonation import ImpersonationStartView
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials import identity as official_identity
from officials.constants import MOODLE_LOGGED_IN_USER


@override_settings(AUTHZ_CONTEXT=True)
class ImpersonationBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.sa = User.objects.create_user("sa", email="sa@example.org")
        Grant.objects.grant(cls.sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        cls.target = User.objects.create_user(
            "max2", email="max2@example.org", first_name="Max", last_name="Muster"
        )
        cls.other_sa = User.objects.create_user("other-sa")
        Grant.objects.grant(cls.other_sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        cls.superuser = User.objects.create_superuser("root")
        cls.inactive = User.objects.create_user("gone", is_active=False)

    def setUp(self):
        set_rollout(league=self.w.a, area="people", mode="on")
        set_rollout(league=self.w.a, area="rosters", mode="on")

    def url(self, name, **kwargs):
        return reverse(name, kwargs=kwargs)

    def start(self, user=None, as_user=None):
        self.client.force_login(as_user or self.sa)
        return self.client.post(
            self.url("access-impersonate-start"), {"user": (user or self.target).pk}
        )

    def whoami(self):
        response = self.client.get(self.url("access-my"))
        return response.wsgi_request.user


class PickerTest(ImpersonationBase):
    # query-assertion-exempt: page gate bytes; the candidate query count is one query (candidates())
    def test_picker_gate(self):
        url = self.url("access-impersonate")
        response = self.client.get(url)
        assert response.status_code == 302 and "/login/" in response["Location"]
        self.client.force_login(self.target)
        assert self.client.get(url).status_code == 403
        self.client.force_login(self.sa)
        assert self.client.get(url).status_code == 200

    # query-assertion-exempt: rule outcome of the candidate filter (single query)
    def test_candidates_filter_eligibility_and_match_fields(self):
        response = self.client.get(self.url("access-impersonate"))
        self.client.force_login(self.sa)
        response = self.client.get(self.url("access-impersonate"), {"q": "max"})
        names = [u.username for u in response.context["results"]]
        assert "max2" in names
        assert "sa" not in names and "other-sa" not in names and "root" not in names
        assert "gone" not in names
        by_email = self.client.get(
            self.url("access-impersonate"), {"q": "max2@example"}
        )
        assert [u.pk for u in by_email.context["results"]] == [self.target.pk]
        by_name = self.client.get(self.url("access-impersonate"), {"q": "muster"})
        assert [u.pk for u in by_name.context["results"]] == [self.target.pk]
        too_short = self.client.get(self.url("access-impersonate"), {"q": "m"})
        assert too_short.context["results"] == [] and too_short.context["too_short"]
        assert "mindestens zwei" in too_short.content.decode()

    # query-assertion-exempt: the account menu link bytes; the access header's query budget is its own
    def test_account_menu_link_for_system_admin_only(self):
        self.client.force_login(self.sa)
        pin_request_path_caches()
        admin_page = self.client.get(self.url("access-my"))
        assert self.url("access-impersonate") in admin_page.content.decode()
        self.client.force_login(self.target)
        pin_request_path_caches()
        user_page = self.client.get(self.url("access-my"))
        assert self.url("access-impersonate") not in user_page.content.decode()


class StartTest(ImpersonationBase):
    # query-assertion-exempt: session swap and audit row outcome; no page budget
    def test_start_swaps_the_session_and_audits(self):
        response = self.start()
        assert response.status_code == 303
        assert response["Location"] == self.url("home")
        audit = ImpersonationAudit.objects.get()
        assert (audit.admin_id, audit.target_id) == (self.sa.pk, self.target.pk)
        assert audit.ended_at is None
        assert audit.admin_label == f"user:{self.sa.pk}"
        state = self.client.session[impersonation.SESSION_KEY]
        assert state["admin_id"] == self.sa.pk and state["admin_username"] == "sa"
        assert (state["target_id"], state["audit_id"]) == (self.target.pk, audit.pk)
        # the next request runs as the target
        response = self.client.get(self.url("access-my"))
        assert response.wsgi_request.user == self.target
        body = response.content.decode()
        assert 'id="impersonation-banner"' in body
        assert "Zurück zu sa" in body and "Änderungen sind gesperrt" in body

    # query-assertion-exempt: session key snapshot/restore outcome
    def test_start_clears_target_state_and_stop_restores_admin_state(self):
        self.client.force_login(self.sa)
        session = self.client.session
        session["active_league"] = self.w.a.pk
        session[MOODLE_LOGGED_IN_USER] = self.w.official.pk
        session.save()
        self.client.post(self.url("access-impersonate-start"), {"user": self.target.pk})
        session = self.client.session
        assert "active_league" not in session
        assert MOODLE_LOGGED_IN_USER not in session
        audit = ImpersonationAudit.objects.get()
        response = self.client.post(self.url("access-impersonate-stop"))
        assert response.status_code == 303
        assert self.whoami() == self.sa
        session = self.client.session
        assert session["active_league"] == self.w.a.pk
        assert session[MOODLE_LOGGED_IN_USER] == self.w.official.pk
        assert impersonation.SESSION_KEY not in session
        audit.refresh_from_db()
        assert audit.ended_at is not None

    # query-assertion-exempt: rule outcomes for invalid targets and callers
    def test_invalid_targets_and_callers_are_refused(self):
        url = self.url("access-impersonate-start")
        for target in (
            self.sa,
            self.superuser,
            self.other_sa,
            self.inactive,
            None,
        ):
            data = {"user": target.pk if target is not None else 999999}
            self.client.force_login(self.sa)
            response = self.client.post(url, data)
            assert response.status_code == 303
            assert response["Location"] == self.url("access-impersonate")
            assert impersonation.SESSION_KEY not in self.client.session
            assert ImpersonationAudit.objects.count() == 0
            assert self.whoami() == self.sa
        self.client.force_login(self.sa)
        response = self.client.post(url, {"user": "abc"})
        assert response.status_code == 303 and ImpersonationAudit.objects.count() == 0
        # non-system-admin and anonymous callers
        self.client.force_login(self.target)
        assert self.client.post(url, {"user": self.sa.pk}).status_code == 403
        self.client.logout()
        response = self.client.post(url, {"user": self.target.pk})
        assert response.status_code == 302 and "/login/" in response["Location"]
        # GET is not allowed
        self.client.force_login(self.sa)
        assert self.client.get(url).status_code == 405

    # query-assertion-exempt: redirect target outcome
    def test_start_redirects_to_a_safe_next(self):
        self.client.force_login(self.sa)
        response = self.client.post(
            self.url("access-impersonate-start"),
            {"user": self.target.pk, "next": "/access/my/"},
        )
        assert response.status_code == 303 and response["Location"] == "/access/my/"
        self.client.post(self.url("access-impersonate-stop"))
        self.client.force_login(self.sa)
        response = self.client.post(
            self.url("access-impersonate-start"),
            {"user": self.target.pk, "next": "https://evil.example/x"},
        )
        assert response["Location"] == self.url("home")

    # query-assertion-exempt: redirect outcome
    def test_starting_while_impersonating_is_refused(self):
        self.start()
        response = self.client.post(
            self.url("access-impersonate-start"), {"user": self.sa.pk}
        )
        assert response.status_code == 403
        picker = self.client.get(self.url("access-impersonate"))
        assert picker.status_code == 302 and picker["Location"] == self.url("home")


class MiddlewareTest(ImpersonationBase):
    # query-assertion-exempt: write-block outcome; no page budget
    def test_writes_are_blocked_including_token_requests(self):
        self.start()
        pin_request_path_caches()
        blocked = self.client.post(self.url("switch-league"), {"league": self.w.a.slug})
        assert blocked.status_code == 403
        assert "Ansicht als Benutzer gesperrt" in blocked.content.decode()
        # reads still work
        assert self.client.get(self.url("access-my")).status_code == 200
        # a Knox token of the admin does not get a write through the session block
        token = AuthToken.objects.create(self.sa)[1]
        token_post = self.client.post(
            self.url("switch-league"),
            {"league": self.w.a.slug},
            HTTP_AUTHORIZATION=f"Token {token}",
        )
        assert token_post.status_code == 403
        # an unknown scorecard write path is refused before reaching a view
        api_post = self.client.post(
            "/api/passcheck/gameday/1/scan/", {}, content_type="application/json"
        )
        assert api_post.status_code == 403

    # query-assertion-exempt: logout-stop outcome
    def test_logout_during_impersonation_returns_to_the_admin(self):
        self.start()
        response = self.client.post(self.url("logout"))
        assert response.status_code == 302
        assert self.whoami() == self.sa
        audit = ImpersonationAudit.objects.get()
        assert audit.ended_at is not None
        assert impersonation.SESSION_KEY not in self.client.session

    # query-assertion-exempt: logout outcome without an impersonation session
    def test_plain_logout_still_ends_the_session(self):
        self.client.force_login(self.sa)
        response = self.client.post(self.url("logout"))
        assert response.status_code == 200
        assert "_auth_user_id" not in self.client.session
        assert self.whoami() != self.sa

    # query-assertion-exempt: rule outcomes on the stop route
    def test_stop_without_impersonation(self):
        self.client.force_login(self.sa)
        assert self.client.get(self.url("access-impersonate-stop")).status_code == 405
        assert self.client.post(self.url("access-impersonate-stop")).status_code == 303
        self.client.logout()
        response = self.client.post(self.url("access-impersonate-stop"))
        assert response.status_code == 302 and "/login/" in response["Location"]

    # query-assertion-exempt: banner template bytes in standalone shells
    def test_banner_renders_in_standalone_app_shells(self):
        self.start()
        passcheck = self.client.get("/passcheck/")
        assert passcheck.status_code == 200
        assert 'id="impersonation-banner"' in passcheck.content.decode()
        scorecard = self.client.get("/scorecard/v2/")
        assert scorecard.status_code == 200
        assert 'id="impersonation-banner"' in scorecard.content.decode()
        self.client.post(self.url("access-impersonate-stop"))
        normal = self.client.get("/passcheck/")
        assert 'id="impersonation-banner"' not in normal.content.decode()

    # query-assertion-exempt: rule outcome for a missing/inactive admin account
    def test_stop_with_a_missing_admin_logs_out(self):
        self.start()
        User.objects.filter(pk=self.sa.pk).update(is_active=False)
        response = self.client.post(self.url("access-impersonate-stop"))
        assert response.status_code == 303
        assert self.client.session.get("_auth_user_id") is None
        assert ImpersonationAudit.objects.get().ended_at is not None


class IntegrationTest(ImpersonationBase):
    # query-assertion-exempt: template button bytes on the F5 user page
    def test_user_roles_page_offers_the_view_as_button(self):
        page = self.client.get(self.url("access-roles-user", pk=self.target.pk))
        self.client.force_login(self.sa)
        page = self.client.get(self.url("access-roles-user", pk=self.target.pk))
        body = page.content.decode()
        assert self.url("access-impersonate-start") in body
        assert f'value="{self.target.pk}"' in body
        assert page.context["can_impersonate"] is True
        # no button for superusers or oneself
        for subject in (self.superuser, self.sa):
            page = self.client.get(self.url("access-roles-user", pk=subject.pk))
            assert page.context["can_impersonate"] is False
            assert 'id="impersonate-start"' not in page.content.decode()

    # query-assertion-exempt: admin model policy and append-only guard; the audit lifecycle cost is pinned in the impersonation view tests
    def test_audit_model_is_registered_read_only_and_append_only(self):
        assert isinstance(site._registry[ImpersonationAudit], ImpersonationAuditAdmin)
        row = ImpersonationAudit.objects.create(
            admin=self.sa,
            admin_label=f"user:{self.sa.pk}",
            target=self.target,
            target_label=f"user:{self.target.pk}",
        )
        assert str(row) == f"user:{self.sa.pk} as user:{self.target.pk}"
        try:
            row.save()
        except ValueError as error:
            assert "append-only" in str(error)
        else:  # pragma: no cover - the test fails without the guard
            raise AssertionError("ImpersonationAudit rows must be append-only")
        admin_view = ImpersonationAuditAdmin(ImpersonationAudit, site)
        request = type("Req", (), {"user": self.superuser})()
        assert admin_view.has_view_permission(request) is True
        assert admin_view.has_add_permission(request) is False
        assert admin_view.has_change_permission(request, row) is False
        assert admin_view.has_delete_permission(request, row) is False

    def test_official_session_helpers_snapshot_clear_restore(self):
        session = {
            MOODLE_LOGGED_IN_USER: 7,
            official_identity._SIGNED_OUT: True,
            "keep": 1,
        }
        saved = official_identity.snapshot_session(session)
        assert saved == {
            MOODLE_LOGGED_IN_USER: 7,
            official_identity._SIGNED_OUT: True,
        }
        official_identity.clear_session(session)
        assert session == {"keep": 1}
        session[MOODLE_LOGGED_IN_USER] = 9
        official_identity.restore_session(session, saved)
        assert session == {
            "keep": 1,
            MOODLE_LOGGED_IN_USER: 7,
            official_identity._SIGNED_OUT: True,
        }
        official_identity.restore_session(session, {})
        assert MOODLE_LOGGED_IN_USER not in session

    # query-assertion-exempt: corrupt-session guard outcome; the page query budget is pinned in the request-context cost test
    def test_state_of_ignores_corrupt_session_values(self):
        self.client.force_login(self.sa)
        session = self.client.session
        session[impersonation.SESSION_KEY] = "not-a-dict"
        session.save()
        response = self.client.get(self.url("access-my"))
        assert response.context["impersonation"] is None
        assert self.client.post(self.url("access-impersonate-stop")).status_code == 303

    # query-assertion-exempt: direct helper branch outcomes
    def test_state_of_and_close_audit_handle_missing_values(self):
        assert impersonation.state_of(SimpleNamespace()) is None
        assert impersonation.state_of(SimpleNamespace(session={})) is None
        impersonation._close_audit(None)
        assert impersonation.stop_impersonation(SimpleNamespace()) is False

    # query-assertion-exempt: direct view branch; middleware normally refuses the POST first
    def test_start_view_post_refuses_an_impersonating_session_directly(self):
        request = RequestFactory().post(
            self.url("access-impersonate-start"), {"user": self.target.pk}
        )
        request.user = self.sa
        request.session = {impersonation.SESSION_KEY: {"admin_id": self.sa.pk}}
        with self.assertRaises(PermissionDenied):
            ImpersonationStartView.as_view()(request)
