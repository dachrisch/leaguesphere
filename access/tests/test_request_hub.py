"""The requests hub at ``/requests/`` and its open-request counts.

The hub aggregates the access requests, open player transfers and open
player change requests; each count follows the inbox decision of the row.
"""

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from access.models import SYSTEM, Grant
from access.service import request_hub
from access.service import requests as access_requests
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import OFF, ON, Actor
from gamedays.tests.setup_factories.factories import TeamFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.models import PassNumberChangeRequest
from roster.tests.setup_factories.factories_roster import (
    PlayerlistFactory,
    PlayerlistTransferFactory,
)


def _make_transfer(giving, receiving, status="pending"):
    return PlayerlistTransferFactory(
        current_team=PlayerlistFactory(team=giving),
        new_team=receiving,
        status=status,
    )


def _make_change(team, status="pending"):
    row = PlayerlistFactory(team=team)
    return PassNumberChangeRequest.objects.create(
        player=row.player,
        playerlist=row,
        requested_number="12345",
        status=status,
    )


@override_settings(AUTHZ_CONTEXT=True)
class RequestHubBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = w = World()
        cls.la = User.objects.create_user("hub-la")
        Grant.objects.grant(cls.la, preset="LEAGUE_ADMIN", league=w.a, by=SYSTEM)
        cls.la_b = User.objects.create_user("hub-la-b")
        Grant.objects.grant(cls.la_b, preset="LEAGUE_ADMIN", league=w.b, by=SYSTEM)
        cls.tm = User.objects.create_user("hub-tm")
        Grant.objects.grant(cls.tm, preset="TEAM_MANAGER", team=w.x, by=SYSTEM)
        cls.club_mgr = User.objects.create_user("hub-club")
        Grant.objects.grant(
            cls.club_mgr, preset="CLUB_MANAGER", club=w.club_a, by=SYSTEM
        )
        cls.sa = User.objects.create_user("hub-sa")
        Grant.objects.grant(cls.sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        cls.plain = User.objects.create_user("hub-plain")
        cls.staff = User.objects.create_user("hub-staff", is_staff=True)
        cls.requester = User.objects.create_user("hub-requester")

    def setUp(self):
        set_rollout(league="all", area="rosters", mode=ON)
        set_rollout(league="all", area="people", mode=ON)
        cache.clear()

    def get(self, user, url):
        if user is None:
            self.client.logout()
        else:
            self.client.force_login(user)
        pin_request_path_caches()
        return self.client.get(url)

    def raw_get(self, url):
        pin_request_path_caches()
        return self.client.get(url)


class RequestHubCountsTest(RequestHubBase):
    def test_anonymous_actor_gets_zero_counts(self):
        counts = request_hub.counts(Actor())

        assert counts == request_hub.RequestCounts()
        assert counts.total == 0

    def test_counts_are_cached_on_the_actor(self):
        actor = Actor(user=self.la)
        first = request_hub.counts(actor)
        with self.assertNumQueries(0):
            assert request_hub.counts(actor) is first

    def test_access_request_counts_for_the_approver(self):
        access_requests.file(
            Actor(user=self.requester),
            access_requests.target("SCOREKEEPER", team=self.w.x),
        )

        counts = request_hub.counts(Actor(user=self.la))

        assert (counts.access, counts.transfers, counts.pass_numbers) == (1, 0, 0)
        assert counts.total == 1

    def test_pending_transfers_count_only_where_the_actor_may_act(self):
        _make_transfer(self.w.x, self.w.y)
        _make_transfer(self.w.x, self.w.y)

        assert request_hub.counts(Actor(user=self.la)).transfers == 2
        assert request_hub.counts(Actor(user=self.la_b)).transfers == 0
        assert request_hub.counts(Actor(user=self.tm)).transfers == 2
        assert request_hub.counts(Actor(user=self.club_mgr)).transfers == 2
        assert request_hub.counts(Actor(user=self.sa)).transfers == 2
        assert request_hub.counts(Actor(user=self.plain)).transfers == 0

    def test_decided_transfers_are_not_counted(self):
        _make_transfer(self.w.x, self.w.y, status="approved")

        assert request_hub.counts(Actor(user=self.la)).transfers == 0

    def test_a_co_owned_sg_team_counts_for_the_club_manager(self):
        sg = TeamFactory(name="Hub SG", description="Hub SG", is_sg=True, club=None)
        sg.sg_clubs.add(self.w.club_a, self.w.club_b)
        _make_transfer(sg, self.w.y)

        assert request_hub.counts(Actor(user=self.club_mgr)).transfers == 1
        assert request_hub.counts(Actor(user=self.la_b)).transfers == 0

    def test_legacy_staff_counts_pending_transfers_while_the_area_is_off(self):
        set_rollout(league="all", area="rosters", mode=OFF)
        _make_transfer(self.w.x, self.w.y)

        assert request_hub.counts(Actor(user=self.staff)).transfers == 1
        assert request_hub.counts(Actor(user=self.tm)).transfers == 0
        assert request_hub.counts(Actor(user=self.plain)).transfers == 0

    def test_priming_helpers_skip_empty_and_cached_ids(self):
        actor = Actor(user=self.club_mgr)
        request_hub._prime_current_leagues(actor, set())
        request_hub._prime_current_leagues(actor, {self.w.x.pk})
        with self.assertNumQueries(0):
            request_hub._prime_current_leagues(actor, {self.w.x.pk})
        request_hub._prime_team_clubs(actor, set())
        request_hub._prime_team_clubs(actor, {self.w.x.pk})
        with self.assertNumQueries(0):
            request_hub._prime_team_clubs(actor, {self.w.x.pk})

        sg_empty = TeamFactory(
            name="Hub SG empty", description="Hub SG empty", is_sg=True
        )
        clubless = TeamFactory(
            name="Hub clubless", description="Hub clubless", club=None
        )
        request_hub._prime_team_clubs(actor, {sg_empty.pk, clubless.pk})

        assert actor.cache[("team_club_ids", self.w.x.pk)] == frozenset(
            {self.w.club_a.pk}
        )
        assert actor.cache[("team_club_ids", sg_empty.pk)] == frozenset()
        assert actor.cache[("team_club_ids", clubless.pk)] == frozenset(
            {clubless.club_id}
        )

    def test_pending_player_changes_count_for_the_leagues_admin(self):
        _make_change(self.w.x)
        _make_change(self.w.x)

        assert request_hub.counts(Actor(user=self.la)).pass_numbers == 2
        assert request_hub.counts(Actor(user=self.la_b)).pass_numbers == 0
        assert request_hub.counts(Actor(user=self.tm)).pass_numbers == 0
        assert request_hub.counts(Actor(user=self.club_mgr)).pass_numbers == 0
        assert request_hub.counts(Actor(user=self.sa)).pass_numbers == 2

    def test_decided_player_changes_are_not_counted(self):
        _make_change(self.w.x, status="approved")

        assert request_hub.counts(Actor(user=self.la)).pass_numbers == 0

    def test_a_change_without_a_roster_row_is_not_counted(self):
        row = _make_change(self.w.x)
        row.playerlist.delete()

        assert request_hub.counts(Actor(user=self.la)).pass_numbers == 0

    def test_a_change_in_a_team_without_a_league_is_not_counted(self):
        bare = TeamFactory(name="Hub bare", description="Hub bare")
        _make_change(bare)

        assert request_hub.counts(Actor(user=self.la)).pass_numbers == 0

    def test_legacy_staff_counts_pending_changes_while_the_area_is_off(self):
        set_rollout(league="all", area="rosters", mode=OFF)
        _make_change(self.w.x)

        assert request_hub.counts(Actor(user=self.staff)).pass_numbers == 1
        assert request_hub.counts(Actor(user=self.plain)).pass_numbers == 0


class RequestHubPageTest(RequestHubBase):
    def test_hub_is_at_requests_and_shows_the_three_request_counts(self):
        access_requests.file(
            Actor(user=self.requester),
            access_requests.target("SCOREKEEPER", team=self.w.x),
        )
        _make_transfer(self.w.x, self.w.y)
        _make_change(self.w.x)

        response = self.get(self.la, reverse("requests-inbox"))
        body = response.content.decode()

        assert response.status_code == 200
        assert reverse("requests-inbox") == "/requests/"
        assert response.context["counts"].total == 3
        assert "Zugriffsanfragen" in body
        assert "Offene Spielerwechsel" in body
        assert "Offene Spieleränderungen" in body
        assert reverse("roster-transfer-list") in body
        assert reverse("roster-pass-number-list") in body
        assert "access-badge" not in body
        assert 'class="ls-account__count">3<' in body

    def test_old_access_inbox_url_redirects_permanently(self):
        plain = self.get(self.la, "/access/inbox/")
        assert plain.status_code == 301
        assert plain.url == "/requests/"

        paged = self.raw_get("/access/inbox/?page=2")
        assert paged.status_code == 301
        assert paged.url == "/requests/?page=2"

    def test_hub_refuses_anonymous_and_users_without_people_manage(self):
        anonymous = self.get(None, reverse("requests-inbox"))
        assert anonymous.status_code == 302
        assert "/login/" in anonymous["Location"]
        assert self.get(self.plain, reverse("requests-inbox")).status_code == 403

    def test_hub_refuses_while_people_is_off(self):
        set_rollout(league="all", area="people", mode=OFF)

        assert self.get(self.la, reverse("requests-inbox")).status_code == 403

    def test_hub_shows_only_actionable_roster_counts(self):
        _make_transfer(self.w.x, self.w.y)
        _make_change(self.w.x)

        response = self.get(self.la_b, reverse("requests-inbox"))

        assert response.status_code == 200
        counts = response.context["counts"]
        assert (counts.access, counts.transfers, counts.pass_numbers) == (0, 0, 0)
