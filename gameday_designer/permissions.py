"""
Permissions for gameday_designer app.

Following TDD methodology (GREEN phase) - implementing permissions to pass tests.
Handles template access control based on user roles and associations.
"""

from rest_framework import permissions

from core.authz import decide
from gamedays.permissions import authz_actor
from gameday_designer.models import ScheduleTemplate


class IsStaffOrReadOnly(permissions.BasePermission):
    """Read for any authenticated user; write requires staff."""

    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return bool(request.user and request.user.is_authenticated)
        return bool(request.user and request.user.is_staff)

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True
        return bool(request.user and request.user.is_staff)


class IsOwnerOrStaff(permissions.BasePermission):
    """Any authenticated user may attempt the request; write access to an
    existing object is restricted to its creator or staff."""

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        if obj.created_by_id == request.user.id:
            return True
        # the staff half is the legacy check, compared with the kernel's
        # `template.share` on the template (R2-5, area `templates`)
        return decide(
            authz_actor(request),
            "template.share",
            obj,
            legacy=lambda: request.user.is_staff,
        )
