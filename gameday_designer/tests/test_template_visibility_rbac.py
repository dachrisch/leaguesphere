"""The designer's template library: a private template belongs to its league (R5-3).

R3-8 gave ``ScheduleTemplate`` its nullable ``league`` FK and made a private
template's *write* the league admin's (``template.share`` on its league). R5-3
makes the library *show* it: with the ``visibility`` area *on* for a template's
league, that league's admin and a platform grant see its private templates;
another league's admin still does not. A template without a league stays the
owner's and staff's (R3-8). With every area *off* the library is exactly
today's query; *shadow* keeps it and records the comparison.

``ConfigView`` is untouched here (D56 kept the two rows off one file; R6-4
later removed its ``is_staff`` key).
"""

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from access import shadow
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON, SHADOW
from gameday_designer.models import ScheduleTemplate
from gamedays.models import Association, Team
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

PRIVATE = ScheduleTemplate.SHARING_PRIVATE
ASSOCIATION = ScheduleTemplate.SHARING_ASSOCIATION
GLOBAL = ScheduleTemplate.SHARING_GLOBAL
LIST_URL = "/api/designer/templates/"


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = w = World()
        cls.assoc = Association.objects.create(abbr="P", name="P")
        Team.objects.filter(pk=w.x.pk).update(association=cls.assoc)  # A is in P
        cls.la = w.user_with("la", preset="LEAGUE_ADMIN", league=w.a).user
        cls.la_b = w.user_with("la_b", preset="LEAGUE_ADMIN", league=w.b).user
        cls.sa = w.user_with("sa", preset="SYSTEM_ADMIN").user
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.owner = User.objects.create_user("owner")

        def mk(name, sharing, **fields):
            return ScheduleTemplate.objects.create(
                name=name,
                num_teams=4,
                num_fields=1,
                sharing=sharing,
                created_by=cls.owner,
                **fields,
            )

        cls.private_a = mk("private_a", PRIVATE, league=w.a)
        cls.private_b = mk("private_b", PRIVATE, league=w.b)
        cls.orphan = mk("orphan", PRIVATE)
        cls.assoc_t = mk("assoc_t", ASSOCIATION, league=w.b, association=cls.assoc)
        cls.global_t = mk("global_t", GLOBAL, league=w.a)

    def setUp(self):
        pin_request_path_caches()
        shadow.flush()

    def mode(self, league, mode=ON):
        set_rollout(league=league, area="visibility", mode=mode)
        pin_request_path_caches()

    def ids(self, user, query=""):
        client = APIClient()
        client.force_authenticate(user)
        response = client.get(f"{LIST_URL}{query}")
        assert response.status_code == 200, response.status_code
        return {row["id"] for row in response.data["results"]}

    def mine(self):
        return {
            self.private_a.pk,
            self.private_b.pk,
            self.orphan.pk,
            self.assoc_t.pk,
            self.global_t.pk,
        }


class TestTheProbe(Base):
    def test_the_probe_is_the_visibility_area(self):
        """Pinned here too: a catalogue move fails in both lanes that use it."""
        from access.actions import ACTION_AREA
        from gameday_designer.views_templates import VISIBILITY_ACTION

        assert ACTION_AREA[VISIBILITY_ACTION] == "visibility"


class TestOff(Base):
    def test_the_library_is_todays_query(self):
        # global + own + the association the user's team is in; a private
        # template of somebody else is not there, not even for a non-staff
        # system admin
        assert self.ids(self.la) == {self.global_t.pk}
        assert self.ids(self.sa) == {self.global_t.pk}
        assert self.ids(self.owner) == self.mine()
        assert self.ids(self.staff) == self.mine()


class TestOn(Base):
    def test_a_league_admin_sees_their_leagues_private_template(self):
        self.mode(self.w.a)
        ids = self.ids(self.la)
        assert self.private_a.pk in ids
        assert self.private_b.pk not in ids

    def test_another_leagues_admin_does_not(self):
        self.mode(self.w.a)
        ids = self.ids(self.la_b)
        assert self.private_a.pk not in ids
        assert self.private_b.pk not in ids  # B is off: today's rule

    def test_both_leagues_on(self):
        self.mode(self.w.a)
        self.mode(self.w.b)
        assert self.private_a.pk in self.ids(self.la)
        assert self.private_b.pk not in self.ids(self.la)
        assert self.private_a.pk not in self.ids(self.la_b)
        assert self.private_b.pk in self.ids(self.la_b)

    def test_a_system_admin_sees_every_leagues_private_template(self):
        """A platform grant reaches every league that is on (the row's D12 half)."""
        self.mode(self.w.a)
        self.mode(self.w.b)
        ids = self.ids(self.sa)
        assert {self.private_a.pk, self.private_b.pk} <= ids
        # a template without a league follows the platform `misc` row (R3-8),
        # which this rule does not widen: owner and staff keep it.
        assert self.orphan.pk not in ids

    def test_a_template_without_a_league_stays_the_owners(self):
        self.mode(self.w.a, ON)
        assert self.orphan.pk not in self.ids(self.la)
        assert self.orphan.pk in self.ids(self.owner)

    def test_staff_keep_everything(self):
        self.mode(self.w.a)
        assert self.ids(self.staff) == self.mine()

    def test_the_personal_filter_stays_the_actors_own(self):
        """``?sharing=personal`` means "mine"; the league's view has no filter."""
        self.mode(self.w.a)
        assert self.ids(self.la, "?sharing=personal") == set()
        assert self.private_a.pk in self.ids(self.la)

    def test_another_leagues_private_template_is_a_404_on_detail(self):
        self.mode(self.w.b)
        client = APIClient()
        client.force_authenticate(self.la)
        assert client.get(f"{LIST_URL}{self.private_b.pk}/").status_code == 404


class TestOneSwitchLoadPerRequest(Base):
    def test_the_second_call_reuses_the_requests_rollout_load(self):
        """The library is asked at most twice per request; the map is cached."""
        from core.authz import Actor
        from gameday_designer.views_templates import private_templates_q

        self.mode(self.w.a)
        actor = Actor(user=self.la)
        private_templates_q(actor, self.la)  # the switch rows and the grants
        with self.assertNumQueries(0):
            q = private_templates_q(actor, self.la)
        assert q is not None


class TestShadow(Base):
    def test_shadow_keeps_the_library_and_records_the_comparison(self):
        self.mode(self.w.a, SHADOW)
        with self.assertLogs("authz.shadow", "WARNING") as logs:
            ids = self.ids(self.la)
        assert self.private_a.pk not in ids  # today's query decides
        assert any("kind=widening" in line for line in logs.output)
        assert any("area=visibility" in line for line in logs.output)
