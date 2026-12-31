"""R4-8: team join links with a server-side QR code (R74, R40, R66, R70, D45)."""

import re
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from access.models import SYSTEM, AccessRequest, Grant, JoinLink, RoleAudit
from access.models.invitation import hash_token
from access.service import join
from access.service.roles import RoleError
from access.service.rollout import set_rollout
from access.tests.test_roles import RolesTestBase
from core.authz import Actor
from gamedays.models import Team
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

LINK = re.compile(r'value="(https?://[^"]+/access/join/#([^"]+))"')
PASSWORD = "A-long-pass-123"


class JoinTestBase(RolesTestBase):
    def setUp(self):
        # links work only where every area of the team's leagues is on
        set_rollout(league=self.w.a, area="all", mode="on")
        cache.clear()  # the rate limit

    def create(self, by=None, role="SCOREKEEPER", hours="48", uses="30", team=None):
        self.client.force_login(by or self.tm)
        response = self.client.post(
            self.team_url(team),
            {"join_create": "1", "role": role, "hours": hours, "max_uses": uses},
        )
        match = LINK.search(response.content.decode())
        return response, match.group(2) if match else None

    URL = "/access/join/"

    def open(self, token):
        """What the page's script does: post the fragment's token."""
        return self.client.post(self.URL, {"token": token, "step": "open"})

    def post(self, token, data=None, **extra):
        return self.client.post(self.URL, {"token": token, **(data or {})}, **extra)

    def signup(
        self, token, username="scorer", role="SCOREKEEPER", reason="Kampfgericht"
    ):
        self.client.logout()
        return self.post(
            token,
            {
                "username": username,
                "password1": PASSWORD,
                "password2": PASSWORD,
                "role": role,
                "reason": reason,
            },
        )


class CreateTest(JoinTestBase):
    def test_create_shows_link_and_qr_once(self):
        self.client.force_login(self.tm)
        pin_request_path_caches()
        # session, user, rollout, team, grants, the team's leagues and its
        # current-season leagues; savepoint, insert, audit, release; the menu,
        # the team for the page
        with self.assertNumQueries(13):
            response = self.client.post(
                self.team_url(),
                {
                    "join_create": "1",
                    "role": "SCOREKEEPER",
                    "hours": "48",
                    "max_uses": "30",
                },
            )
        assert response.status_code == 200 and response["Cache-Control"] == "no-store"
        body = response.content.decode()
        assert "<svg" in body and 'id="join-qr"' in body
        token = LINK.search(body).group(2)
        link = JoinLink.objects.get()
        assert link.token_hash == hash_token(token)
        assert link.expires_at - timezone.now() > timedelta(hours=47, minutes=59)
        audit = RoleAudit.objects.get(change=RoleAudit.LINK)
        assert (audit.source, audit.actor_id, audit.scope_key) == (
            "join_create",
            self.tm.pk,
            f"team:{self.w.x.pk}",
        )
        page = self.get(self.tm, self.team_url())
        entries = page.context["join_links"]
        assert [entry["link"].pk for entry in entries] == [link.pk]
        # UI review #3146: a link row names its role and who made it
        assert entries[0]["label"] == "Scorecard Bediener"
        body = page.content.decode()
        assert "Scorecard Bediener" in body and self.tm.username in body
        assert "wirklich zurückziehen" in body
        assert token not in body

    def test_service_refusals(self):
        tm = Actor(user=self.tm)
        with self.assertNumQueries(4):  # grants, the team's leagues, their seasons
            with self.assertRaises(RoleError):
                join.create(tm, self.w.x, "LEAGUE_ADMIN")
        for hours, uses in ((169, 30), (48, 31), (48, 0)):
            with self.assertRaises(RoleError):
                join.create(tm, self.w.x, "SCOREKEEPER", hours, uses)
        # a team manager of X cannot make a link for Y
        with self.assertRaises(RoleError):
            join.create(tm, self.w.y, "SCOREKEEPER")
        link, _ = join.create(tm, self.w.x, "SCOREKEEPER", 0, 5)  # 0 = default
        assert str(link) == f"team:{self.w.x.pk} SCOREKEEPER (0/5)"

    def test_revoke_refusals(self):
        link, _ = join.create(Actor(user=self.tm), self.w.x, "SCOREKEEPER")
        # savepoint, the lookup (another team's link: none), rollback, release
        with self.assertNumQueries(4):
            with self.assertRaises(RoleError):
                join.revoke(Actor(user=self.tm), self.w.y, link.pk)

    # query-assertion-exempt: area gate; the refusal cost is measured in test_roles.OffTest
    def test_refused_while_area_off(self):
        set_rollout(league=self.w.a, area="people", mode="off")
        response, token = self.create()
        assert response.status_code == 403 and token is None


