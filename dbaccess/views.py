"""The staff-only surface of the temporary-access flow.

Four actions, each of which writes an ``AccessEvent``: ask, decide, reveal,
revoke. Nothing here talks to MySQL - minting is the sidecar's job, and this app
has no privilege to create an account with.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import connection, transaction
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.generic import DetailView, ListView
from django.views.generic.edit import CreateView

from core.authz.views import CanRequiredMixin
from dbaccess.forms import AccessRequestForm
from dbaccess.models import AccessRequest, access_handle
from notifications.service import notify, resolve

APPROVE_PERMISSION = "dbaccess.approve_requests"


def can_approve(user) -> bool:
    return user.is_authenticated and (
        user.has_perm(APPROVE_PERMISSION) or user.is_superuser
    )


def _subject(access_request) -> str:
    return f"dbaccessrequest:{access_request.pk}"


def _tables_label(access_request) -> str:
    return ", ".join(access_request.tables()) or "-"


def approvers(*, exclude_id=None):
    """Active users who may approve: the permission, its groups, superusers."""
    users = (
        get_user_model()
        .objects.filter(is_active=True)
        .filter(
            Q(is_superuser=True)
            | Q(
                user_permissions__codename="approve_requests",
                user_permissions__content_type__app_label="dbaccess",
            )
            | Q(
                groups__permissions__codename="approve_requests",
                groups__permissions__content_type__app_label="dbaccess",
            )
        )
    )
    if exclude_id is not None:
        users = users.exclude(pk=exclude_id)
    return users.distinct()


def _notify_created(access_request, actor) -> None:
    notify(
        "dbaccess.request_created",
        users=approvers(exclude_id=actor.pk),
        params={
            "requester": actor.username,
            "tables": _tables_label(access_request),
        },
        url=reverse("dbaccess-detail", kwargs={"pk": access_request.pk}),
        subject=_subject(access_request),
        actor=actor,
    )


def _notify_decided(access_request, actor, approved: bool) -> None:
    resolve(_subject(access_request))
    if access_request.requester_id == actor.pk:
        return
    notify(
        "dbaccess.request_approved" if approved else "dbaccess.request_rejected",
        users=[access_request.requester],
        params={"tables": _tables_label(access_request)},
        url=reverse("dbaccess-detail", kwargs={"pk": access_request.pk}),
        actor=actor,
    )


def _ip(request) -> str | None:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (forwarded.split(",")[0].strip() or request.META.get("REMOTE_ADDR")) or None


def _privileges_detail(access_request) -> str:
    """The privilege set as it goes into the audit trail.

    Shared by the `requested` and the `approve`/`self-approved` events so a
    later reader can tell what a signature actually covered - a second person
    approving DELETE is a different decision from approving an UPDATE.
    """
    return f"privileges: {access_request.privilege_summary}"


def _forbidden(request, title: str, detail: str, access_request=None):
    """A refusal that still looks like the app.

    The status stays 403 - this is a real refusal, not a redirect - but a bare
    ``HttpResponseForbidden`` dropped the person on a page with no header, no
    way back and no explanation.
    """
    return render(
        request,
        "dbaccess/forbidden.html",
        {"title": title, "detail": detail, "access_request": access_request},
        status=403,
    )


class StaffRequiredMixin(CanRequiredMixin, LoginRequiredMixin):
    """Database access is ``dbaccess.request``, a system admin's (R3-9),
    decided through the platform ``misc`` switch; while it is off, staff
    only, with today's login redirect and 403 page."""

    login_url = "login"
    can_action = "dbaccess.request"

    def legacy_check(self):
        return self.request.user.is_staff


class RequestListView(StaffRequiredMixin, ListView):
    template_name = "dbaccess/request_list.html"
    context_object_name = "requests"

    def get_queryset(self):
        # Approvers see the queue; everybody sees their own history.
        if can_approve(self.request.user):
            return AccessRequest.objects.all()[:100]
        return AccessRequest.objects.filter(requester=self.request.user)[:100]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["pending"] = AccessRequest.objects.pending()
        context["can_approve"] = can_approve(self.request.user)
        return context


class RequestCreateView(StaffRequiredMixin, CreateView):
    model = AccessRequest
    form_class = AccessRequestForm
    template_name = "dbaccess/request_form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["handle"] = access_handle(self.request.user.username)
        return context

    def form_valid(self, form):
        handle = access_handle(self.request.user.username)
        if not handle:
            form.add_error(
                None,
                _("dbaccess.views.login_has_no_handle"),
            )
            return self.form_invalid(form)

        with transaction.atomic():
            request_obj = form.save(commit=False)
            request_obj.person = handle
            request_obj.requester = self.request.user
            request_obj.state = AccessRequest.State.REQUESTED
            request_obj.save()
            request_obj.log(
                self.request.user.username,
                "requested",
                detail=(
                    f"tables: {request_obj.tables_csv}; ttl: {request_obj.ttl_hours}h; "
                    f"{_privileges_detail(request_obj)}"
                ),
                from_ip=_ip(self.request),
            )
            _notify_created(request_obj, self.request.user)
        messages.success(self.request, _("dbaccess.views.request_submitted"))
        return redirect("dbaccess-detail", pk=request_obj.pk)


