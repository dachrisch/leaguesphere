"""Link a Django account to the official it signed in as on Moodle (R2-2, D16).

A referee who is also logged in to LeagueSphere with a Django account is
offered, right after the Moodle sign-in, to link that account to the official
the sign-in proved. The link (``Official.user``) needs both a Django login and a
Moodle sign-in in the same session, and the user's confirmation. It never
matches by username or name.

Refused for shared team accounts (``username == Team.name``, the accounts the
role seed (R2-4) gives team grants): a field device logged in as the team would
otherwise hand the referee's rights to everyone using it.

The confirm page only works right after a password sign-in on the Moodle login
form by a user who was already logged in to Django: that sign-in leaves a
one-shot marker (official and user) in the session, which the page requires and
consumes. A session restored from the remember-me cookie, or a Django login on a
device where someone else signed in to Moodle earlier, has no marker.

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
# One-shot proof that this user just signed in as this official (see above).
_OFFER = "officials_link_offer"

SHARED_TEAM_ACCOUNT = (
    "Ein gemeinsames Team-Konto kann nicht mit einem Official verknüpft werden."
)
ALREADY_LINKED = "Dieses Konto ist bereits mit einem Official verknüpft."
OFFICIAL_TAKEN = "Dieser Official ist bereits mit einem anderen Konto verknüpft."


def refusal(user, official: Official) -> str | None:
    """Why ``user`` may not be linked to ``official``, or ``None`` if it may."""
    # case-insensitive: the same on every collation (MySQL's *_ci, SQLite)
    if Team.objects.filter(name__iexact=user.username).exists():
        return SHARED_TEAM_ACCOUNT
    if Official.objects.filter(user_id=user.pk).exists():
        return ALREADY_LINKED
    if official.user_id is not None:
        return OFFICIAL_TAKEN
    return None


def _signed_in_pair(request, require_offer: bool):
    """The Django user and the Moodle official of this session, or ``None``.

    ``require_offer``: only if the session carries the marker of a sign-in by
    exactly this user as exactly this official (the confirm page).
    """
    if not settings.AUTHZ_OFFICIAL_LINK or not request.user.is_authenticated:
        return None
    official_id = moodle_official_id(request)
    if official_id is None:
        return None
    offer = {"official": official_id, "user": request.user.pk}
    if require_offer and request.session.get(_OFFER) != offer:
        return None
    official = Official.objects.filter(pk=official_id).first()
    return None if official is None else (request.user, official)


def offer_url(request) -> str | None:
    """Where the Moodle password sign-in goes instead of ``next`` to offer the
    link, or ``None`` when there is nothing to offer (flag off, no Django login,
    already linked, refused). Leaves the one-shot marker the confirm page needs.
    """
    pair = _signed_in_pair(request, require_offer=False)
    if pair is None or refusal(*pair) is not None:
        return None
    user, official = pair
    request.session[_OFFER] = {"official": official.pk, "user": user.pk}
    query = urlencode({"next": safe_next(request)})
    return f"{reverse(LINK_ACCOUNT_URL_NAME)}?{query}"


class LinkAccountView(View):
    """Confirm (or skip) linking the Django account to the signed-in official.

    Links only the signed-in user's own account to the official they just
    signed in as through Moodle; confirmed by POST with a one-shot marker;
    refused for team accounts. Ownership is checked in ``_signed_in_pair`` (the
    session's Moodle official and Django user, matching the offer marker) and
    in ``refusal``.
    """

    # R3-1 view check: changes only the signed-in user's own account link.
    self_service = True
    template_name = "officials/signup/link_account.html"

    def _pair_or_404(self, request):
        pair = _signed_in_pair(request, require_offer=True)
        if pair is None:
            raise Http404
        return pair

    def get(self, request, *args, **kwargs):
        user, official = self._pair_or_404(request)
        return self._render(request, user, official, refusal(user, official))

    def post(self, request, *args, **kwargs):
        user, official = self._pair_or_404(request)
        request.session.pop(_OFFER)  # one answer per sign-in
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