class UseTest(JoinTestBase):
    def test_join_creates_account_and_one_open_request_no_grant(self):
        _, token = self.create()
        self.client.logout()
        pin_request_path_caches()
        # the link with team and creator, rollout, the team's leagues, the
        # creator's grants, current leagues and their seasons, the league menu
        with self.assertNumQueries(8):
            page = self.open(token)
        assert page.status_code == 200
        response = self.signup(token)
        assert response.status_code == 303 and response["Location"] == reverse(
            "access-my"
        )
        user = User.objects.get(username="scorer")
        assert self.client.login(username="scorer", password=PASSWORD)
        row = AccessRequest.objects.get(requester=user)
        assert (row.preset, row.team_id, row.reason, row.state) == (
            "SCOREKEEPER",
            self.w.x.pk,
            "Kampfgericht",
            AccessRequest.OPEN,
        )
        assert not Grant.objects.filter(user=user).exists()
        assert JoinLink.objects.get().uses == 1
        use = RoleAudit.objects.get(source="join_use")
        assert (use.subject_label, use.subject_id, use.change) == (
            f"user:{user.pk}",
            None,
            RoleAudit.LINK,
        )
        # approval through R4-7 grants
        from access.service import requests

        requests.decide(Actor(user=self.tm), row.pk, True)
        assert Grant.objects.get(user=user).preset == "SCOREKEEPER"

    def test_logged_in_user_only_files_a_request(self):
        _, token = self.create()
        self.client.force_login(self.target)
        pin_request_path_caches()
        # the link, rollout, team's leagues, session, user; the transaction:
        # the locked link, the creator's R66 and season rule, the request
        # (rollout, grants, stale requests, insert, approver notifications;
        # R4-7's requester row lock and its savepoint), the use, the audit
        with self.assertNumQueries(33):
            response = self.post(
                token, {"role": "SCOREKEEPER", "reason": "Kampfgericht"}
            )
        assert response.status_code == 303
        assert AccessRequest.objects.get(requester=self.target).preset == "SCOREKEEPER"
        # a second open request for the same right is refused; no use counted
        response = self.post(token, {"role": "SCOREKEEPER"})
        assert response.status_code == 409
        assert JoinLink.objects.get().uses == 1

    # query-assertion-exempt: template titles only
    def test_join_page_and_link_page_show_the_team_description(self):
        Team.objects.filter(pk=self.w.x.pk).update(description="Munich Spatzen 2")
        response, token = self.create()
        assert "Beitrittslink für Munich Spatzen 2" in response.content.decode()
        self.client.logout()
        page = self.open(token)
        assert "Munich Spatzen 2 beitreten" in page.content.decode()

    # query-assertion-exempt: rule outcome; a use is measured in test_logged_in_user_only_files_a_request
    def test_the_link_fixes_its_role(self):
        # F8: the page shows the link's role and offers no picker; another
        # role posted by hand is refused
        _, token = self.create(role="SCOREKEEPER")
        self.client.logout()
        page = self.open(token)
        body = page.content.decode()
        assert 'name="role" value="SCOREKEEPER"' in body
        assert "<select" not in body.split('id="join-form"')[1]
        assert "Scorecard Bediener" in body
        assert self.signup(token, role="TEAM_MANAGER").status_code == 409
        assert not User.objects.filter(username="scorer").exists()
        assert JoinLink.objects.get().uses == 0

    # query-assertion-exempt: rule outcomes; a use is measured in test_logged_in_user_only_files_a_request
    def test_refused_links(self):
        _, token = self.create(uses="1")
        assert self.signup(token).status_code == 303
        page = self.open(token)
        assert "join-error" in page.content.decode()  # used up
        assert self.signup(token, username="two").status_code == 409
        assert not User.objects.filter(username="two").exists()
        _, token = self.create()
        JoinLink.objects.filter(max_uses=30).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        assert self.signup(token, username="three").status_code == 409
        _, token = self.create()
        link = JoinLink.objects.filter(revoked_at__isnull=True).latest("pk")
        self.client.force_login(self.tm)
        self.client.post(self.team_url(), {"join_revoke": link.pk})
        assert RoleAudit.objects.filter(source="join_revoke").exists()
        assert self.signup(token, username="four").status_code == 409
        assert self.open("nope").status_code == 404

    # query-assertion-exempt: rule outcomes; a use is measured in test_logged_in_user_only_files_a_request
    def test_preset_outside_the_creator_s_r66_refused(self):
        _, token = self.create()
        assert self.signup(token, role="LEAGUE_ADMIN").status_code == 409
        # the creator loses the right: the link offers nothing any more
        Grant.objects.revoke(Grant.objects.get(user=self.tm), by=SYSTEM)
        page = self.open(token)
        assert "join-error" in page.content.decode()
        assert self.signup(token, username="late").status_code == 409

    # query-assertion-exempt: rule outcomes; a use is measured in test_logged_in_user_only_files_a_request
    def test_deactivated_creator_and_signup_form_errors(self):
        _, token = self.create()
        self.client.logout()
        response = self.post(token, {"username": "x", "role": "SCOREKEEPER"})
        assert response.status_code == 400
        User.objects.filter(pk=self.tm.pk).update(is_active=False)
        assert self.signup(token).status_code == 409

    # query-assertion-exempt: area gate on the join page
    def test_404_while_area_off(self):
        _, token = self.create()
        set_rollout(league=self.w.a, area="people", mode="shadow")
        self.client.logout()
        assert self.open(token).status_code == 404

    @override_settings(JOIN_RATE_LIMIT=2)
    # query-assertion-exempt: the rate limit answers from the cache
    def test_failed_attempts_are_limited_per_link_and_address(self):
        _, token = self.create()
        _, other_link = self.create()
        self.client.logout()
        for _ in range(2):
            assert self.post(token, {}).status_code == 400
        assert self.post(token, {}).status_code == 429
        # another address, or another link, is not blocked
        other = self.post(token, {}, REMOTE_ADDR="10.0.0.9")
        assert other.status_code == 400
        assert self.post(other_link, {}).status_code == 400
        # successes do not count
        cache.clear()
        for name in ("s1", "s2", "s3"):
            assert self.signup(other_link, username=name).status_code == 303

    # query-assertion-exempt: the cache race is simulated
    def test_rate_counter_that_expired_meanwhile(self):
        from unittest import mock

        from access.views.join import _failed, _over_limit

        class Req:
            META = {"REMOTE_ADDR": "1.2.3.4"}

        link = JoinLink(pk=1)
        with mock.patch("access.views.join.cache.incr", side_effect=ValueError):
            _failed(Req(), link)
        assert not _over_limit(Req(), link)

    # query-assertion-exempt: a race on the username is simulated
    def test_username_taken_meanwhile_is_a_form_error(self):
        from unittest import mock

        from django.db import IntegrityError

        _, token = self.create()
        with mock.patch(
            "access.views.invite.SignupForm.save", side_effect=IntegrityError
        ):
            assert self.signup(token).status_code == 400
        assert not User.objects.filter(username="scorer").exists()

    # query-assertion-exempt: rule outcomes; create and use are measured above
    def test_links_need_every_area_on(self):
        _, token = self.create()
        set_rollout(league=self.w.a, area="scoring", mode="shadow")
        self.client.logout()
        assert self.open(token).status_code == 404
        with self.assertRaises(RoleError):
            join.create(Actor(user=self.tm), self.w.x, "SCOREKEEPER")
        lonely = Team.objects.create(name="W", description="w", location="x")
        assert not join.links_work(Actor(user=self.tm), lonely)

    # query-assertion-exempt: rule outcome; create is measured in test_create_shows_link_and_qr_once
    def test_league_admin_creates_and_a_manager_revokes(self):
        _, token = self.create(by=self.la)
        assert token
        link = JoinLink.objects.get()
        narrow = User.objects.create_user("narrow")
        Grant.objects.grant(narrow, action="people.manage", team=self.w.x, by=SYSTEM)
        join.revoke(Actor(user=narrow), self.w.x, link.pk)
        assert JoinLink.objects.get().revoked_at is not None


