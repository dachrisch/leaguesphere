"""Link a Django account to the official it signed in as on Moodle (R2-2, D16).

A referee who is also logged in to LeagueSphere with a Django account is
offered, right after the Moodle sign-in, to link that account to the official
the sign-in proved. The link (``Official.user``) needs both a Django login and a
Moodle sign-in in the same session, and the user's confirmation. It never
matches by username or name.

Refused for shared team accounts (``username == Team.name``, the accounts the
role seed (R2-4) gives team grants): a field device logged in as the team would
otherwise hand the referee's rights to everyone using it.

The whole flow is behind ``settings.AUTHZ_OFFICIAL_LINK`` (removed in R7-2):
with the flag off the sign-in behaves as before and the confirm page is 404.
"""

from urllib.parse import urlencode

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View

from gamedays.models import Team
from officials.identity import moodle_official_id
from officials.models import Official
from officials.selfservice.navigation import safe_next

LINK_ACCOUNT_URL_NAME = "view-officials-link-account"

SHARED_TEAM_ACCOUNT = (
    "Ein gemeinsames Team-Konto kann nicht mit einem Official verknüpft werden."
)
ALREADY_LINKED = "Dieses Konto ist bereits mit einem Official verknüpft."
OFFICIAL_TAKEN = "Dieser Official ist bereits mit einem anderen Konto verknüpft."


def refusal(user, official: Official) -> str | None:
    """Why ``user`` may not be linked to ``official``, or ``None`` if it may."""
    if Team.objects.filter(name=user.username).exists():
        return SHARED_TEAM_ACCOUNT
    if Official.objects.filter(user_id=user.pk).exists():
        return ALREADY_LINKED
    if official.user_id is not None:
        return OFFICIAL_TAKEN
    return None


def _signed_in_pair(request):
    """The Django user and the Moodle official of this session, or ``None``."""
    if not settings.AUTHZ_OFFICIAL_LINK or not request.user.is_authenticated:
        return None
    official_id = moodle_official_id(request)
    if official_id is None:
        return None
    official = Official.objects.filter(pk=official_id).first()
    return None if official is None else (request.user, official)


def offer_url(request) -> str | None:
    """Where the Moodle sign-in goes instead of ``next`` to offer the link, or
    ``None`` when there is nothing to offer (flag off, no Django login, already
    linked, refused)."""
    pair = _signed_in_pair(request)
    if pair is None or refusal(*pair) is not None:
        return None
    query = urlencode({"next": safe_next(request)})
    return f"{reverse(LINK_ACCOUNT_URL_NAME)}?{query}"


class LinkAccountView(View):
    """Confirm (or skip) linking the Django account to the signed-in official."""

    template_name = "officials/signup/link_account.html"

    def _pair_or_404(self, request):
        pair = _signed_in_pair(request)
        if pair is None:
            raise Http404
        return pair

    def get(self, request, *args, **kwargs):
        user, official = self._pair_or_404(request)
        return self._render(request, user, official, refusal(user, official))

    def post(self, request, *args, **kwargs):
        user, official = self._pair_or_404(request)
        if "confirm" not in request.POST:
            return redirect(safe_next(request))
        reason = refusal(user, official)
        if reason is None:
            reason = self._link(user, official)
        if reason is not None:
            return self._render(request, user, official, reason)
        return redirect(safe_next(request))

    @staticmethod
    def _link(user, official: Official) -> str | None:
        """Set ``Official.user`` unless another request took either side first."""
        try:
            with transaction.atomic():
                linked = Official.objects.filter(
                    pk=official.pk, user__isnull=True
                ).update(user=user)
        except IntegrityError:  # the user was linked meanwhile (one-to-one)
            return ALREADY_LINKED
        return None if linked else OFFICIAL_TAKEN

    def _render(self, request, user, official, reason):
        return render(
            request,
            self.template_name,
            {
                "official": official,
                "username": user.username,
                "refusal": reason,
                "next": safe_next(request),
            },
        )
