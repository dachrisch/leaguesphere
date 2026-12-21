"""Club data history page (#3252).

The append-only ``ClubHistoryEntry`` rows of one club, rendered for staff and
Liga-Admins. The public club profile never exposes the history or actor names;
it only links here for people who may read it.

``CLUB_HISTORY_ACTION`` is the existing catalogue action the page is decided
on: a staff user is the legacy rule and a Liga-Admin holds ``team.manage`` at
league scope. #3264 introduces the club-scoped Vereinsmanager role and its
action: this module's access helper and ``can_action`` are the single seam to
swap then.
"""

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext_lazy as _
from django.views import View

from core.authz import decide
from core.authz.views import CanRequiredMixin, actor_for
from gamedays.models import Club, ClubHistoryEntry

CLUB_HISTORY_ACTION = "team.manage"
CLUB_HISTORY_PAGE_SIZE = 50

CLUB_HISTORY_FIELD_LABELS = {
    "name": _("teammanager.club_history.field_name"),
    "slug": _("teammanager.club_history.field_slug"),
    "logo": _("teammanager.club_history.field_logo"),
    "homepage": _("teammanager.club_history.field_homepage"),
    "street": _("teammanager.club_history.field_street"),
    "postal_code": _("teammanager.club_history.field_postal_code"),
    "city": _("teammanager.club_history.field_city"),
    "country": _("teammanager.club_history.field_country"),
    "venue_name": _("teammanager.club_history.field_venue_name"),
    "venue_street": _("teammanager.club_history.field_venue_street"),
    "venue_postal_code": _("teammanager.club_history.field_venue_postal_code"),
    "venue_city": _("teammanager.club_history.field_venue_city"),
    "venue_country": _("teammanager.club_history.field_venue_country"),
    "association": _("teammanager.club_history.field_association"),
    "referee": _("teammanager.club_history.field_referee"),
    "team": _("teammanager.club_history.field_team"),
    "category": _("teammanager.club_history.field_category"),
}


def can_view_club_history(request, club=None) -> bool:
    """May this request read a club's history? (#3252, #3264 seam)

    Anonymous users never read it (actor names are personal data). Staff stay
    the legacy rule while the RBAC area is off; with it on, the existing
    ``team.manage`` grant decides, so a Liga-Admin whose league contains one of
    the club's teams passes. #3264 replaces the action with the club-scoped
    Vereinsmanager decision here.
    """
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    actor, league = actor_for(request)
    return decide(
        actor,
        CLUB_HISTORY_ACTION,
        club,
        league,
        legacy=lambda: bool(user.is_staff),
    )


def history_changes(entry):
    """The entry's ``changes`` as ``(label, old, new)`` rows.

    A field change is ``{"old": ..., "new": ...}``; a workflow event may carry
    a plain value, shown as the new value with an empty old one. Unknown field
    names fall back to the raw field name, like the roster history.
    """
    return [
        (
            CLUB_HISTORY_FIELD_LABELS.get(name, name),
            change.get("old") if isinstance(change, dict) else "",
            change.get("new") if isinstance(change, dict) else change,
        )
        for name, change in (entry.changes or {}).items()
    ]


class ClubHistoryView(LoginRequiredMixin, CanRequiredMixin, View):
    """``/club/<slug>/history/`` — paginated, query-flat club audit trail."""

    template_name = "club_history.html"
    can_action = "team.manage"

    def get_can_object(self):
        if not hasattr(self, "_club"):
            self._club = get_object_or_404(Club, slug=self.kwargs["slug"])
        return self._club

    def legacy_check(self):
        return bool(self.request.user.is_staff)

    def get(self, request, *args, **kwargs):
        club = self.get_can_object()
        entries = ClubHistoryEntry.objects.filter(club=club).select_related(
            "actor", "club"
        )
        paginator = Paginator(entries, CLUB_HISTORY_PAGE_SIZE)
        page_obj = paginator.get_page(request.GET.get("page"))
        page_entries = list(page_obj.object_list)
        for entry in page_entries:
            entry.changes_display = history_changes(entry)
        return render(
            request,
            self.template_name,
            {
                "club": club,
                "page_obj": page_obj,
                "entries": page_entries,
                "is_paginated": paginator.num_pages > 1,
            },
        )
