"""``/notifications/`` pages: list, open (mark read + redirect), mark all read
and the per-category email settings.
"""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import ListView, TemplateView

from notifications import catalog
from notifications.models import EmailPreference, Notification
from notifications.service import invalidate_unread_count, unread_count


class NotificationListView(LoginRequiredMixin, ListView):
    """Lists the signed-in user's own notifications."""

    self_service = True
    template_name = "notifications/list.html"
    context_object_name = "notifications"
    paginate_by = 25

    def get_queryset(self):
        queryset = Notification.objects.filter(user=self.request.user).order_by(
            "-created_at", "-pk"
        )
        if self.request.GET.get("unread") in ("1", "on", "true"):
            queryset = queryset.filter(read_at__isnull=True)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["unread_only"] = self.request.GET.get("unread") in (
            "1",
            "on",
            "true",
        )
        context["unread_count"] = unread_count(self.request.user)
        return context


class NotificationOpenView(LoginRequiredMixin, View):
    """Marks one of the signed-in user's own notifications read and redirects."""

    self_service = True

    def get(self, request, pk):
        notification = get_object_or_404(Notification, pk=pk, user=request.user)
        if notification.read_at is None:
            notification.read_at = timezone.now()
            notification.save(update_fields=["read_at"])
            invalidate_unread_count(request.user.pk)
        target = (notification.url or "").strip()
        if not target or not url_has_allowed_host_and_scheme(
            target, allowed_hosts=set()
        ):
            return redirect("notifications-list")
        return redirect(target)


class MarkAllReadView(LoginRequiredMixin, View):
    """Marks all of the signed-in user's own notifications read."""

    self_service = True
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        Notification.objects.filter(user=request.user, read_at__isnull=True).update(
            read_at=timezone.now()
        )
        invalidate_unread_count(request.user.pk)
        return redirect(reverse("notifications-list"))


class NotificationSettingsView(LoginRequiredMixin, TemplateView):
    """Shows and stores the signed-in user's own email preferences."""

    self_service = True
    template_name = "notifications/settings.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        preferences = dict(
            EmailPreference.objects.filter(user=self.request.user).values_list(
                "category", "enabled"
            )
        )
        rows = []
        for category in catalog.CATEGORIES:
            chosen = preferences.get(category)
            default = catalog.category_default(category)
            rows.append(
                {
                    "category": category,
                    "label": catalog.CATEGORY_LABELS[category],
                    "has_preference": category in preferences,
                    "enabled": chosen if chosen is not None else bool(default),
                    "mixed": chosen is None and default is None,
                }
            )
        context["rows"] = rows
        context["has_email"] = bool((self.request.user.email or "").strip())
        return context

    def post(self, request, *args, **kwargs):
        category = request.POST.get("category", "")
        if category not in catalog.CATEGORIES:
            messages.error(request, _("notifications.settings.invalid_category"))
            return redirect("notifications-settings")
        EmailPreference.objects.update_or_create(
            user=request.user,
            category=category,
            defaults={"enabled": request.POST.get("enabled") == "on"},
        )
        messages.success(request, _("notifications.settings.saved"))
        return redirect("notifications-settings")
