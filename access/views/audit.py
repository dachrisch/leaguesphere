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
from django.views.generic import TemplateView

from access import actions as catalogue
from access.models import AuditEvent, DenialAudit, RoleAudit
from access.service import roles
from core.authz.views import CanRequiredMixin
from gamedays.models import League

LIMIT = 200


def _scope_keys(league: League):
    """``league:<id>`` and ``team:<id>`` of the teams the league staffs now
    (``roles.teams_of``): a team that moved on is another league's, so its
    later rows are not this league's to read."""
    teams = roles.teams_of(league)
    return [f"league:{league.pk}"] + sorted(f"team:{t.pk}" for t in teams)


def _label(key: str) -> str:
    if key in catalogue.PRESETS:
        return catalogue.PRESETS[key].label_de
    action = catalogue.ACTIONS.get(key)
    return action.label_de if action else key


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

    def get_context_data(self, **kwargs):
        keys = _scope_keys(self.league)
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
