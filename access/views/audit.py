"""The audit view for league admins (R4-5; R47, D24, D5).

``/access/people/league/<id>/audit/`` lists, newest first, what happened in
the league: grant changes and team join link events (``RoleAudit``, the
league's scope and its current teams'), the writes a ``SYSTEM_ADMIN`` made there
(``AuditEvent``, D5) and the kernel's refusals (``DenialAudit``, sampled).
The last ``LIMIT`` rows of each, ids and names only.

Decided on ``people.manage`` over the league, like the role pages: nobody
reads it while the league's ``people`` area is *off* or in *shadow*.
Retention is ``purge_audit``'s (12 months, denials 90 days).
"""

from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.generic import TemplateView

from access import actions as catalogue
from access.models import AuditEvent, DenialAudit, RoleAudit
from access.service import roles
from core.authz.views import CanRequiredMixin
from gamedays.models import League

LIMIT = 200


def _scope_keys(league: League, teams) -> list:
    """``league:<id>``, ``team:<id>`` and ``club:<id>`` of the teams the league
    staffs now (``roles.teams_of``): a team that moved on is another league's,
    so its later rows are not this league's to read."""
    club_ids = {t.club_id for t in teams if t.club_id}
    return (
        [f"league:{league.pk}"]
        + sorted(f"team:{t.pk}" for t in teams)
        + sorted(f"club:{pk}" for pk in club_ids)
    )


def _scope_names(league: League, teams) -> dict:
    """The readable name behind each scope key the page can show (UI #3146)."""
    names = {f"league:{league.pk}": league.name}
    names.update({f"team:{t.pk}": t.name for t in teams})
    names.update({f"club:{t.club_id}": t.club.name for t in teams if t.club_id})
    return names


def _actor(row) -> str:
    """The actor's name, also for a row whose user is gone (UI #3146)."""
    if row.actor is not None:
        return row.actor.username
    label = getattr(row, "actor_label", "") or ""
    kind, _unused, value = label.partition(":")
    if kind == "user" and value:
        return _("access.audit.deleted_user") % {"id": value}
    if kind == "official" and value:
        return _("access.audit.official") % {"id": value}
    return label or "System"


def _label(key: str) -> str:
    if key in catalogue.PRESETS:
        return catalogue.label_for(catalogue.PRESETS[key])
    action = catalogue.ACTIONS.get(key)
    return catalogue.label_for(action) if action else key


class LeagueAuditView(CanRequiredMixin, TemplateView):
    """The league's grant changes, system-admin writes and refusals (R47)."""

    can_action = "people.manage"
    template_name = "access/audit.html"

    def legacy_check(self) -> bool:
        return False  # no in-app audit view before the area is on (D33)

    def get_can_object(self):
        # the mixin calls this once, before the view
        self.league = get_object_or_404(League, pk=self.kwargs["pk"])
        return self.league

    def get_can_league(self, league):
        # the league itself decides; another active league in the session must
        # not narrow the league audit page
        return None

    def get_context_data(self, **kwargs):
        teams = roles.teams_of(self.league)
        keys = _scope_keys(self.league, teams)
        names = _scope_names(self.league, teams)
        changes = list(
            RoleAudit.objects.filter(scope_key__in=keys).select_related(
                "actor", "subject"
            )[:LIMIT]
        )
        writes = list(
            AuditEvent.objects.filter(scope_key=keys[0]).select_related("actor")[:LIMIT]
        )
        denials = list(
            DenialAudit.objects.filter(scope_key__in=keys).select_related("actor")[
                :LIMIT
            ]
        )
        for row in changes:
            row.scope_label = names.get(row.scope_key, row.scope_key)
            row.actor_display = _actor(row)
        for row in writes:
            row.actor_display = _actor(row)
            row.action_label = _label(row.action)
        for row in denials:
            row.actor_display = _actor(row)
        return super().get_context_data(
            league=self.league,
            changes=[(row, _label(row.preset_or_action)) for row in changes],
            writes=writes,
            denials=[(row, _label(row.action)) for row in denials],
            back_url=roles_url(self.league),
            **kwargs,
        )


def roles_url(league: League) -> str:
    return reverse("access-roles-league", kwargs={"pk": league.pk})
