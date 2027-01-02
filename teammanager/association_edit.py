"""Association profile edit at ``/association/<slug>/edit/`` (#3556)."""

from django import forms
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext as _t
from django.views import View

from core.authz import can, decide
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import CanRequiredMixin, actor_for
from gamedays.models import Association
from gamedays.service.association_history_service import AssociationHistoryService
from gamedays.validators import validate_club_homepage

ASSOCIATION_FORM_FIELDS = (
    "name",
    "abbr",
    "slug",
    "logo",
    "homepage",
    "facebook",
    "instagram",
    "youtube",
    "parent",
)
_ASSOCIATION_FIELD_LABELS = {
    "name": _("teammanager.association_edit.field_name"),
    "abbr": _("teammanager.association_edit.field_abbr"),
    "slug": _("teammanager.association_edit.field_slug"),
    "logo": _("teammanager.association_edit.field_logo"),
    "homepage": _("teammanager.association_edit.field_homepage"),
    "facebook": _("teammanager.association_edit.field_facebook"),
    "instagram": _("teammanager.association_edit.field_instagram"),
    "youtube": _("teammanager.association_edit.field_youtube"),
    "parent": _("teammanager.association_edit.field_parent"),
}
SNAPSHOT_FIELDS = (
    "name",
    "abbr",
    "slug",
    "homepage",
    "facebook",
    "instagram",
    "youtube",
)


class AssociationForm(forms.ModelForm):
    """Edit an association profile; URL fields keep the http/https validation."""

    class Meta:
        model = Association
        fields = ASSOCIATION_FORM_FIELDS
        labels = _ASSOCIATION_FIELD_LABELS

    def __init__(self, *args, user=None, sysadmin=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        if sysadmin is None:
            sysadmin = bool(getattr(user, "is_superuser", False))
        self.sysadmin = bool(sysadmin)
        if not self.sysadmin:
            self.fields.pop("parent", None)
        elif self.instance.pk:
            self.fields["parent"].queryset = Association.objects.exclude(
                pk=self.instance.pk
            )

    def clean_homepage(self):
        value = (self.cleaned_data.get("homepage") or "").strip()
        validate_club_homepage(value)
        return value

    def clean_abbr(self):
        return (self.cleaned_data.get("abbr") or "").strip()

    def clean_slug(self):
        return (self.cleaned_data.get("slug") or "").strip()


def association_snapshot(association) -> dict:
    values = {field: getattr(association, field) or "" for field in SNAPSHOT_FIELDS}
    values["logo"] = association.logo.name if association.logo else ""
    values["parent"] = association.parent.abbr if association.parent_id else ""
    return values


def association_changes(before: dict, after: dict) -> dict:
    return {
        field: {"old": before[field], "new": after[field]}
        for field in (
            "name",
            "abbr",
            "slug",
            "logo",
            "homepage",
            "facebook",
            "instagram",
            "youtube",
            "parent",
        )
        if before[field] != after[field]
    }


def _is_sysadmin(request) -> bool:
    user = request.user
    if getattr(user, "is_superuser", False):
        return True
    if not getattr(user, "is_authenticated", False):
        return False
    actor, _league = actor_for(request)
    return bool(can(actor, "platform.configure"))


class AssociationEditView(LoginRequiredMixin, CanRequiredMixin, View):
    """Server-rendered association profile edit at ``/association/<slug>/edit/``."""

    template_name = "association_edit.html"
    can_action = "association.manage"

    def get_can_object(self):
        if not hasattr(self, "_association"):
            self._association = get_object_or_404(
                Association.objects.select_related("parent").exclude(abbr="OHNE"),
                slug=self.kwargs["slug"],
            )
        return self._association

    def legacy_check(self):
        return bool(self.request.user.is_staff)

    def get_can_league(self, league):
        return None

    def _allowed(self, association) -> bool:
        actor, _league = actor_for(self.request)
        return decide(
            actor,
            self.can_action,
            association,
            None,
            legacy=lambda: bool(self.request.user.is_staff),
        )

    def _context(self, association, form):
        return {"association": association, "form": form}

    def get(self, request, *args, **kwargs):
        association = self.get_can_object()
        form = AssociationForm(
            instance=association,
            user=request.user,
            sysadmin=_is_sysadmin(request),
        )
        return render(request, self.template_name, self._context(association, form))

    def post(self, request, *args, **kwargs):
        association = self.get_can_object()
        if not self._allowed(association):
            raise PermissionDenied(REFUSED_DETAIL)
        sysadmin = _is_sysadmin(request)
        if not sysadmin and "parent" in request.POST:
            current = (
                "" if association.parent_id is None else str(association.parent_id)
            )
            if (request.POST.get("parent") or "").strip() != current:
                raise PermissionDenied(REFUSED_DETAIL)
        before = association_snapshot(association)
        form = AssociationForm(
            request.POST,
            request.FILES,
            instance=association,
            user=request.user,
            sysadmin=sysadmin,
        )
        if form.is_valid():
            with transaction.atomic():
                saved = form.save()
                changes = association_changes(before, association_snapshot(saved))
                action = "parent_changed" if "parent" in changes else "updated"
                AssociationHistoryService.record(
                    actor=request.user,
                    action=action,
                    association=saved,
                    changes=changes,
                    note=_t("teammanager.association_edit.audit_note"),
                )
            messages.success(request, _t("teammanager.association_edit.saved"))
            return redirect("association-detail", slug=saved.slug)
        return render(request, self.template_name, self._context(association, form))
