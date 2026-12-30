from django.contrib import admin

from notifications.models import EmailDelivery, EmailPreference, Notification


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Notification)
class NotificationAdmin(ReadOnlyAdmin):
    list_display = ("kind", "user", "created_at", "read_at")
    list_filter = ("kind", "read_at")
    search_fields = ("user__username", "kind", "subject")


@admin.register(EmailDelivery)
class EmailDeliveryAdmin(ReadOnlyAdmin):
    list_display = (
        "kind",
        "recipient_email",
        "status",
        "attempts",
        "available_at",
        "locked_at",
        "last_error",
        "created_at",
        "sent_at",
    )
    list_filter = ("status", "kind")
    search_fields = ("recipient_email", "kind", "subject")


@admin.register(EmailPreference)
class EmailPreferenceAdmin(ReadOnlyAdmin):
    list_display = ("user", "category", "enabled", "updated_at")
    list_filter = ("category", "enabled")