class AuditReadersTest(JoinTestBase):
    def test_link_rows_never_count_as_grants(self):
        from access.service.seed import seeded_sources

        _, token = self.create()
        # the team account was seeded (source team_account); it joins through
        # the link for SCOREKEEPER: its seeded TEAM_ACCOUNT stays seeded
        self.client.force_login(self.account)
        self.post(token, {"role": "SCOREKEEPER"})
        assert RoleAudit.objects.filter(change=RoleAudit.LINK).count() == 2
        with self.assertNumQueries(1):
            seeded = seeded_sources([self.account.pk])
        assert seeded == {
            (self.account.pk, "TEAM_ACCOUNT", f"team:{self.w.x.pk}"): "team_account"
        }
        # the role page's seed sources read grant rows only
        response = self.get(self.la, self.team_url(), queries=13)
        assert {r.source for r in response.context["grants"]} == {"", "team_account"}


class JoinTokenOutOfTheUrlTest(JoinTestBase):
    # query-assertion-exempt: a whole flow; the URL each request carries is the observable
    def test_no_request_carries_the_token_in_its_url(self):
        response, token = self.create()
        body = response.content.decode()
        assert LINK.search(body).group(1).endswith("/access/join/#" + token)
        self.client.logout()
        shell = self.client.get(self.URL)
        assert 'id="join-open"' in shell.content.decode()
        for r in (shell, self.open(token), self.signup(token)):
            assert token not in r.request["PATH_INFO"] + r.request.get(
                "QUERY_STRING", ""
            )

    # query-assertion-exempt: the address helper only
    def test_client_address_prefers_nginx_s_real_ip(self):
        from access.views.join import client_address

        class Req:
            META = {"HTTP_X_REAL_IP": "203.0.113.5", "REMOTE_ADDR": "172.18.0.4"}

        assert client_address(Req()) == "203.0.113.5"
        Req.META = {"REMOTE_ADDR": "10.0.0.1"}
        assert client_address(Req()) == "10.0.0.1"

    def test_a_huge_validity_is_a_refusal_not_a_500(self):
        # grants, the team's leagues, its season and row (D52), the rollout rows
        with self.assertNumQueries(5):
            with self.assertRaises(RoleError):
                join.create(Actor(user=self.tm), self.w.x, "SCOREKEEPER", 10**12)
        response, token = self.create(hours=str(10**12))
        assert response.status_code == 303 and token is None


class HoursInputTest(JoinTestBase):
    # query-assertion-exempt: input parsing; the create POST is measured in test_create_shows_link_and_qr_once
    def test_a_word_or_negative_is_refused_and_empty_is_the_default(self):
        for hours in ("abc", "-5", "1.5"):
            response, token = self.create(hours=hours)
            assert response.status_code == 303 and token is None, hours
        assert not JoinLink.objects.exists()
        response, token = self.create(hours="")
        assert token and JoinLink.objects.get().expires_at - timezone.now() > timedelta(
            hours=47
        )
