"""Template writes, mock teams and Swiss writes through the kernel (R3-8).

With the area *on* the kernel decides per sharing level (D39): the owner
always; a private template's league admin; an association template's league
admins (leagues whose current season has a team of the association); a global
template's ``SYSTEM_ADMIN``. A template follows its league's ``templates``
switch, or the platform ``misc`` switch without a league. Mock teams are
``team.create_mock`` (``misc``), Swiss writes ``gameday.edit`` (``gamedays``).
With every area *off*, the legacy rules answer exactly as before.
"""

import importlib
from http import HTTPStatus

from django.apps import apps as django_apps
from django.contrib.auth.models import User
from django.contrib.auth.models import AnonymousUser
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from access.models import AuditEvent
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON, SHADOW
from core.authz.errors import REFUSED_DETAIL
from gameday_designer.models import ScheduleTemplate, TemplateApplication
from gameday_designer.permissions import SWISS_DETAIL
from gamedays.models import Association, Gameday, League, Team
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

PRIVATE = ScheduleTemplate.SHARING_PRIVATE
ASSOCIATION = ScheduleTemplate.SHARING_ASSOCIATION
GLOBAL = ScheduleTemplate.SHARING_GLOBAL


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = w = World()
        cls.assoc = Association.objects.create(abbr="P", name="P")
        Team.objects.filter(pk=w.x.pk).update(association=cls.assoc)  # A is in P
        grant = lambda name, **g: w.user_with(name, **g).user
        cls.la = grant("la", preset="LEAGUE_ADMIN", league=w.a)
        cls.la_b = grant("la_b", preset="LEAGUE_ADMIN", league=w.b)
        cls.sa = grant("sa", preset="SYSTEM_ADMIN")
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.owner = User.objects.create_user("owner")
        mk = lambda name, sharing, **kw: ScheduleTemplate.objects.create(
            name=name, num_teams=4, num_fields=1, sharing=sharing,
            created_by=cls.owner, **kw,
        )  # fmt: skip
        cls.private_a = mk("private_a", PRIVATE, league=w.a)
        cls.orphan = mk("orphan", PRIVATE)
        cls.global_a = mk("global_a", GLOBAL, league=w.a)
        cls.assoc_b = mk("assoc_b", ASSOCIATION, league=w.b, association=cls.assoc)

    def setUp(self):
        pin_request_path_caches()

    def on(self, mode=ON):
        for area in ("templates", "misc", "gamedays"):
            set_rollout(league="all", area=area, mode=mode)
        pin_request_path_caches()

    def api(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def rename(self, user, template, name="renamed", **data):
        # the association filter makes an association template visible to a
        # non-staff user; a private one is visible to its league admin only
        # while that league's `visibility` area is on (R5-3), so while it is
        # off this file decides its league admin in the kernel tests instead
        query = (
            f"?association={template.association_id}" if template.association_id else ""
        )
        return self.api(user).patch(
            f"/api/designer/templates/{template.pk}/{query}",
            {"name": name, **data},
            format="json",
        )

    def name_of(self, template):
        return ScheduleTemplate.objects.get(pk=template.pk).name


class TestTemplateWritesOff(Base):
    def test_the_legacy_rule_decides(self):
        with self.assertNumQueries(3):
            response = self.rename(self.la, self.assoc_b)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.data["detail"] != REFUSED_DETAIL  # the legacy text
        assert self.rename(self.staff, self.assoc_b).status_code == HTTPStatus.OK

    def test_shadow_still_answers_with_the_legacy_rule(self):
        self.on(SHADOW)
        with self.assertNumQueries(5):
            response = self.rename(self.la, self.assoc_b)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert self.name_of(self.assoc_b) == "assoc_b"


class TestTemplateWritesOn(Base):
    def test_an_association_template_is_its_associations_league_admins(self):
        self.on()
        with self.assertNumQueries(9):
            response = self.rename(self.la, self.assoc_b)
        assert response.status_code == HTTPStatus.OK
        assert self.rename(self.la_b, self.assoc_b, "x").status_code == 403
        assert self.name_of(self.assoc_b) == "renamed"  # DB unchanged by la_b

    def test_the_owner_always_edits_their_own(self):
        self.on()
        with self.assertNumQueries(7):
            response = self.rename(self.owner, self.orphan)
        assert response.status_code == HTTPStatus.OK

    def test_a_global_template_is_the_system_admins(self):
        self.on()
        with self.assertNumQueries(4):
            response = self.rename(self.la, self.global_a)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert self.rename(self.sa, self.global_a).status_code == HTTPStatus.OK

    def test_a_private_template_stays_invisible_while_visibility_is_off(self):
        # R5-3 shows a private template to its league's admin only while that
        # league's `visibility` area is on; `on()` here switches `templates`,
        # `misc` and `gamedays`, so the library keeps today's query (one more
        # query: the `visibility` switch lookup).
        self.on()
        with self.assertNumQueries(3):
            response = self.rename(self.la, self.private_a)
        assert response.status_code == HTTPStatus.NOT_FOUND
        # a non-staff system admin too: the kernel would allow the write, the
        # visibility queryset (R5-3) does not show the template to them
        assert self.rename(self.sa, self.private_a).status_code == 404

    def test_a_system_admins_write_and_delete_are_audited(self):
        self.on()
        with self.assertNumQueries(12):
            response = self.rename(self.sa, self.assoc_b)
        assert response.status_code == HTTPStatus.OK
        response = self.api(self.sa).delete(
            f"/api/designer/templates/{self.assoc_b.pk}/?association={self.assoc.pk}"
        )
        assert response.status_code == HTTPStatus.NO_CONTENT
        rows = AuditEvent.objects.filter(action="template.share")
        # recorded in the leagues the template is shared with (A is in P)
        assert (
            sorted(rows.values_list("scope_key", flat=True))
            == [f"league:{self.w.a.pk}"] * 2
        )


class TestSharing(Base):
    def test_raising_to_association_needs_template_share(self):
        # the league admin owns a private template of their league
        mine = ScheduleTemplate.objects.create(
            name="mine", num_teams=4, num_fields=1, sharing=PRIVATE,
            league=self.w.a, created_by=self.la,
        )  # fmt: skip
        data = {"sharing": ASSOCIATION, "association": self.assoc.pk}
        with self.assertNumQueries(4):
            response = self.rename(self.la, mine, **data)
        assert response.status_code == HTTPStatus.BAD_REQUEST  # off: staff only
        self.on()
        assert self.rename(self.la, mine, **data).status_code == HTTPStatus.OK
        template = ScheduleTemplate.objects.get(pk=mine.pk)
        assert (template.sharing, template.association_id) == (
            ASSOCIATION,
            self.assoc.pk,
        )

    def test_an_association_outside_the_admins_leagues_is_refused(self):
        self.on()
        other = Association.objects.create(abbr="Q", name="Q")
        data = {"sharing": ASSOCIATION, "association": other.pk}
        with self.assertNumQueries(7):
            response = self.rename(self.la, self.assoc_b, **data)
        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert "sharing" in response.data

    def test_moving_to_another_association_is_decided_like_sharing_there(self):
        other = Association.objects.create(abbr="Q", name="Q")
        move = {"association": other.pk}
        # off: today's rule lets the move through (no ``sharing`` sent)
        with self.assertNumQueries(7):
            response = self.rename(self.staff, self.assoc_b, **move)
        assert response.status_code == HTTPStatus.OK
        ScheduleTemplate.objects.filter(pk=self.assoc_b.pk).update(
            association=self.assoc
        )
        self.on()
        response = self.rename(self.la, self.assoc_b, **move)
        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert "association" in response.data
        assert ScheduleTemplate.objects.get(pk=self.assoc_b.pk).association_id == (
            self.assoc.pk
        )
        # within the admin's own association it is allowed
        stay = {"association": self.assoc.pk}
        assert self.rename(self.la, self.assoc_b, **stay).status_code == 200

    def test_a_private_templates_association_needs_no_decision(self):
        self.on()
        other = Association.objects.create(abbr="Q", name="Q")
        with self.assertNumQueries(9):
            response = self.rename(self.owner, self.orphan, association=other.pk)
        assert response.status_code == HTTPStatus.OK

    def test_global_sharing_is_the_system_admins(self):
        self.on()
        with self.assertNumQueries(5):
            response = self.rename(self.la, self.assoc_b, sharing=GLOBAL)
        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert self.rename(self.sa, self.assoc_b, sharing=GLOBAL).status_code == 200

    def save(self, user, sharing, **extra):
        return self.api(user).post(
            "/api/designer/templates/save-from-designer/",
            {
                "name": f"saved-{user.username}",
                "num_teams": 4,
                "num_fields": 1,
                "num_groups": 1,
                "sharing": sharing,
                "slots": [],
                **extra,
            },
            format="json",
        )

    def test_save_from_designer_shares_globally_through_the_kernel(self):
        with self.assertNumQueries(1):  # off: the rollout rows, then refused
            response = self.save(self.sa, GLOBAL)
        assert response.status_code == HTTPStatus.BAD_REQUEST
        self.on()
        assert self.save(self.sa, GLOBAL).status_code == HTTPStatus.CREATED
        assert self.save(self.la, GLOBAL).status_code == HTTPStatus.BAD_REQUEST

    # query-assertion-exempt: the stamped league is the observable; the save's cost is measured in test_save_from_designer_shares_globally_through_the_kernel
    def test_a_template_saved_from_a_gameday_carries_its_league(self):
        # R3-8: without the league the league admin's template.share cannot
        # apply to the template he just saved from his gameday (M2 step 4b)
        self.on()
        response = self.save(self.la, PRIVATE, gameday_id=self.w.gd.pk)
        assert response.status_code == HTTPStatus.CREATED
        template = ScheduleTemplate.objects.get(pk=response.data["id"])
        assert template.league_id == self.w.a.pk

    def test_an_unknown_gameday_is_a_400(self):
        self.on()
        response = self.save(self.sa, PRIVATE, gameday_id=999999)
        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.data["error"] == "Unknown gameday."

    # query-assertion-exempt: the refusal and the row count are the observable; no query budget changes
    def test_a_bad_slot_is_a_400_and_leaves_no_orphan_template(self):
        self.on()
        before = ScheduleTemplate.objects.count()
        response = self.save(
            self.sa, PRIVATE, slots=[{"field": "one", "slot_order": 1}]
        )
        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.data["error"] == "Invalid slot data."
        assert ScheduleTemplate.objects.count() == before


class TestSaveServiceDefault(Base):
    """Without a kernel decision the service keeps the legacy rule: staff only."""

    def test_the_default_is_staff_only(self):
        from gameday_designer.service.template_actions import (
            TemplateActionError,
            save_template_from_designer,
        )

        data = {
            "name": "svc",
            "num_teams": 4,
            "num_fields": 1,
            "num_groups": 1,
            "sharing": GLOBAL,
            "slots": [],
        }
        with self.assertRaises(TemplateActionError):
            save_template_from_designer(data, self.sa)
        with self.assertNumQueries(3):  # savepoint, insert, release; no decision
            template = save_template_from_designer(data, self.staff)
        assert template.sharing == GLOBAL


class TestSaveValidation(SimpleTestCase):
    """Bad payloads are refused before any row is written (M2 step 4b)."""

    def payload(self, **extra):
        return {
            "name": "x",
            "num_teams": 4,
            "num_fields": 1,
            "num_groups": 1,
            "slots": [],
            **extra,
        }

    def refused(self, data):
        from gameday_designer.service.template_actions import (
            TemplateActionError,
            save_template_from_designer,
        )

        with self.assertRaises(TemplateActionError) as caught:
            save_template_from_designer(data, AnonymousUser())
        return caught.exception.reason

    # query-assertion-exempt: the payload is refused before any query
    def test_a_non_integer_gameday_id(self):
        assert self.refused(self.payload(gameday_id="1")) == "gameday"

    # query-assertion-exempt: the payload is refused before any query
    def test_num_groups_must_be_a_positive_integer(self):
        assert self.refused(self.payload(num_groups="1")) == "num-groups"

    # query-assertion-exempt: the payload is refused before any query
    def test_slots_must_be_a_list_of_objects_with_integer_ids(self):
        assert self.refused(self.payload(slots="x")) == "slot"
        assert self.refused(self.payload(slots=["x"])) == "slot"
        assert self.refused(self.payload(slots=[{"field": True}])) == "slot"
        assert self.refused(self.payload(slots=[{"home_team": "7"}])) == "slot"


class TestMockTeams(Base):
    def create(self, user, name="Mock"):
        return self.api(user).post(
            "/api/designer/teams/", {"name": name}, format="json"
        )

    def test_off_staff_creates_mock_teams(self):
        with self.assertNumQueries(1):
            response = self.create(self.sa)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert self.create(self.staff).status_code == HTTPStatus.CREATED

    def test_on_the_system_admin_creates_them_and_staff_alone_does_not(self):
        self.on()
        with self.assertNumQueries(6):
            response = self.create(self.sa)
        assert response.status_code == HTTPStatus.CREATED
        response = self.create(self.staff, "Mock 2")
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.data["detail"] != REFUSED_DETAIL  # the legacy text
        bulk = self.api(self.sa).post(
            "/api/designer/teams/bulk/", {"count": 2}, format="json"
        )
        assert bulk.status_code == HTTPStatus.CREATED


class TestSwiss(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.draft = cls.w.draft

    def times(self, user):
        return self.api(user).post(
            f"/api/designer/gamedays/{self.draft.pk}/swiss/round-times/",
            {},
            format="json",
        )

    def test_off_only_staff_or_the_author(self):
        with self.assertNumQueries(2):
            response = self.times(self.la)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.data["detail"] == SWISS_DETAIL

    def test_off_anonymous_safe_methods_stay_unauthenticated(self):
        url = f"/api/designer/gamedays/{self.draft.pk}/swiss/round-times/"
        with self.assertNumQueries(0):
            response = APIClient().get(url)
        assert response.status_code == HTTPStatus.UNAUTHORIZED
        assert APIClient().options(url).status_code == HTTPStatus.UNAUTHORIZED
        signed_in = self.api(self.la).get(url)
        assert signed_in.status_code == HTTPStatus.METHOD_NOT_ALLOWED

    def test_on_the_league_admin_of_the_gameday(self):
        self.on()
        with self.assertNumQueries(3):
            response = self.times(self.la)
        # past the gate: the empty body is the request's own error
        assert response.status_code == HTTPStatus.BAD_REQUEST
        response = self.times(self.la_b)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.data["detail"] == SWISS_DETAIL

    def test_on_a_system_admins_swiss_write_is_audited(self):
        from gameday_designer.tests.test_swiss_tournament_service import make_teams

        teams = make_teams(4, prefix="S")
        self.on()
        payload = {
            "seed_team_ids": [t.pk for t in teams],
            "rounds": 3,
            "fields": 2,
            "game_duration": 30,
        }
        client = self.api(self.sa)
        with self.assertNumQueries(14):
            response = client.post(
                f"/api/designer/gamedays/{self.draft.pk}/swiss/setup/",
                payload,
                format="json",
            )
        assert response.status_code == HTTPStatus.OK
        rows = AuditEvent.objects.filter(action="gameday.edit")
        assert list(rows.values_list("scope_key", "object_ref")) == [
            (f"league:{self.w.a.pk}", f"Gameday:{self.draft.pk}")
        ]


class TestConfig(Base):
    def config(self, user):
        return self.api(user).get("/api/designer/config/")

    def test_off_the_permissions_equal_the_legacy_staff_answer(self):
        # every action is decided with `legacy=is_staff` while the areas are
        # off, so a staff user's answers are today's buttons (D56) ...
        with self.assertNumQueries(2):  # profile, rollout rows
            data = self.config(self.staff).data
        assert "is_staff" not in data
        assert data["permissions"] == {
            "template.share": True,
            "template.share_global": True,
            "team.create_mock": True,
        }
        # ... and an LA without staff keeps today's (staff-only) answer
        data = self.config(self.la).data
        assert data["permissions"] == {
            "template.share": False,
            "template.share_global": False,
            "team.create_mock": False,
        }

    def test_on_the_permissions_come_from_the_grants(self):
        self.on()
        with self.assertNumQueries(3):  # profile, rollout rows, grants
            data = self.config(self.sa).data
        assert "is_staff" not in data
        assert data["permissions"] == {
            "template.share": True,
            "template.share_global": True,
            "team.create_mock": True,
        }
        assert self.config(self.staff).data["permissions"] == {
            "template.share": False,
            "template.share_global": False,
            "team.create_mock": False,
        }


class TestBackfill(TestCase):
    """The migration gives a template the league it was applied in."""

    def test_most_applications_win_ties_go_to_the_lowest_league(self):
        w = World()
        third = League.objects.create(name="C")
        gd_c = w.gameday(third, Gameday.STATUS_PUBLISHED)
        mk = lambda name: ScheduleTemplate.objects.create(
            name=name, num_teams=4, num_fields=1
        )
        mostly_b, tie, never = mk("mostly_b"), mk("tie"), mk("never")
        apply = lambda t, gd: TemplateApplication.objects.create(
            template=t, gameday=gd, team_mapping={}
        )
        apply(mostly_b, w.gd), apply(mostly_b, w.gd_b), apply(mostly_b, w.gd_b)
        apply(tie, gd_c), apply(tie, w.gd_b)
        migration = importlib.import_module(
            "gameday_designer.migrations.0006_scheduletemplate_league"
        )
        with self.assertNumQueries(3):  # the counts, one update per template
            migration.backfill_league(django_apps, None)
        league = lambda t: ScheduleTemplate.objects.get(pk=t.pk).league_id
        assert league(mostly_b) == w.b.pk
        assert league(tie) == w.b.pk  # B was created before C
        assert league(never) is None
