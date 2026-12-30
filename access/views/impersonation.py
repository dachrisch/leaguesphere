"""F5 feature (#3476): SYSTEM_ADMIN "view as user" pages.

``/access/impersonate/`` searches the eligible accounts, ``.../start/`` swaps
the session (POST only) and ``.../stop/`` restores the admin (POST only). The
logout view is wrapped so that logging out during a view-as session ends the
view-as session and returns to the admin instead of ending the admin's session.
"""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.views import LogoutView, redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import TemplateView

from access import impersonation
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import actor_for

NEXT = "next"


def _next(request, fallback: str) -> str:
    target = request.POST.get(NEXT, "")
    if target and url_has_allowed_host_and_scheme(
        target,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return target
    return fallback


class ImpersonationPickerView(TemplateView):
    """Search an eligible account and start viewing as it (active SYSTEM_ADMIN).

    Self-service for the signed-in SYSTEM_ADMIN's own view-as session: the
    dispatch checks ``may_impersonate`` and the start action checks the target.
    """

    self_service = True
    template_name = "access/impersonate.html"

    def dispatch(self, request, *args, **kwargs):
        actor, _unused = actor_for(request)
        if actor.is_anonymous:
            return redirect_to_login(request.get_full_path())
        if impersonation.is_impersonating(request):
            return HttpResponseRedirect(reverse("home"))
        if not impersonation.may_impersonate(actor):
            raise PermissionDenied(REFUSED_DETAIL)
        self.actor = actor
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        query = (self.request.GET.get("q") or "").strip()
        return super().get_context_data(
            query=query,
            results=impersonation.candidates(self.actor, query),
            too_short=bool(query) and len(query) < impersonation.MIN_QUERY,
            **kwargs,
        )


class ImpersonationStartView(View):
    """POST ``user``: start viewing the app as that account (read-only).

    Self-service for the signed-in SYSTEM_ADMIN's own view-as session: the
    dispatch checks ``may_impersonate`` and the target is checked against the
    SYSTEM_ADMIN, superuser and inactive-account rules.
    """

    self_service = True
    http_method_names = ["post"]

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        actor, _unused = actor_for(request)
        if not impersonation.may_impersonate(actor):
            raise PermissionDenied(REFUSED_DETAIL)
        self.actor = actor
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        fallback = reverse("access-impersonate")
        if impersonation.is_impersonating(request):
            raise PermissionDenied(REFUSED_DETAIL)
        raw = str(request.POST.get("user", ""))
        target = (
            get_user_model().objects.filter(pk=int(raw)).first()
            if raw.isdigit()
            else None
        )
        if target is None or not impersonation.can_be_impersonated(
            target, actor_user_id=self.actor.user_id
        ):
            messages.error(request, _("Dieser Benutzer kann nicht angesehen werden."))
            return HttpResponseRedirect(_next(request, fallback), status=303)
        impersonation.start_impersonation(request, self.actor.user, target)
        messages.info(
            request,
            _("Du siehst die App jetzt als %(user)s. Änderungen sind gesperrt.")
            % {"user": target.get_username()},
        )
        return HttpResponseRedirect(_next(request, reverse("home")), status=303)


class ImpersonationStopView(View):
    """POST: end the view-as session and return to the admin account.

    Self-service for the signed-in admin's own view-as session: the session
    state is the proof that this is the impersonation it ends.
    """

    self_service = True
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        if not impersonation.is_impersonating(request):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            return HttpResponseRedirect(reverse("home"), status=303)
        impersonation.stop_impersonation(request)
        messages.info(request, _("Die Ansicht als Benutzer wurde beendet."))
        return HttpResponseRedirect(_next(request, reverse("home")), status=303)


class ImpersonationAwareLogoutView(LogoutView):
    """Logout during a view-as session stops the view-as session instead of
    ending the admin's session (defaults: logout while impersonating = stop).

    Self-service for the signed-in user's own session: the session state
    decides whether this logs out or only ends the view-as session.
    """

    self_service = True

    def post(self, request, *args, **kwargs):
        if impersonation.is_impersonating(request):
            impersonation.stop_impersonation(request)
            messages.info(request, _("Die Ansicht als Benutzer wurde beendet."))
            return HttpResponseRedirect(reverse("home"))
        return super().post(request, *args, **kwargs)
