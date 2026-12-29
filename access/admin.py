"""Read-only admin for grants and the role audit.

Grants change only through ``Grant.objects.grant()``/``revoke()`` (which audit
and, from R1-3, apply the delegation rule). Visible to superusers today;
``SYSTEM_ADMIN`` once R4-6 gates the admin.
"""

from django.contrib import admin, messages
from django.utils.functional import lazy
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext

from access.models import (
    Grant,
    ImpersonationAudit,
    LeagueRollout,
    RoleAudit,
    RolloutAudit,
)
from access.service.rollout import RolloutError, apply_rollout
from core.authz import MODES


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_superuser

    def has_module_permission(self, request):
        return self.has_view_permission(request)


@admin.register(Grant)
class GrantAdmin(ReadOnlyAdmin):
    list_display = ("user", "preset", "action", "scope_key", "created_at", "created_by")
    list_filter = ("preset",)
    search_fields = ("user__username", "action")
    list_select_related = ("user", "created_by")


@admin.register(RoleAudit)
class RoleAuditAdmin(ReadOnlyAdmin):
    list_display = ("at", "change", "preset_or_action", "scope_key", "subject", "actor")
    list_filter = ("change",)
    list_select_related = ("subject", "actor")


@admin.register(ImpersonationAudit)
class ImpersonationAuditAdmin(ReadOnlyAdmin):
    """F5 (#3476): the "view as user" trail — who viewed as whom, when."""

    list_display = ("started_at", "admin", "target", "ended_at", "ip")
    list_filter = ("admin", "target")
    list_select_related = ("admin", "target")
    readonly_fields = (
        "admin",
        "admin_label",
        "target",
        "target_label",
        "started_at",
        "ended_at",
        "ip",
        "session_key",
    )


@admin.register(RolloutAudit)
class RolloutAuditAdmin(ReadOnlyAdmin):
    list_display = ("at", "scope_key", "area", "old_mode", "new_mode", "actor")
    list_filter = ("area", "new_mode")


def _set_mode(mode):
    def action(modeladmin, request, queryset):
        # one change for all selected rows, checked once (the go-live is one step)
        try:
            changed = apply_rollout(list(queryset), mode, by=request.user)
        except RolloutError as error:
            modeladmin.message_user(request, str(error), messages.ERROR)
            return
        modeladmin.message_user(
            request,
            ngettext(
                "access.admin.rows_set_one", "access.admin.rows_set_other", len(changed)
            )
            % {"count": len(changed), "mode": mode},
        )

    action.__name__ = f"set_{mode}"
    # lazy-safe: % on a lazy string would resolve at import, freezing the language
    action.short_description = lazy(
        lambda mode=mode: _("access.admin.set_mode") % {"mode": mode}, str
    )()
    return action


@admin.register(LeagueRollout)
class LeagueRolloutAdmin(ReadOnlyAdmin):
    """Modes change only through the bulk actions: audited, guarded."""

    list_display = ("scope_key", "league", "area", "mode", "updated_at", "updated_by")
    list_filter = ("area", "mode")
    list_select_related = ("league", "updated_by")
    readonly_fields = ("league", "area", "mode", "scope_key", "updated_by")
    actions = [_set_mode(m) for m in MODES]

    def has_change_permission(self, request, obj=None):
        # the changelist's action form needs it; rows have no edit form
        return self.has_view_permission(request)
