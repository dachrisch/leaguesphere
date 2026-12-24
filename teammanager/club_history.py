"""Club data history page (#3252, #3264).

The append-only ``ClubHistoryEntry`` rows of one club, rendered for staff, the
club's Liga-Admin and the club's Vereinsmanager. The public club profile never
exposes the history or actor names; it only links here for people who may
read it.

``CLUB_HISTORY_ACTION`` is the catalogue action the page is decided on:
``club.manage``. A staff user is the legacy rule while the rollout area is
off; a Liga-Admin holds ``club.manage`` at league scope and a Vereinsmanager
holds it at club scope.
"""

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext_lazy as _
from django.views import View

from core.authz import decide
from core.authz.views import CanRequiredMixin, actor_for
from gamedays.models import Club, ClubHistoryEntry

CLUB_HISTORY_ACTION = "club.manage"
CLUB_HISTORY_PAGE_SIZE = 50

CLUB_HISTORY_FIELD_LABELS = {
    "name": _("teammanager.club_history.field_name"),
    "display_name": _("teammanager.club_history.field_display_name"),
    "slug": _("teammanager.club_history.field_slug"),
    "logo": _("teammanager.club_history.field_logo"),
    "homepage": _("teammanager.club_history.field_homepage"),
    "email": _("teammanager.club_history.field_email"),
    "facebook": _("teammanager.club_history.field_facebook"),
    "instagram": _("teammanager.club_history.field_instagram"),
    "youtube": _("teammanager.club_history.field_youtube"),
    "street": _("teammanager.club_history.field_street"),
    "postal_code": _("teammanager.club_history.field_postal_code"),
    "city": _("teammanager.club_history.field_city"),
    "country": _("teammanager.club_history.field_country"),
    "venue_name": _("teammanager.club_history.field_venue_name"),
    "venue_street": _("teammanager.club_history.field_venue_street"),
    "venue_postal_code": _("teammanager.club_history.field_venue_postal_code"),
    "venue_city": _("teammanager.club_history.field_venue_city"),
    "venue_country": _("teammanager.club_history.field_venue_country"),
    "venue_latitude": _("teammanager.club_history.field_venue_latitude"),
    "venue_longitude": _("teammanager.club_history.field_venue_longitude"),
    "venue_coordinate_override": _(
        "teammanager.club_history.field_venue_coordinate_override"
    ),
    "association": _("teammanager.club_history.field_association"),
    "referee": _("teammanager.club_history.field_referee"),
    "team": _("teammanager.club_history.field_team"),
    "category": _("teammanager.club_history.field_category"),
    "description": _("teammanager.club_history.field_description"),
    "short_name": _("teammanager.club_history.field_short_name"),
    "effective_date": _("teammanager.club_history.field_effective_date"),
    "reason": _("teammanager.club_history.field_reason"),
}


def can_view_club_history(request, club=None) -> bool:
    """May this request read a club's history? (#3252, #3264)

    Anonymous users never read it (actor names are personal data). Staff stay
    the legacy rule while the gate area is off; with it on, ``club.manage``
    decides on the club object with no explicit league, so a club manager's
    active-league selection cannot refuse their own club. A Liga-Admin whose
    league contains one of the club's teams passes, another club's manager
    does not.
    """
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    actor, _league = actor_for(request)
    return decide(
        actor,
        CLUB_HISTORY_ACTION,
        club,
        None,
        legacy=lambda: bool(user.is_staff),
    )


def _change_parts(change):
    """``(old, new)`` of one change payload: field diff, subject or scalar."""
    if isinstance(change, dict) and ("old" in change or "new" in change):
        return change.get("old"), change.get("new")
    if isinstance(change, dict) and "name" in change:
        # A workflow event's subject (e.g. the reassigned referee: id + name),
        # not a field that appeared from nowhere.
        return "", f"{change['name']} (#{change['id']})"
    return "", change


def history_changes(entry):
    """The entry's ``changes`` as ``(label, old, new)`` rows.

    A field change is ``{"old": ..., "new": ...}``; a subject is
    ``{"id": ..., "name": ...}``; a workflow event may carry a plain value,
    shown as the new value with an empty old one. Unknown field names fall
    back to the raw field name, like the roster history.
    """
    return [
        (CLUB_HISTORY_FIELD_LABELS.get(name, name), *_change_parts(change))
        for name, change in (entry.changes or {}).items()
    ]


class ClubHistoryView(LoginRequiredMixin, CanRequiredMixin, View):
    """``/club/<slug>/history/`` — paginated, query-flat club audit trail."""

    template_name = "club_history.html"
    can_action = (
        "club.manage"  # CLUB_HISTORY_ACTION (declared literally for the view check)
    )

    def get_can_object(self):
        if not hasattr(self, "_club"):
            self._club = get_object_or_404(Club, slug=self.kwargs["slug"])
        return self._club

    def legacy_check(self):
        return bool(self.request.user.is_staff)

    def get_can_league(self, league):
        return None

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
