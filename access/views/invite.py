"""Accepting an invitation (R4-2; R7, R40, R66, D20).

``/access/invite/#<token>`` shows the invited role. The token travels in the
link's fragment, which browsers never send, so no access log, proxy or
``Referer`` holds it: the page's script reads it (and keeps it in the tab's
``sessionStorage`` across a detour through the login page), removes it from
the address bar and posts it; every later step posts it again in the form. A signed-out visitor
creates a new account with their own password (and the invited e-mail
address), or logs in to an existing account and comes back; a signed-in user
accepts as themselves. Either way ``access.service.invitations.accept`` makes
the grant, with the inviter as grantor, so R66 is checked again.

An existing account is linked only after its owner logged in as it; the page
never sets or resets a password on one (a new account's username must be free).

The page exists only where the invitation's league has the ``people`` area
*on*. No invitation can be made before (the role pages refuse everyone while
the area is *off* or in *shadow*), and a link from a league that was set back
is a 404 until the area is *on* again.
"""

from django import forms
from django.contrib.auth import get_user_model, login
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views import View

from access.models import Invitation
from access.service import invitations, roles
from access.service.rollout import modes_for
from core.authz import ON, mode_for
from core.authz.views import actor_for

TEMPLATE = "access/invite_accept.html"
OPEN_TEMPLATE = "access/invite_open.html"


class SignupForm(UserCreationForm):
    """A new account: username and the person's own password."""

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username", "first_name", "last_name")

    first_name = forms.CharField(
        label=_("access.signup.first_name"), max_length=150, required=False
    )
    last_name = forms.CharField(
        label=_("access.signup.last_name"), max_length=150, required=False
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The join/invite pages style their own fields; the Django widgets
        # come bare (UI review #3146). One class for every text input.
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


class AcceptInvitationView(View):
    """Accept an invitation: the visitor's own new account or the signed-in one.

    Self-service (R3-1's check): it changes only the acceptor's own account
    and roles. The right granted is the inviter's to give: ``accept()`` checks
    the token (open, used once), that the acceptor is not the inviter and has
    the invited e-mail address, and R66 for the inviter, in ``post()``.
    """

    self_service = True
    http_method_names = ["get", "post"]

    def get(self, request):
        """The shell: the token is in the link's fragment, which no request
        carries; the page's script posts it (``step=open``). A 404 until some
        league's ``people`` area is *on*, like an unknown invitation."""
        actor, _unused = actor_for(request)
        if not any(
            area == "people" and mode == ON
            for (_key, area), mode in modes_for(actor).items()
        ):
            raise Http404("unknown invitation")
        return render(request, OPEN_TEMPLATE)

    def post(self, request):
        self.invitation = Invitation.objects.by_token(request.POST.get("token", ""))
        if self.invitation is None:
            raise Http404("unknown invitation")
        actor, _unused = actor_for(request)
        if (
            mode_for(actor, "people.manage", self.invitation.scope, None) != ON
        ):  # area people off or in shadow: invitations do not exist yet
            raise Http404("unknown invitation")
        if request.POST.get("step") == "open":
            return self.show(request)
        return self.accept(request)

    def context(self, **extra):
        inv = self.invitation
        return {
            "invitation": inv,
            "token": self.request.POST.get("token", ""),
            "role_label": roles.label_of(inv.preset, inv.action),
            "scope_name": inv.scope.name,
            **extra,
        }

    def refused(self, request, error):
        return render(request, TEMPLATE, self.context(error=str(error)), status=409)

    def show(self, request):
        error = None
        if not self.invitation.is_open:
            error = invitations.EXPIRED
        elif request.user.is_authenticated:
            try:
                invitations.check_acceptable(self.invitation, request.user)
            except invitations.InvitationError as exc:
                error = str(exc)
        elif invitations.address_taken(self.invitation.email):
            error = invitations.LOG_IN
        return render(request, TEMPLATE, self.context(error=error, form=SignupForm()))

    def accept(self, request):
        if request.user.is_authenticated:
            try:
                invitations.accept(self.invitation, request.user)
            except invitations.InvitationError as error:
                return self.refused(request, error)
            return HttpResponseRedirect(reverse("home"), status=303)
        if not self.invitation.is_open:
            return self.refused(request, invitations.EXPIRED)
        if invitations.address_taken(self.invitation.email):
            # one account per address: its owner logs in and accepts as it
            return self.refused(request, invitations.LOG_IN)
        form = SignupForm(request.POST)
        if not form.is_valid():
            return render(request, TEMPLATE, self.context(form=form), status=400)
        try:
            with transaction.atomic():
                user = form.save(commit=False)
                user.email = self.invitation.email
                user.save()
                invitations.accept(self.invitation, user)
        except invitations.InvitationError as error:
            return self.refused(request, error)
        login(request, user, backend="notifications.auth_backends.NotificationsBackend")
        return HttpResponseRedirect(reverse("home"), status=303)
