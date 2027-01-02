"""Association history page at ``/association/<slug>/history/`` (#3556)."""

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext_lazy as _
from django.views import View

from core.authz.views import CanRequiredMixin
from gamedays.models import Association, AssociationHistoryEntry

ASSOCIATION_HISTORY_ACTION = "association.manage"
ASSOCIATION_HISTORY_PAGE_SIZE = 50

ASSOCIATION_HISTORY_FIELD_LABELS = {
    "name": _("teammanager.association_history.field_name"),
    "abbr": _("teammanager.association_history.field_abbr"),
    "slug": _("teammanager.association_history.field_slug"),
    "logo": _("teammanager.association_history.field_logo"),
    "homepage": _("teammanager.association_history.field_homepage"),
    "facebook": _("teammanager.association_history.field_facebook"),
    "instagram": _("teammanager.association_history.field_instagram"),
    "youtube": _("teammanager.association_history.field_youtube"),
    "parent": _("teammanager.association_history.field_parent"),
}


def _change_parts(change):
    if isinstance(change, dict) and ("old" in change or "new" in change):
        return change.get("old"), change.get("new")
    if isinstance(change, dict) and "name" in change:
        return "", f"{change['name']} (#{change['id']})"
    return "", change


def history_changes(entry):
    """The entry's ``changes`` as ``(label, old, new)`` rows."""
    return [
        (ASSOCIATION_HISTORY_FIELD_LABELS.get(name, name), *_change_parts(change))
        for name, change in (entry.changes or {}).items()
    ]


class AssociationHistoryView(LoginRequiredMixin, CanRequiredMixin, View):
    """``/association/<slug>/history/`` — paginated, query-flat audit trail."""

    template_name = "association_history.html"
    can_action = "association.manage"

    def get_can_object(self):
        if not hasattr(self, "_association"):
            self._association = get_object_or_404(
                Association.objects.exclude(abbr="OHNE"), slug=self.kwargs["slug"]
            )
        return self._association

    def legacy_check(self):
        return bool(self.request.user.is_staff)

    def get_can_league(self, league):
        return None

    def get(self, request, *args, **kwargs):
        association = self.get_can_object()
        entries = AssociationHistoryEntry.objects.filter(
            association=association
        ).select_related("actor", "association")
        paginator = Paginator(entries, ASSOCIATION_HISTORY_PAGE_SIZE)
        page_obj = paginator.get_page(request.GET.get("page"))
        page_entries = list(page_obj.object_list)
        for entry in page_entries:
            entry.changes_display = history_changes(entry)
        return render(
            request,
            self.template_name,
            {
                "association": association,
                "page_obj": page_obj,
                "entries": page_entries,
                "is_paginated": paginator.num_pages > 1,
            },
        )
