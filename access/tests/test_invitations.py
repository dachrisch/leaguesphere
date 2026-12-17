"""R4-2: invitations as one-time links (R7, R40, R66, D20)."""

import re
from datetime import timedelta

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from access.models import SYSTEM, Grant, Invitation, RoleAudit
from access.models.invitation import hash_token
from access.service import invitations
from access.service.roles import RoleError
from access.service.rollout import set_rollout
from access.tests.test_roles import RolesTestBase
from core.authz import Actor
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

LINK = re.compile(r'value="(https?://[^"]+/access/invite/#([^"]+))"')


class InvitationTestBase(RolesTestBase):
    def setUp(self):
        self.on()

    def invite(self, by=None, email="new@example.org", role="SCOREKEEPER", url=None):
        """POST the invite form; returns ``(response, token)``."""
        self.client.force_login(by or self.la)
        response = self.client.post(
            url or self.team_url(), {"invite": "1", "email": email, "role": role}
        )
        match = LINK.search(response.content.decode())
        return response, match.group(2) if match else None

    URL = "/access/invite/"

    def open(self, token, user=None):
        """What the page's script does: post the fragment's token."""
        if user is not None:
            self.client.force_login(user)
        return self.client.post(self.URL, {"token": token, "step": "open"})

    def post(self, token, data=None):
        return self.client.post(self.URL, {"token": token, **(data or {})})

    def signup(self, token, username="newbie", password="A-long-pass-123"):
        self.client.logout()
        return self.post(
            token,
            {"username": username, "password1": password, "password2": password},
        )


class CreateTest(InvitationTestBase):
    def test_invite_shows_the_link_once_and_stores_only_a_hash(self):
        self.client.force_login(self.la)
        pin_request_path_caches()
        # session, user, rollout, team, grants, the team's leagues and its
        # current-season leagues (the season, its row: D52), pending check,
        # insert, the league menu
        with self.assertNumQueries(11):
            response = self.client.post(
                self.team_url(),
                {"invite": "1", "email": "new@example.org", "role": "SCOREKEEPER"},
            )
        assert response.status_code == 200
        assert response["Cache-Control"] == "no-store"
        token = LINK.search(response.content.decode()).group(2)
        row = Invitation.objects.get()
        assert row.token_hash == hash_token(token) and token not in row.token_hash
        assert (row.preset, row.team_id, row.scope_key) == (
            "SCOREKEEPER",
            self.w.x.pk,
            f"team:{self.w.x.pk}",
        )
        assert row.expires_at - timezone.now() > timedelta(days=13, hours=23)
        # a pending invitation grants nothing
        assert not Grant.objects.filter(preset="SCOREKEEPER").exists()
        page = self.get(self.la, self.team_url())
        assert [inv.pk for inv, _ in page.context["invitations"]] == [row.pk]
        body = page.content.decode()
        assert token not in body
        # UI review #3146: the row says what the buttons do before they do it
        assert "wirklich zurückziehen" in body
        assert "Neuer Link" in body and "wird ungültig" in body

    # query-assertion-exempt: rule outcomes; the invite POST is measured in test_invite_shows_the_link_once_and_stores_only_a_hash
    def test_refused_inputs(self):
        for email, role in (
            ("not-an-email", "SCOREKEEPER"),
            ("a@example.org", "SYSTEM_ADMIN"),
            ("a@example.org", "TEAM_ACCOUNT"),
            ("a@example.org", "LEAGUE_ADMIN"),  # a league preset on a team
            ("a@example.org", "nope"),
        ):
            response, token = self.invite(email=email, role=role)
            assert token is None and response.status_code == 303
        assert not Invitation.objects.exists()
        self.invite(email="a@example.org")
        response, token = self.invite(email="A@example.org")
        assert token is None and Invitation.objects.count() == 1

    # query-assertion-exempt: rule outcome; the invite POST is measured in test_invite_shows_the_link_once_and_stores_only_a_hash
    def test_team_manager_invites_for_own_team_only(self):
        _, token = self.invite(by=self.tm, role="TEAM_MANAGER")
        assert token
        response, token = self.invite(by=self.tm, url=self.team_url(self.w.y))
        assert response.status_code == 403 and token is None

    # query-assertion-exempt: area gate; its cost is measured in test_roles.OffTest
    def test_refused_while_area_off(self):
        set_rollout(league=self.w.a, area="people", mode="off")
        response, token = self.invite()
        assert response.status_code == 403 and not Invitation.objects.exists()

    def test_service_refuses_what_the_inviter_cannot_grant(self):
        with self.assertNumQueries(1):  # grants: no people.manage on Y
            with self.assertRaises(RoleError):
                invitations.create(
                    Actor(user=self.tm), self.w.y, "a@example.org", "SCOREKEEPER"
                )