class RequestDetailView(StaffRequiredMixin, DetailView):
    model = AccessRequest
    template_name = "dbaccess/request_detail.html"
    context_object_name = "access_request"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        is_mine = self.object.requester_id == self.request.user.id
        may_approve = can_approve(self.request.user)
        # Whoever may approve may approve their own request too; the price is a
        # reason and a row that names no approver (see DecideView).
        context["can_approve"] = may_approve and self.object.approver_id is None
        context["is_mine"] = is_mine
        context["is_self_approval"] = (
            is_mine and may_approve and self.object.approver_id is None
        )
        # `approver IS NULL` alone is not enough: a rejection names no approver
        # either when the requester decided. The event is the record.
        context["self_approved"] = self.object.approver_id is None and (
            self.object.events.filter(action="self-approved").exists()
        )
        may_reveal = self.object.can_be_revealed_by(self.request.user)
        context["may_reveal"] = may_reveal
        # Ending a session is not reading it: the approver and anyone with the
        # approver permission may stop it, they just cannot see the password.
        context["may_revoke"] = (may_reveal or may_approve) and self.object.state in (
            AccessRequest.State.ACTIVE,
            AccessRequest.State.APPROVED,
        )
        context["events"] = self.object.events.all()[:25]
        return context


class DecideView(StaffRequiredMixin, DetailView):
    """Approve or reject. POST only; a self-approval needs a reason."""

    model = AccessRequest
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        decision = request.POST.get("decision")
        reason = (request.POST.get("reason") or "").strip()

        if not can_approve(request.user):
            access_request = get_object_or_404(AccessRequest, pk=kwargs["pk"])
            return _forbidden(
                request,
                _("dbaccess.forbidden.title"),
                _("dbaccess.forbidden.detail"),
                access_request=access_request,
            )
        with transaction.atomic():
            access_request = get_object_or_404(
                AccessRequest.objects.select_for_update(), pk=kwargs["pk"]
            )
            if access_request.state != AccessRequest.State.REQUESTED:
                messages.error(request, _("dbaccess.views.only_requested_decidable"))
                return redirect("dbaccess-detail", pk=access_request.pk)

            is_mine = access_request.requester_id == request.user.id
            approving = decision == "approve"

            # Self-approval is allowed for whoever may approve, but it is the only
            # remaining brake on this flow: without a written reason there is no
            # record of why a production credential needed no second person.
            if is_mine and approving and not reason:
                messages.error(
                    request,
                    _("dbaccess.views.self_approval_reason_required"),
                )
                return redirect("dbaccess-detail", pk=access_request.pk)

            access_request.state = (
                AccessRequest.State.APPROVED
                if approving
                else AccessRequest.State.REJECTED
            )
            # Never write the requester into `approver`: the database constraint
            # forbids it, and an empty approver is exactly what marks a
            # self-approval.
            if not is_mine:
                access_request.approver = request.user
            access_request.save(update_fields=["state", "approver", "updated_at"])
            detail = reason[:500]
            if approving:
                detail = (
                    f"{_privileges_detail(access_request)}; {detail}"
                    if detail
                    else (_privileges_detail(access_request))
                )
            access_request.log(
                request.user.username,
                "self-approved" if (approving and is_mine) else (decision or "unknown"),
                detail=detail,
                from_ip=_ip(request),
            )
            _notify_decided(access_request, request.user, approving)
        return redirect("dbaccess-detail", pk=access_request.pk)


class RevealView(StaffRequiredMixin, DetailView):
    model = AccessRequest
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        access_request = get_object_or_404(AccessRequest, pk=kwargs["pk"])
        if not access_request.can_be_revealed_by(request.user):
            return HttpResponseForbidden()
        if access_request.state not in AccessRequest.LIVE_STATES:
            messages.error(request, _("dbaccess.views.no_live_credential"))
            return redirect("dbaccess-detail", pk=access_request.pk)

        password = access_request.reveal()
        access_request.log(request.user.username, "revealed", from_ip=_ip(request))
        return render(
            request,
            "dbaccess/request_reveal.html",
            {
                "access_request": access_request,
                "password": password,
                "db_name": connection.settings_dict["NAME"],
                "tunnel": {
                    "host": settings.DBACCESS_TUNNEL_HOST,
                    "user": settings.DBACCESS_TUNNEL_USER,
                    "port": settings.DBACCESS_TUNNEL_PORT,
                    "ssh_port": settings.DBACCESS_TUNNEL_SSH_PORT,
                    "key_item": settings.DBACCESS_TUNNEL_KEY_ITEM,
                },
            },
        )


class RevokeView(StaffRequiredMixin, DetailView):
    model = AccessRequest
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        access_request = get_object_or_404(AccessRequest, pk=kwargs["pk"])
        if not (
            access_request.can_be_revealed_by(request.user) or can_approve(request.user)
        ):
            return HttpResponseForbidden()
        if access_request.state in (
            AccessRequest.State.ACTIVE,
            AccessRequest.State.APPROVED,
        ):
            access_request.state = AccessRequest.State.REVOKE_REQUESTED
            access_request.save(update_fields=["state", "updated_at"])
            access_request.log(
                request.user.username, "revoke_requested", from_ip=_ip(request)
            )
        return redirect("dbaccess-detail", pk=access_request.pk)


def index(request):
    """Small landing redirect so /dbaccess/ is never a 404."""
    if not request.user.is_authenticated:
        return redirect("login")
    return redirect("dbaccess-list")
