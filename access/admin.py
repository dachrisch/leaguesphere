"""Read-only admin for grants and the role audit.

Grants change only through ``Grant.objects.grant()``/``revoke()`` (which audit
and, from R1-3, apply the delegation rule). Visible to superusers today;
``SYSTEM_ADMIN`` once R4-6 gates the admin.
"""

from django.contrib import admin

from access.models import Grant, RoleAudit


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