class SignupFormTest(InvitationTestBase):
    # query-assertion-exempt: widget attributes only, no database
    def test_every_signup_field_is_styled(self):
        from access.views.invite import SignupForm

        form = SignupForm()
        for name in ("username", "first_name", "last_name", "password1", "password2"):
            assert "form-control" in form.fields[name].widget.attrs.get("class", "")


class AcceptTest(InvitationTestBase):
    def test_signup_creates_own_account_and_the_grant(self):
        _, token = self.invite()
        self.client.logout()
        pin_request_path_caches()
        # invitation, team, rollout, team's leagues, address taken?, the league
        # menu, inviter
        with self.assertNumQueries(7):
            page = self.open(token)
        assert page.status_code == 200 and "signup-form" in page.content.decode()
        response = self.signup(token)
        assert response.status_code == 303
        user = User.objects.get(username="newbie")
        assert user.email == "new@example.org"
        assert self.client.login(username="newbie", password="A-long-pass-123")
        grant = Grant.objects.get(user=user)
        assert (grant.preset, grant.team_id) == ("SCOREKEEPER", self.w.x.pk)
        audit = RoleAudit.objects.get(subject=user)
        assert audit.actor_id == self.la.pk  # the inviter grants, not the acceptor
        inv = Invitation.objects.get()
        assert inv.accepted_by_id == user.pk and inv.accepted_at is not None
        # used once: the link now refuses, also for someone else
        assert self.signup(token, username="other").status_code == 409
        assert not User.objects.filter(username="other").exists()

    # query-assertion-exempt: rule outcome; the accept page is measured in test_signup_creates_own_account_and_the_grant
    def test_signup_never_touches_an_existing_account(self):
        _, token = self.invite()
        old_hash = User.objects.get(username="target").password
        response = self.signup(token, username="target")
        assert response.status_code == 400
        assert User.objects.get(username="target").password == old_hash
        assert not Grant.objects.filter(user=self.target).exists()
        response = self.signup(token, password="short")
        assert response.status_code == 400

    def test_existing_account_accepts_after_login(self):
        _, token = self.invite(email="t@example.org")
        self.client.force_login(self.target)
        pin_request_path_caches()
        # invitation, team, rollout, team's leagues, session, user; the
        # transaction: savepoint, the locked row with its inviter and team,
        # the inviter's current-season check (grants, the team's leagues,
        # the season and its row: D52), the existing grant, the kernel's R66
        # (grants, the team's leagues), savepoint, grant, audit, release, mark
        # accepted, release
        with self.assertNumQueries(21):
            response = self.post(token, {"accept": "1"})
        assert response.status_code == 303
        assert Grant.objects.get(user=self.target).preset == "SCOREKEEPER"

    # query-assertion-exempt: rule outcomes; accept costs are measured in test_existing_account_accepts_after_login
    def test_logged_in_page_and_refusals(self):
        _, token = self.invite(email="other@example.org")
        page = self.open(token, self.target)
        assert "invite-error" in page.content.decode()  # e-mail mismatch
        response = self.post(token, {"accept": "1"})
        assert response.status_code == 409
        # the inviter cannot accept their own invitation
        page = self.open(token, self.la)
        assert "invite-error" in page.content.decode()
        assert self.post(token).status_code == 409
        # an account without e-mail may accept
        bare = User.objects.create_user("bare")
        page = self.open(token, bare)
        assert "invite-error" not in page.content.decode()
        assert self.post(token).status_code == 303
        assert Grant.objects.filter(user=bare).exists()

    # query-assertion-exempt: rule outcome; accept costs are measured in test_existing_account_accepts_after_login
    def test_r66_checked_again_on_accept(self):
        _, token = self.invite()
        own = Grant.objects.get(user=self.la)
        sa = User.objects.create_user("sa")
        Grant.objects.grant(sa, preset="LEAGUE_ADMIN", league=self.w.a, by=SYSTEM)
        Grant.objects.revoke(own, by=SYSTEM)  # the inviter lost the right
        response = self.signup(token)
        assert response.status_code == 409
        assert not User.objects.filter(username="newbie").exists()  # rolled back
        assert Invitation.objects.get().accepted_at is None

    # query-assertion-exempt: rule outcome; the accept page is measured in test_signup_creates_own_account_and_the_grant
    def test_expired_withdrawn_and_unknown_links(self):
        _, token = self.invite()
        Invitation.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.client.force_login(self.target)  # signed in: refused just the same
        assert self.post(token).status_code == 409
        self.client.logout()
        assert "invite-error" in self.open(token).content.decode()
        assert self.signup(token).status_code == 409
        assert self.open("nope").status_code == 404
        _, token = self.invite(email="b@example.org")
        row = Invitation.objects.get(email="b@example.org")
        self.client.force_login(self.la)
        self.client.post(self.team_url(), {"withdraw": row.pk})
        assert self.signup(token).status_code == 409
        page = self.get(self.la, self.team_url())
        assert row.pk not in [inv.pk for inv, _ in page.context["invitations"]]

    # query-assertion-exempt: rule outcome; the invite POST is measured in test_invite_shows_the_link_once_and_stores_only_a_hash
    def test_regenerate_invalidates_the_old_link(self):
        _, old = self.invite()
        row = Invitation.objects.get()
        Invitation.objects.update(expires_at=timezone.now() - timedelta(days=1))
        self.client.force_login(self.tm)  # another manager of the team
        response = self.client.post(self.team_url(), {"regenerate": row.pk})
        new = LINK.search(response.content.decode()).group(2)
        assert new != old
        assert self.open(old).status_code == 404
        row.refresh_from_db()
        assert row.is_open and row.created_by_id == self.tm.pk
        assert self.signup(new).status_code == 303
        assert RoleAudit.objects.get(subject__username="newbie").actor_id == (
            self.tm.pk
        )
        # an accepted invitation cannot be regenerated or withdrawn
        self.client.force_login(self.la)
        for field in ("regenerate", "withdraw"):
            response = self.client.post(self.team_url(), {field: row.pk})
            assert response.status_code == 303
        row.refresh_from_db()
        assert row.withdrawn_at is None

    # query-assertion-exempt: area gate on the accept page; the page cost is measured in test_signup_creates_own_account_and_the_grant
    def test_accept_is_404_while_area_off(self):
        _, token = self.invite()
        set_rollout(league=self.w.a, area="people", mode="shadow")
        self.client.logout()
        assert self.open(token).status_code == 404
        assert self.signup(token).status_code == 404

    # query-assertion-exempt: an action invitation; the flow's costs are measured above
    def test_single_action_invitation(self):
        _, token = self.invite(role="roster.read")
        assert self.signup(token).status_code == 303
        grant = Grant.objects.get(user__username="newbie")
        assert (grant.action, grant.preset) == ("roster.read", None)


