"""Permissions for the gameday designer (RBAC R3-8).

Template writes go through the kernel (``decide()``) per sharing level (D39):
the owner always edits their own template (R8); anyone else needs
``template.share`` on it (a private template: the admin of its league; an
association template: the admin of a league in that association) or, for a
global template, ``template.share_global`` (``SYSTEM_ADMIN``). Raising a
template's sharing needs the same action for the new level. Mock-team creation
is ``team.create_mock``; the Swiss writes are ``gameday.edit`` on the gameday
(legacy: ``gamedays.permissions.GamedayOwnerOrStaff``). While the area is
*off*, the legacy rules decide: staff, or the owner.
"""

from rest_framework import permissions
from rest_framework.permissions import IsAuthenticated

from core.authz import decide
from gamedays.permissions import authz_actor
from gameday_designer.models import ScheduleTemplate

# The Swiss gate's own refusal text (the other legacy gates answered with DRF's
# default, ``legacy_message``'s default), kept while the areas are off.
SWISS_DETAIL = "You do not have write access to this gameday."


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


class StaffWrite(IsAuthenticated):
    """Legacy half of a template write: any login reaches the object, staff
    may write it (the owner is let through before, by ``TemplateWrite``)."""

    def has_object_permission(self, request, view, obj):
        return bool(request.user and request.user.is_staff)


class TemplateWrite(permissions.BasePermission):
    """Update and delete a template: the owner, else the sharing level's action.

    One decision per request: the owner passes without one (R8, as before);
    a global template is decided by ``share_global``, every other by ``share``.
    """

    def __init__(self, share, share_global):
        self.share, self.share_global = share, share_global
        self.message = share.message

    def __call__(self):
        return self

    def has_permission(self, request, view):
        return self.share.has_permission(request, view)

    def has_object_permission(self, request, view, obj):
        if obj.created_by_id == request.user.id:
            return True
        chosen = (
            self.share_global
            if write_action(obj) == "template.share_global"
            else self.share
        )
        return chosen.has_object_permission(request, view, obj)


def write_action(template: ScheduleTemplate) -> str:
    """The action that decides a non-owner's write to ``template``, or giving
    it its sharing level (D39): global is the system admin's, every other level
    ``template.share``."""
    if template.sharing == ScheduleTemplate.SHARING_GLOBAL:
        return "template.share_global"
    return "template.share"


def may_share(actor, user, template: ScheduleTemplate, legacy=None) -> bool:
    """May ``user`` give ``template`` (its new state) its association or global
    sharing? (Private needs no check: callers ask only for the other two.)

    The same actions as a write (``write_action``): ``template.share`` on the
    template (the admin of a league in its association), or
    ``template.share_global``; legacy: staff only, unless the caller names
    today's rule for its case (``legacy``).
    """

    def staff_only() -> bool:
        return bool(user.is_staff)

    return decide(actor, write_action(template), template, legacy=legacy or staff_only)


def request_may_share(request, template: ScheduleTemplate, legacy=None) -> bool:
    return may_share(authz_actor(request), request.user, template, legacy)
