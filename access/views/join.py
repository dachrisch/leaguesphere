"""Using a team join link (R4-8; R74, D45).

``/access/join/#<token>`` (also as the QR code): the token travels in the
fragment, which no request carries, so no access log holds it; the page's
script posts it, and every later step posts it again. A signed-out visitor creates an account with their
own password and files an access request for the team; a signed-in user only
files the request. Either way the person picks a preset the link's creator
could grant (``SCOREKEEPER`` first by default) and gives a reason; nothing is
granted until an approver of R4-7 agrees. Registration stays closed
otherwise (``/auth/register/`` is staff-only).

**Rate limit (D45).** Failed attempts (a form error, a refusal) count per
link and client address; after ``JOIN_RATE_LIMIT`` of them (default 20) in an
hour that client gets 429 on that link. Successful uses are bounded by the
link's own ``max_uses``. The address is nginx's ``X-Real-IP`` (the real client since
#2998), else ``REMOTE_ADDR``; a junk sender can only block the one link they
hold, from their own address. The cache is per process (``LocMemCache``).

Exists only where every area of the team's leagues is *on*
(``access.service.join.links_work``); a 404 otherwise.
"""

from django.conf import settings
from django.contrib.auth import login
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views import View

from access.models import JoinLink
from access.service import join, requests
from access.service.roles import label_of
from access.views.invite import SignupForm
from core.authz.views import actor_for

TEMPLATE = "access/join.html"
OPEN_TEMPLATE = "access/join_open.html"
WINDOW = 3600


def _key(request, link) -> str:
    return f"access-join-fail:{link.pk}:{client_address(request)}"


def client_address(request) -> str:
    """The client's address: ``X-Real-IP`` as nginx sets it (it overwrites any
    value a client sent, and since #2998 resolves the real client behind
    Traefik), else ``REMOTE_ADDR`` (no nginx: the development server)."""
    return request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR", "")


def _over_limit(request, link) -> bool:
    """Has this client failed too often on this link within the hour?"""
    limit = getattr(settings, "JOIN_RATE_LIMIT", 20)
    return (cache.get(_key(request, link)) or 0) >= limit


def _failed(request, link) -> None:
    """Count one failed attempt (a form error or a refusal) on this link."""
    key = _key(request, link)
    cache.add(key, 0, WINDOW)
    try:
        cache.incr(key)
    except ValueError:  # expired between add and incr
        cache.set(key, 1, WINDOW)


class JoinTeamView(View):
    """Join a team: the visitor's own new account, or the signed-in one.

    Self-service (R3-1's check): it creates only the visitor's own account
    and files an access request in their own name; it grants nothing. The
    link (usable, its preset among what its creator could grant) and the
    request's rules are checked in ``access.service.join.use`` in ``post()``.
    """

    self_service = True
    http_method_names = ["get", "post"]

    def get(self, request):
        """The shell: the token is in the link's fragment (the QR code holds
        the same link), which no request carries; the script posts it."""
        return render(request, OPEN_TEMPLATE)

    def post(self, request):
        self.token = request.POST.get("token", "")
        self.link = JoinLink.objects.by_token(self.token)
        if self.link is None:
            raise Http404("unknown join link")
        actor, _unused = actor_for(request)
        if not join.links_work(actor, self.link.team):
            raise Http404("unknown join link")
        if request.POST.get("step") == "open":
            return self.render_page(request)
        if _over_limit(request, self.link):
            return HttpResponse(_("access.join.rate_limited"), status=429)
        response = self._post(request)
        if response.status_code >= 400:
            _failed(request, self.link)
        return response

    def render_page(self, request, status=200, **extra):
        presets = join.offered_presets(self.link)
        context = {
            "link": self.link,
            "token": self.token,
            "presets": [(p, label_of(p, None)) for p in presets],
            "form": extra.pop("form", None) or SignupForm(),
            **extra,
        }
        if not self.link.is_usable or not presets:
            context["error"] = _("access.join.link_invalid")
        return render(request, TEMPLATE, context, status=status)

    def _post(self, request):
        preset = request.POST.get("role", "")
        reason = request.POST.get("reason", "")
        if request.user.is_authenticated:
            try:
                join.use(self.link, request.user, preset, reason)
            except requests.RequestError as error:
                return self.render_page(request, status=409, error=str(error))
            return HttpResponseRedirect(reverse("access-my"), status=303)
        form = SignupForm(request.POST)
        if not form.is_valid():
            return self.render_page(request, status=400, form=form)
        try:
            with transaction.atomic():
                user = form.save()
                join.use(self.link, user, preset, reason)
        except requests.RequestError as error:
            return self.render_page(request, status=409, error=str(error))
        except IntegrityError:  # the same username, saved meanwhile by another
            form.add_error("username", _("access.join.username_taken"))
            return self.render_page(request, status=400, form=form)
        login(request, user, backend="notifications.auth_backends.NotificationsBackend")
        return HttpResponseRedirect(reverse("access-my"), status=303)