class AcceptRulesTest(InvitationTestBase):
    # query-assertion-exempt: rule outcome; accept costs are measured in test_existing_account_accepts_after_login
    def test_shared_account_cannot_accept_people_manage(self):
        _, token = self.invite(role="TEAM_MANAGER")
        response = self.signup(token, username="y")  # = team Y's name (D42)
        assert response.status_code == 409
        assert not User.objects.filter(username="y").exists()

    # query-assertion-exempt: rule outcome; accept costs are measured in test_existing_account_accepts_after_login
    def test_team_left_the_current_season_before_accept(self):
        from gamedays.models import Season, SeasonLeagueTeam

        _, token = self.invite()
        row = SeasonLeagueTeam.objects.create(
            season=Season.objects.create(name="2031"), league=self.w.a
        )
        row.teams.add(self.w.y)  # A's new season without X
        assert self.signup(token).status_code == 409
        assert not Grant.objects.filter(user__username="newbie").exists()


class ReviewFindingsTest(InvitationTestBase):
    # query-assertion-exempt: rule outcome; accept costs are measured in test_existing_account_accepts_after_login
    def test_a_deactivated_inviter_grants_nothing(self):
        _, token = self.invite()
        User.objects.filter(pk=self.la.pk).update(is_active=False)
        assert self.signup(token).status_code == 409
        assert not User.objects.filter(username="newbie").exists()

    # query-assertion-exempt: rule outcome; accept costs are measured in test_existing_account_accepts_after_login
    def test_league_invitation_and_r66_on_accept(self):
        _, token = self.invite(role="LEAGUE_ADMIN", url=self.league_url())
        assert self.signup(token).status_code == 303
        newbie = User.objects.get(username="newbie")
        assert Grant.objects.get(user=newbie).league_id == self.w.a.pk
        # a second league invitation, then the inviter loses LEAGUE_ADMIN
        _, token = self.invite(
            by=newbie, email="z@example.org", role="LEAGUE_ADMIN", url=self.league_url()
        )
        Grant.objects.revoke(Grant.objects.get(user=newbie), by=SYSTEM)
        assert self.signup(token, username="zed").status_code == 409  # the kernel

    # query-assertion-exempt: form outcome; the accept page is measured in test_signup_creates_own_account_and_the_grant
    def test_names_are_kept_and_a_taken_address_logs_in(self):
        _, token = self.invite()
        self.client.logout()
        self.post(
            token,
            {
                "username": "newbie",
                "first_name": "Nora",
                "last_name": "Neu",
                "password1": "A-long-pass-123",
                "password2": "A-long-pass-123",
            },
        )
        assert User.objects.get(username="newbie").get_full_name() == "Nora Neu"
        _, token = self.invite(email="t@example.org")  # target's address
        self.client.logout()
        page = self.open(token)
        assert "invite-error" in page.content.decode()
        assert self.signup(token, username="second").status_code == 409
        assert not User.objects.filter(username="second").exists()

    # query-assertion-exempt: rule outcome; the invite POST is measured in test_invite_shows_the_link_once_and_stores_only_a_hash
    def test_withdraw_needs_a_role_one_could_grant(self):
        _, token = self.invite()  # SCOREKEEPER, by the league admin
        row = Invitation.objects.get()
        narrow = User.objects.create_user("narrow")
        Grant.objects.grant(narrow, action="people.manage", team=self.w.x, by=SYSTEM)
        self.client.force_login(narrow)
        self.client.post(self.team_url(), {"withdraw": row.pk})
        row.refresh_from_db()
        assert row.withdrawn_at is None
        assert str(row) == f"new@example.org: SCOREKEEPER @ team:{self.w.x.pk}"


