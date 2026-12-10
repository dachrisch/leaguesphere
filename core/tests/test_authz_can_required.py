"""``core.authz.views.can_required``: the function-view adapter (R3-5).

A stub policy and rollout stand in for ``access``: ``self.mode`` is the
rollout mode, ``self.allow`` the kernel's answer. No database.
"""

import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.http import Http404, HttpResponse
from django.test import RequestFactory, SimpleTestCase

from core.authz import OFF, ON, SHADOW, register_policy, register_rollout
from core.authz import port
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import can_required


class _User:
    is_authenticated = True
    pk = 7


class TestCanRequired(SimpleTestCase):
    def setUp(self):
        saved = (port._can, port._scopes_for, port._rollout, port._shadow)
        self.addCleanup(lambda: setattr(port, "_can", saved[0]))
        self.addCleanup(lambda: setattr(port, "_scopes_for", saved[1]))
        self.addCleanup(lambda: setattr(port, "_rollout", saved[2]))
        self.addCleanup(lambda: setattr(port, "_shadow", saved[3]))
        port._shadow = None
        self.mode, self.allow, self.seen = OFF, False, []

        def rollout(actor, action, obj, league):
            if self.mode != OFF and obj is not None:
                # like access's lookup: the object's league only where live
                self.seen.append(obj.pk)
            return self.mode

        register_rollout(rollout)
        register_policy(lambda actor, action, obj, league: self.allow, lambda *a: None)

    def request(self, user=None):
        request = RequestFactory().get("/x/")
        request.user = user if user is not None else _User()
        return request

    def view(self, legacy=lambda request, pk: True, **kwargs):
        @can_required("roster.edit", legacy=legacy, **kwargs)
        def page(request, pk):
            """A page."""
            return HttpResponse(f"page {pk}")

        return page

    def test_it_declares_its_action_and_keeps_the_view(self):
        page = self.view()
        assert page.can_action == "roster.edit"
        assert page.__name__ == "page" and page.__doc__ == "A page."

    def test_off_answers_with_the_legacy_check_and_never_loads_the_object(self):
        loads = []
        page = self.view(get_object=lambda request, pk: loads.append(pk))
        assert page(self.request(), pk=3).content == b"page 3"
        assert loads == []

    def test_off_refusal_is_todays_response(self):
        page = self.view(
            legacy=lambda request, pk: False,
            refused=lambda request, pk: HttpResponse("today", status=302),
        )
        assert page(self.request(), pk=3).content == b"today"

    def test_shadow_refusal_is_todays_response_too(self):
        self.mode = SHADOW
        page = self.view(
            legacy=lambda request, pk: False,
            refused=lambda request, pk: HttpResponse("today", status=302),
        )
        assert page(self.request(), pk=3).content == b"today"

    def test_on_asks_the_kernel_on_the_object(self):
        self.mode, self.allow = ON, True

        class Obj:
            pk = 5

        page = self.view(
            legacy=lambda request, pk: pytest.fail("legacy asked"),
            get_object=lambda request, pk: Obj(),
        )
        assert page(self.request(), pk=3).status_code == 200
        assert self.seen == [5]

    def test_on_refusal_is_a_403_whatever_today_did(self):
        self.mode = ON
        page = self.view(refused=lambda request, pk: HttpResponse("today"))
        with pytest.raises(PermissionDenied) as refused:
            page(self.request(), pk=3)
        assert str(refused.value) == REFUSED_DETAIL

    def test_a_refusal_without_todays_response_sends_the_anonymous_to_the_login(self):
        page = self.view(legacy=lambda request, pk: False)
        response = page(self.request(AnonymousUser()), pk=3)
        assert response.status_code == 302 and "next=" in response["Location"]

    def test_a_missing_object_is_a_404_or_the_login(self):
        self.mode = SHADOW  # the rollout loads the object, so does the kernel

        def missing(request, pk):
            raise Http404

        page = self.view(get_object=missing)
        self.mode = ON

        def rollout(actor, action, obj, league):
            obj.pk  # loads it
            return ON

        register_rollout(rollout)
        register_policy(
            lambda actor, action, obj, league: obj.pk, lambda *a: None
        )  # never reached: the rollout raises first and decides "off"
        assert page(self.request(), pk=3).status_code == 200  # legacy decided
        # where the kernel itself loads it, the miss is a 404 / login
        register_rollout(lambda *a: ON)
        with pytest.raises(Http404):
            page(self.request(), pk=3)
        response = page(self.request(AnonymousUser()), pk=3)
        assert response.status_code == 302 and "next=" in response["Location"]

    def test_the_legacy_checks_own_error_stays_todays(self):
        def legacy(request, pk):
            raise ObjectDoesNotExist("no profile")

        page = self.view(legacy=legacy)
        with pytest.raises(ObjectDoesNotExist):
            page(self.request(), pk=3)
