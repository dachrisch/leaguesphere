"""R4-7: access requests with derived approvers (R40, R66, R70, D34, D44)."""

from datetime import timedelta
import re
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from access.models import SYSTEM, AccessRequest, Grant, RoleAudit
from access.service import requests as service
from access.service.rollout import set_rollout
from access.tests.test_roles import RolesTestBase
from core.authz import REFUSED_DETAIL, Actor
from core.authz.views import REFUSAL_ATTR, refusal, refusal_scope
from gamedays.models import SeasonLeagueTeam, Team
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


class RequestTestBase(RolesTestBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.sa = User.objects.create_user("sa")
        Grant.objects.grant(cls.sa, preset="SYSTEM_ADMIN", by=SYSTEM)

    def setUp(self):
        self.on()

    def actor(self, user):
        return Actor(user=user)

    def file(self, user, key, scope, reason="bitte"):
        league, team = service.parse_scope(scope)
        return service.file(self.actor(user), service.target(key, league, team), reason)

    def names(self, users):
        return [u.username for u in users]


class ApproversTest(RequestTestBase):
    def test_team_request_goes_to_its_managers_and_league_admins(self):
        t = service.target("SCOREKEEPER", team=self.w.x)
        # the team's leagues, its league's season and its row (D52), the
        # holders, their grants, the users
        with self.assertNumQueries(6):
            found = service.approvers_for(t, requester_id=self.target.pk)
        assert self.names(found) == ["la", "tm"]
        # the requester never approves; the team account holds no people.manage
        assert self.names(service.approvers_for(t, requester_id=self.tm.pk)) == ["la"]

    def test_escalates_one_level_when_nobody_can_grant(self):
        # league B has no admin and Z no manager: the system admins decide
        t = service.target("SCOREKEEPER", team=self.w.z)
        assert self.names(service.approvers_for(t)) == ["sa"]
        t = service.target("LEAGUE_ADMIN", league=self.w.b)
        assert self.names(service.approvers_for(t)) == ["sa"]
        t = service.target("OFFICIALS_COORDINATOR")
        assert self.names(service.approvers_for(t)) == ["sa"]
        # a team manager cannot grant LEAGUE_ADMIN: only the league's admins
        t = service.target("LEAGUE_ADMIN", league=self.w.a)
        assert self.names(service.approvers_for(t)) == ["la"]

    # query-assertion-exempt: validation only, before any query
    def test_what_can_be_asked_for(self):
        for key, scope in (
            ("SYSTEM_ADMIN", {}),
            ("TEAM_ACCOUNT", {"team": self.w.x}),
            ("LEAGUE_ADMIN", {"team": self.w.x}),
            ("nope", {"team": self.w.x}),
            ("gameday.read", {"league": self.w.a}),
            ("league.create", {"league": self.w.a}),
        ):
            with self.assertRaises(service.RequestError, msg=key):
                service.target(key, **{"league": None, "team": None, **scope})
        assert service.target("roster.edit", team=self.w.x).action == "roster.edit"

    def test_parse_scope(self):
        with self.assertNumQueries(2):
            assert service.parse_scope(f"league:{self.w.a.pk}") == (self.w.a, None)
            assert service.parse_scope(f"team:{self.w.x.pk}") == (None, self.w.x)
        with self.assertNumQueries(1):
            assert service.parse_scope("sys") == (None, None)
            for bad in ("", "league:x", "team:99999", "sys:1", "game:1"):
                with self.assertRaises(LookupError):
                    service.parse_scope(bad)


class ClubApproverInboxTest(RequestTestBase):
    """F4: a club manager sees team requests for the club's (and SG) teams."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.club_mgr = User.objects.create_user("clubmgr")
        Grant.objects.grant(
            cls.club_mgr, preset="CLUB_MANAGER", club=cls.w.club_a, by=SYSTEM
        )

    # query-assertion-exempt: inbox membership outcome; the inbox query budget is pinned in InboxCostTest
    def test_a_club_manager_sees_a_team_request_of_the_clubs_team(self):
        row = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        actor = self.actor(self.club_mgr)
        assert service.may_decide(actor, row) is True
        assert [r.pk for r in service.inbox(actor)] == [row.pk]
        self.client.force_login(self.club_mgr)
        pin_request_path_caches()
        response = self.client.get(reverse("requests-inbox"))
        assert response.status_code == 200
        assert f'data-request="{row.pk}"'.encode() in response.content

    # query-assertion-exempt: inbox membership outcome; the inbox query budget is pinned in InboxCostTest
    def test_a_club_manager_sees_a_team_request_of_a_co_owned_sg_team(self):
        sg = Team.objects.create(
            name="SG World", description="SG World", club=None, is_sg=True
        )
        sg.sg_clubs.set([self.w.club_a, self.w.club_b])
        SeasonLeagueTeam.objects.get(season=self.w.season, league=self.w.a).teams.add(
            sg
        )
        row = self.file(self.target, "SCOREKEEPER", f"team:{sg.pk}")
        actor = self.actor(self.club_mgr)
        assert service.may_decide(actor, row) is True
        assert [r.pk for r in service.inbox(actor)] == [row.pk]


class FileAndDecideTest(RequestTestBase):
    def test_file_then_approve_grants_and_audits(self):
        # the team; savepoint, the requester's row lock, the open-request cap,
        # rollout, its leagues, grants (no D42 check: SCOREKEEPER carries no
        # people.manage), savepoint, insert, release, release, and the
        # notification rows for the request and its approvers
        with self.assertNumQueries(20):
            row = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        assert row.is_open and row.open_key
        assert not Grant.objects.filter(user=self.target).exists()
        assert [r.pk for r in service.inbox(self.actor(self.tm))] == [row.pk]
        assert service.inbox_count(self.actor(self.la)) == 1
        decided = service.decide(self.actor(self.tm), row.pk, True, "ok")
        assert (decided.state, decided.decided_by_id, decided.note) == (
            AccessRequest.APPROVED,
            self.tm.pk,
            "ok",
        )
        assert decided.open_key is None
        grant = Grant.objects.get(user=self.target)
        assert (grant.preset, grant.team_id) == ("SCOREKEEPER", self.w.x.pk)
        assert RoleAudit.objects.get(subject=self.target).actor_id == self.tm.pk
        # the first decision wins
        with self.assertRaises(service.RequestError):
            service.decide(self.actor(self.la), row.pk, False)

    # query-assertion-exempt: rule outcomes; filing and deciding are measured in test_file_then_approve_grants_and_audits
    def test_refusals_on_filing(self):
        team = f"team:{self.w.x.pk}"
        self.file(self.target, "SCOREKEEPER", team)
        with self.assertRaises(service.RequestError):  # a second open one
            self.file(self.target, "SCOREKEEPER", team)
        with self.assertRaises(service.RequestError):  # held already
            self.file(self.tm, "TEAM_MANAGER", team)
        with self.assertRaises(service.RequestError):  # held already, an action
            self.file(self.tm, "roster.edit", team)
        set_rollout(league=self.w.b, area="people", mode="off")
        with self.assertRaises(service.RequestError):  # area off for B
            self.file(self.target, "SCOREKEEPER", f"team:{self.w.z.pk}")
        from django.contrib.auth.models import AnonymousUser

        with self.assertRaises(service.RequestError):
            service.file(
                Actor(user=AnonymousUser()),
                service.target("SCOREKEEPER", team=self.w.x),
            )

    # query-assertion-exempt: rule outcomes; filing and deciding are measured in test_file_then_approve_grants_and_audits
    def test_expired_request_frees_the_key_and_cannot_be_decided(self):
        row = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        AccessRequest.objects.filter(pk=row.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        with self.assertRaises(service.RequestError):
            service.decide(self.actor(self.la), row.pk, True)
        again = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        assert again.pk != row.pk
        assert AccessRequest.objects.get(pk=row.pk).state == AccessRequest.EXPIRED
        AccessRequest.objects.filter(pk=again.pk).update(
            expires_at=timezone.now() - timedelta(days=1)
        )
        out = StringIO()
        call_command("expire_access_requests", stdout=out)
        assert "expired 1" in out.getvalue()
        assert AccessRequest.objects.get(pk=again.pk).open_key is None

    # query-assertion-exempt: rule outcomes; filing and deciding are measured in test_file_then_approve_grants_and_audits
    def test_who_may_decide(self):
        row = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        # the system admin is not asked while the team and league can decide
        assert service.inbox(self.actor(self.sa)) == []
        with self.assertRaises(service.RequestError):
            service.decide(self.actor(self.sa), row.pk, True)
        # the team account and an unrelated user cannot decide
        for user in (self.account, self.target):
            with self.assertRaises(service.RequestError):
                service.decide(self.actor(user), row.pk, True)
        # self-approval: a manager's own request is decided by someone else
        own = self.file(self.tm, "LEAGUE_ADMIN", f"league:{self.w.a.pk}")
        assert service.inbox(self.actor(self.tm)) == [row]
        with self.assertRaises(service.RequestError):
            service.decide(self.actor(self.tm), own.pk, True)
        # escalated: league B has no admin, so the system admin decides
        self.on(self.w.b)
        up = self.file(self.target, "SCOREKEEPER", f"team:{self.w.z.pk}")
        assert service.inbox(self.actor(self.sa)) == [up]
        service.decide(self.actor(self.sa), up.pk, False, "nein")
        assert AccessRequest.objects.get(pk=up.pk).state == AccessRequest.DENIED

    # query-assertion-exempt: rule outcomes; filing and deciding are measured in test_file_then_approve_grants_and_audits
    def test_approval_checks_r66_and_d42_again(self):
        row = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        approver = self.actor(self.tm)
        assert service.may_decide(approver, row)
        Grant.objects.revoke(Grant.objects.get(user=self.tm), by=SYSTEM)
        with self.assertRaises(service.RequestError):
            service.decide(self.actor(self.tm), row.pk, True)
        # the kernel refuses too, should the check before it be passed
        from unittest import mock

        with mock.patch.object(service, "may_decide", return_value=True):
            with self.assertRaises(service.RequestError):
                service.decide(self.actor(self.tm), row.pk, True)
        assert AccessRequest.objects.get(pk=row.pk).is_open
        # D42: a team account asks for TEAM_MANAGER; the league admin cannot approve
        # (filed before the filing rule, which refuses it now)
        shared = AccessRequest.objects.create(
            requester=self.account, preset="TEAM_MANAGER", team=self.w.x
        )
        with self.assertRaises(service.RequestError):
            service.decide(self.actor(self.la), shared.pk, True)

    # query-assertion-exempt: rule outcomes; filing is measured in test_file_then_approve_grants_and_audits
    def test_withdraw_own_only(self):
        row = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        with self.assertRaises(service.RequestError):
            service.withdraw(self.actor(self.tm), row.pk)
        service.withdraw(self.actor(self.target), row.pk)
        assert AccessRequest.objects.get(pk=row.pk).state == AccessRequest.WITHDRAWN
        with self.assertRaises(service.RequestError):
            service.withdraw(self.actor(self.target), row.pk)

    # query-assertion-exempt: model string only
    def test_platform_request_and_str(self):
        row = self.file(self.target, "OFFICIALS_COORDINATOR", "sys")
        assert str(row) == f"{self.target.pk}: OFFICIALS_COORDINATOR @ sys (open)"
        assert row.scope is None and service.inbox(self.actor(self.sa)) == [row]
        set_rollout(league=self.w.a, area="people", mode="off")
        with self.assertRaises(service.RequestError):
            self.file(self.target, "roster.read", f"team:{self.w.x.pk}")


class PagesTest(RequestTestBase):
    # query-assertion-exempt: the page is measured through the request-form tests below
    def test_my_access_shows_roles_and_requests_without_a_request_form(self):
        url = reverse("access-my") + f"?action=roster.edit&scope=team:{self.w.x.pk}"
        response = self.get(self.target, url)
        assert response.status_code == 200
        body = response.content.decode()
        assert 'id="request-form"' not in body
        assert 'name="request-scope"' not in body
        assert "Meine Rollen" in body and "Meine Anfragen" in body
        self.client.post(
            reverse("access-people"),
            {"scope": f"team:{self.w.x.pk}", "role": "roster.edit", "reason": "x"},
        )
        row = AccessRequest.objects.get(requester=self.target)
        assert (row.action, row.reason) == ("roster.edit", "x")
        response = self.client.post(
            reverse("access-my"), {"withdraw": row.pk}, follow=True
        )
        assert "zurückgezogen" in response.content.decode()
        response = self.client.post(reverse("access-my"), {})
        assert response.status_code == 303
        assert response["Location"] == reverse("access-my")

    # query-assertion-exempt: page content only; the page cost is measured in test_request_form_on_people_page
    def test_my_access_names_the_held_scope(self):
        response = self.get(self.tm, reverse("access-my"))
        body = response.content.decode()
        assert self.w.x.name in body
        assert f"Team {self.w.x.pk}" not in body

    # query-assertion-exempt: page content only; the page cost is measured in test_request_form_on_people_page
    def test_request_form_defaults_to_a_pair_the_server_accepts(self):
        response = self.get(self.target, reverse("access-people"))
        scope = response.context["selected_scope"]
        role = response.context["selected_role"]
        league, team = service.parse_scope(scope)
        service.target(role, league, team)  # raises RequestError if it refuses
        body = response.content.decode()
        assert 'id="request-form"' in body
        assert re.search(rf'<option value="{scope}"[^>]*selected', body)
        assert re.search(rf'<option value="{role}"[^>]*selected', body)
        # every role says which scopes it fits, for the filter (and the text)
        assert 'data-scope="team"' in body
        assert 'data-scope="league"' in body
        assert 'data-scope="platform"' in body

    # query-assertion-exempt: page content only; the page cost is measured in test_request_form_on_people_page
    def test_request_form_on_people_page_files_and_prefills(self):
        url = reverse("access-people") + f"?action=roster.edit&scope=team:{self.w.x.pk}"
        response = self.get(self.target, url)
        assert response.status_code == 200
        body = response.content.decode()
        assert re.search(r'<option value="roster.edit"[^>]*selected', body)
        assert re.search(rf'<option value="team:{self.w.x.pk}"[^>]*selected', body)
        assert response.context["scopes"][0][0] == "A"
        response = self.client.post(
            reverse("access-people"),
            {"scope": f"team:{self.w.x.pk}", "role": "roster.edit", "reason": "y"},
            follow=True,
        )
        assert response.status_code == 200
        row = AccessRequest.objects.get(requester=self.target)
        assert (row.action, row.reason) == ("roster.edit", "y")

    # query-assertion-exempt: page content only
    def test_a_manager_sees_management_and_the_request_form_on_people_page(self):
        response = self.get(self.la, reverse("access-people"))
        body = response.content.decode()
        assert "Rollen-Verwaltung" in body
        assert 'id="request-form"' in body
        assert "A" in body

    # query-assertion-exempt: page content only; the inbox page cost is measured in test_inbox_page_approves
    def test_inbox_names_the_requester(self):
        Team.objects.filter(pk=self.w.x.pk).update(description="Munich Spatzen 2")
        self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        response = self.get(self.tm, reverse("requests-inbox"))
        body = response.content.decode()
        assert self.target.username in body
        assert "t@example.org" in body
        # the scope names the team by its full name (description)
        assert "Munich Spatzen 2" in body
        mine = self.get(self.target, reverse("access-my"))
        assert "Munich Spatzen 2" in mine.content.decode()

    # query-assertion-exempt: refusal outcomes; the page is measured in the request-form tests above
    def test_request_refusals(self):
        self.client.force_login(self.target)
        for scope in ("team:99999", f"team:{self.w.z.pk}", "game:1"):
            response = self.client.post(
                reverse("access-people"),
                {"scope": scope, "role": "SCOREKEEPER"},
                follow=True,
            )
            assert "nicht wählen" in response.content.decode()
        response = self.client.post(
            reverse("access-people"),
            {"scope": "sys", "role": "platform.configure"},
            follow=True,
        )
        assert "so nicht beantragen" in response.content.decode()
        assert not AccessRequest.objects.exists()
        response = self.client.post(
            reverse("access-people"),
            {"scope": "sys", "role": "SYSTEM_ADMIN"},
            follow=True,
        )
        assert "nicht beantragen" in response.content.decode()
        set_rollout(league=self.w.a, area="people", mode="shadow")
        assert self.client.get(reverse("access-my")).status_code == 404
        assert self.client.get(reverse("access-people")).status_code == 403
        self.client.logout()
        assert self.client.get(reverse("access-my")).status_code == 302
        assert self.client.get(reverse("access-people")).status_code == 302

    # query-assertion-exempt: the page is measured through self.get(queries=9)
    def test_inbox_page_approves(self):
        row = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        # session, user, grants, rollout, open requests, team's leagues, its
        # league's season and its row (D52), the request-count checks for the
        # roster inboxes, the league menu
        response = self.get(self.la, reverse("requests-inbox"), queries=12)
        assert [r.pk for r, _ in response.context["rows"]] == [row.pk]
        response = self.client.post(
            reverse("requests-inbox"), {"approve": row.pk, "note": "gern"}, follow=True
        )
        assert "bestätigt" in response.content.decode()
        assert Grant.objects.filter(user=self.target, preset="SCOREKEEPER").exists()
        response = self.client.post(
            reverse("requests-inbox"), {"deny": row.pk}, follow=True
        )
        assert "schon entschieden" in response.content.decode()

    # query-assertion-exempt: refusal outcomes; the inbox is measured in test_inbox_page_approves
    def test_inbox_refusals(self):
        assert self.get(self.target, reverse("requests-inbox")).status_code == 403
        self.client.logout()
        assert self.client.get(reverse("requests-inbox")).status_code == 302
        set_rollout(league=self.w.a, area="people", mode="off")
        assert self.get(self.la, reverse("requests-inbox")).status_code == 403


@override_settings(ROOT_URLCONF="access.tests.authz_urls", AUTHZ_CONTEXT=True)
class RefusalPayloadTest(RequestTestBase):
    def test_drf_403_carries_action_and_scope_when_people_is_on(self):
        self.client.force_login(self.tm)
        pin_request_path_caches()
        # session, user, gameday, grants, the rollout rows
        with self.assertNumQueries(5):
            response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/edit/")
        assert response.status_code == 403
        assert response.json() == {
            "detail": REFUSED_DETAIL,
            "action": "gameday.edit",
            "scope": f"league:{self.w.a.pk}",
        }

    # query-assertion-exempt: the same request as above, with the area off
    def test_no_payload_while_people_is_off(self):
        set_rollout(league=self.w.a, area="people", mode="shadow")
        self.client.force_login(self.tm)
        response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/edit/")
        assert response.json() == {"detail": REFUSED_DETAIL}

    # query-assertion-exempt: the request attribute is the observable; costs are measured above
    def test_django_view_refusal_is_noted_on_the_request(self):
        from django.core.exceptions import PermissionDenied

        from core.authz.views import _refuse

        request = RequestFactory().get("/")
        actor = Actor(user=self.tm)
        with self.assertRaises(PermissionDenied):
            _refuse(request, actor, "gameday.edit", self.w.gd, None)
        assert getattr(request, REFUSAL_ATTR) == {
            "action": "gameday.edit",
            "scope": f"league:{self.w.a.pk}",
        }
        request = RequestFactory().get("/")
        with self.assertRaises(PermissionDenied):
            _refuse(request, Actor(), "gameday.edit", self.w.gd, None)
        assert not hasattr(request, REFUSAL_ATTR)

    def test_refusal_scope_of_each_kind(self):
        with self.assertNumQueries(0):
            assert refusal_scope(self.w.x) == f"team:{self.w.x.pk}"
            assert refusal_scope(self.w.a) == f"league:{self.w.a.pk}"
            assert refusal_scope(self.w.g1) == f"league:{self.w.a.pk}"
            assert refusal_scope(self.w.gd) == f"league:{self.w.a.pk}"
            assert refusal_scope(object()) is None
            assert refusal_scope(None, self.w.b) == f"league:{self.w.b.pk}"
            assert refusal_scope(None, self.w.b.pk) == f"league:{self.w.b.pk}"
            assert refusal_scope(None) is None
        tm = Actor(user=self.tm)
        with self.assertNumQueries(1):  # the rollout rows
            assert refusal(tm, "x", None, None) is None
            assert refusal(tm, "x", None, self.w.a) == {
                "action": "x",
                "scope": f"league:{self.w.a.pk}",
            }


class AccessDisplayTest(SimpleTestCase):
    """The display helpers of the access pages (UI review #3146)."""

    # query-assertion-exempt: a template filter, no database
    def test_scope_name_for_team_league_and_platform(self):
        from access.policy import Held
        from access.templatetags.access_display import scope_name

        names = {"team:1": "X", "league:2": "A"}
        assert scope_name(Held(frozenset(), None, 1, None), names) == "X"
        assert scope_name(Held(frozenset(), 2, None, None), names) == "A"
        assert scope_name(Held(frozenset(), None, None, None), {}) == "Plattform"

    # query-assertion-exempt: no refusal, so no lookup
    def test_refusal_sentence_without_a_refusal(self):
        from access.templatetags.access_display import refusal_sentence

        assert refusal_sentence(None) == ""
        assert refusal_sentence({}) == ""


class EdgeTest(RequestTestBase):
    def test_empty_inbox_and_scopes(self):
        with self.assertNumQueries(0):
            assert service.inbox(Actor()) == []
        with self.assertNumQueries(1):  # grants
            assert service.inbox(self.actor(self.target)) == []
        set_rollout(league=self.w.a, area="people", mode="off")
        with self.assertNumQueries(1):  # rollout rows
            assert service.requestable_scopes(self.actor(self.target)) == []

    # query-assertion-exempt: the page is measured through self.get(queries=8)
    def test_my_access_lists_presets_and_single_actions(self):
        Grant.objects.grant(
            self.tm, action="officials.assign", league=self.w.a, by=SYSTEM
        )
        response = self.get(self.tm, reverse("access-my"), queries=8)
        labels = [label for label, _ in response.context["grants"]]
        assert sorted(labels) == ["Schiedsrichter einteilen", "Teammanager"]


class ReviewFindingsTest(RequestTestBase):
    # query-assertion-exempt: rule outcome; withdraw is a single conditional update
    def test_withdraw_never_overwrites_a_decision(self):
        row = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        service.decide(self.actor(self.tm), row.pk, True)
        with self.assertRaises(service.RequestError):
            service.withdraw(self.actor(self.target), row.pk)
        assert AccessRequest.objects.get(pk=row.pk).state == AccessRequest.APPROVED

    def test_withdraw_and_expiry_are_stamped(self):
        row = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        with self.assertNumQueries(4):
            service.withdraw(self.actor(self.target), row.pk)
        row.refresh_from_db()
        assert row.decided_at is not None and row.open_key is None

    # query-assertion-exempt: rule outcome; filing is measured in test_file_then_approve_grants_and_audits
    def test_shared_account_cannot_file_people_manage(self):
        with self.assertRaises(service.RequestError):
            self.file(self.account, "TEAM_MANAGER", f"team:{self.w.x.pk}")
        assert self.file(self.account, "SCOREKEEPER", f"team:{self.w.x.pk}")

    # query-assertion-exempt: rule outcome; the retry path of filing
    def test_open_twin_that_is_not_stale_still_refuses(self):
        self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        AccessRequest.objects.update(expires_at=timezone.now() + timedelta(days=1))
        with self.assertRaises(service.RequestError):
            self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")

    # query-assertion-exempt: a malformed id is refused like a closed request
    def test_bad_ids_in_posts(self):
        self.client.force_login(self.target)
        response = self.client.post(
            reverse("access-my"), {"withdraw": "x"}, follow=True
        )
        assert "nicht mehr offen" in response.content.decode()

    @override_settings(ROOT_URLCONF="access.tests.authz_urls", AUTHZ_CONTEXT=True)
    def test_refusal_keeps_the_legacy_text(self):
        from rest_framework.exceptions import PermissionDenied as Denied

        from core.authz.drf import CanPermission

        perm = CanPermission("gameday.edit")
        perm.message = "Legacy text."
        # the rollout rows; scoring is off here, so no denial row (R4-5)
        with self.assertNumQueries(1):
            with self.assertRaises(Denied) as caught:
                perm._answer(None, Actor(user=self.tm), False, self.w.gd, None)
        assert caught.exception.detail["detail"] == "Legacy text."


class RoundTwoTest(RequestTestBase):
    """Chris's review: validation inside file()/decide(), a cap, paging."""

    # query-assertion-exempt: validation outcomes, before any write
    def test_file_validates_a_hand_built_target(self):
        for t in (
            service.Target("SYSTEM_ADMIN", None, None, None),
            service.Target("TEAM_ACCOUNT", None, None, self.w.x),
            service.Target(None, "league.create", self.w.a, None),
        ):
            with self.assertRaises(service.RequestError):
                service.file(Actor(user=self.target), t)
        assert not AccessRequest.objects.exists()

    # query-assertion-exempt: a stored row validated again; decide's cost is measured in test_file_then_approve_grants_and_audits
    def test_decide_validates_the_stored_row(self):
        row = AccessRequest.objects.create(requester=self.target, preset="SYSTEM_ADMIN")
        with self.assertRaises(service.RequestError):
            service.decide(Actor(user=self.sa), row.pk, True)
        assert not Grant.objects.filter(user=self.target).exists()
        assert AccessRequest.objects.get(pk=row.pk).is_open

    def test_open_requests_are_capped(self):
        from django.contrib.auth.models import User as U

        actions = [
            "roster.read",
            "roster.edit",
            "transfer.approve",
            "passcheck.read",
            "passcheck.run",
            "game.score",
            "game.assign_officials",
            "officials.read_unmasked",
            "people.manage",
        ]
        for action in actions:
            self.file(self.target, action, f"team:{self.w.x.pk}")
        self.file(self.target, "SCOREKEEPER", f"team:{self.w.y.pk}")
        assert (
            AccessRequest.objects.filter(requester=self.target).count()
            == service.MAX_OPEN
        )
        # the team; savepoint, the requester's row lock, the cap, rollback,
        # release (checked first: nothing else is asked)
        with self.assertNumQueries(6):
            with self.assertRaises(service.RequestError):
                self.file(self.target, "TEAM_MANAGER", f"team:{self.w.y.pk}")
        # nothing was filed past the cap
        assert (
            AccessRequest.objects.filter(requester=self.target).count()
            == service.MAX_OPEN
        )

    # query-assertion-exempt: page contents; the inbox's cost is measured in InboxCostTest
    def test_inbox_is_paginated(self):
        from django.contrib.auth.models import User as U

        from access.views.requests import PER_PAGE

        for n in range(PER_PAGE + 2):
            user = U.objects.create_user(f"r{n}")
            self.file(user, "SCOREKEEPER", f"team:{self.w.x.pk}")
        first = self.get(self.la, reverse("requests-inbox"))
        assert len(first.context["rows"]) == PER_PAGE
        assert 'id="inbox-pages"' in first.content.decode()
        second = self.client.get(reverse("requests-inbox") + "?page=2")
        assert len(second.context["rows"]) == 2


class InboxCostTest(RequestTestBase):
    """The inbox costs the same at 1 and 20 requests (#2991 round 3)."""

    def setUp(self):
        super().setUp()
        self.on(self.w.b)  # Z's league: its requests escalate to the system admin

    def requests(self, n, team):
        from django.contrib.auth.models import User as U

        for i in range(n):
            user = U.objects.create_user(f"q{team.pk}-{len(U.objects.all())}-{i}")
            self.file(user, "SCOREKEEPER", f"team:{team.pk}")

    def measure(self, actor_user, queries):
        actor = Actor(user=actor_user)
        # grants, the page count, the page, the teams' leagues (2), rollout
        # rows; for a system admin the lower approvers too (holders, their
        # grants, the users: one of them only when someone holds it)
        with self.assertNumQueries(queries):
            page = service.inbox_page(actor, 1, 25)
        return page

    def test_league_admin_constant(self):
        self.requests(1, self.w.x)
        assert len(self.measure(self.la, 6).object_list) == 1
        self.requests(19, self.w.x)
        assert len(self.measure(self.la, 6).object_list) == 20

    def test_system_admin_constant(self):
        # requests the league admin of A decides (X) and escalated ones (Z)
        self.requests(1, self.w.z)
        self.requests(1, self.w.x)
        page = self.measure(self.sa, 9)
        assert [r.team_id for r in page.object_list] == [self.w.z.pk]
        self.requests(9, self.w.z)
        self.requests(9, self.w.x)
        page = self.measure(self.sa, 9)
        assert len(page.object_list) == 10
        assert {r.team_id for r in page.object_list} == {self.w.z.pk}

    def test_badge_count_constant(self):
        self.requests(1, self.w.z)
        with self.assertNumQueries(6):
            assert service.inbox_count(Actor(user=self.sa)) == 1
        self.requests(19, self.w.z)
        with self.assertNumQueries(6):
            assert service.inbox_count(Actor(user=self.sa)) == 20

    def test_a_candidate_whose_area_went_back_is_left_out(self):
        self.requests(1, self.w.x)
        set_rollout(league=self.w.a, area="people", mode="shadow")
        with self.assertNumQueries(6):
            assert service.inbox_page(Actor(user=self.la), 1, 25).object_list == []