class TokenOutOfTheUrlTest(InvitationTestBase):
    """The token is never part of a URL the server sees (access logs)."""

    def test_no_request_carries_the_token_in_its_url(self):
        response, token = self.invite()
        link = LINK.search(response.content.decode()).group(1)
        assert link.endswith("/access/invite/#" + token)  # a fragment
        self.client.logout()
        pin_request_path_caches()
        # the shell: no token lookup; the rollout rows (people on?), the menu
        with self.assertNumQueries(2):
            shell = self.client.get(self.URL)
        assert shell.status_code == 200 and 'id="invite-open"' in shell.content.decode()
        responses = [shell, self.open(token), self.signup(token)]
        for r in responses:
            seen = r.request["PATH_INFO"] + "?" + r.request.get("QUERY_STRING", "")
            assert token not in seen
        assert responses[-1].status_code == 303
        # the page's forms carry it in their body, and the login link does not
        page = self.open(token).content.decode()
        assert f'name="token" value="{token}"' in page or "invite-error" in page
        assert f"next=/access/invite/{token}" not in page


class ShellGateTest(InvitationTestBase):
    # query-assertion-exempt: the gate only; the shell's cost is measured in TokenOutOfTheUrlTest
    def test_shell_is_404_while_people_is_off(self):
        set_rollout(league=self.w.a, area="people", mode="shadow")
        self.client.logout()
        assert self.client.get(self.URL).status_code == 404

    # query-assertion-exempt: page content only
    def test_accept_page_clears_the_tab_s_copy(self):
        _, token = self.invite()
        self.client.logout()
        body = self.open(token).content.decode()
        assert "sessionStorage.removeItem(key)" in body
