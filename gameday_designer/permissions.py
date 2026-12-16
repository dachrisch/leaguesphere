"""Permissions for the gameday designer (RBAC R3-8, R6-8).

Template writes go through the kernel (``decide()``) per sharing level (D39):
the owner always edits their own template (R8); anyone else needs
``template.share`` on it (a private template: the admin of its league; an
association template: the admin of a league in that association) or, for a
global template, ``template.share_global`` (``SYSTEM_ADMIN``). Raising a
template's sharing needs the same action for the new level. Applying a
template is two writes (C-87, D59): the template's own write right AND
``gameday.edit`` on the target gameday (``may_edit_gameday``). Mock-team
creation is ``team.create_mock``; the Swiss writes are ``gameday.edit`` on the
gameday (legacy: ``gamedays.permissions.GamedayOwnerOrStaff``). While the area
is *off*, the legacy rules decide: staff, or the owner.
"""

from rest_framework import permissions
from rest_framework.permissions import IsAuthenticated

from core.authz import ON, decide, mode_for, scopes_for
from gamedays.permissions import authz_actor, is_staff_or_author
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
    """A template write (update, delete, apply): the owner, else the sharing
    level's action.

    One decision per request: the owner passes without one (R8, as before);
    a global template is decided by ``share_global``, every other by ``share``.
    """

    def __init__(self, share, share_global):
        self.share, self.share_global = share, share_global
        self.message = share.message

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


class TemplateApply(permissions.BasePermission):
    """Apply a template: the template's write right (C-87, D59).

    The owner, else the sharing level's action - as ``TemplateWrite`` - but the
    owner's shortcut is kernel-only: before C-87 applying was staff-only, so
    with the area *off* the owner is refused like anyone but staff, while *on*
    R8 gives them their own template back. The gameday half of the gate
    (``gameday.edit``) is decided by the action, where the body's gameday is
    known (``may_edit_gameday``).
    """

    def __init__(self, share, share_global):
        self.share, self.share_global = share, share_global
        self.message = share.message

    def has_permission(self, request, view):
        return self.share.has_permission(request, view)

    def has_object_permission(self, request, view, obj):
        action = write_action(obj)
        owner = obj.created_by_id == request.user.id
        if owner and mode_for(authz_actor(request), action, obj) == ON:
            return True  # R8: the owner always edits their own (kernel mode)
        chosen = self.share_global if action == "template.share_global" else self.share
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


def may_edit_gameday(request, gameday) -> bool:
    """The second half of the apply gate: ``gameday.edit`` on ``gameday`` (C-87).

    The action is R3-2's; while the area is *off* the legacy rule is exactly
    ``GamedayOwnerOrStaff`` (staff, or the gameday's author). The apply route's
    template half already refuses everyone but staff while off, so the combined
    answer is today's staff-only rule; *on*, the kernel decides per league
    (a league admin of the gameday's league, a ``SYSTEM_ADMIN``, its author).
    """
    return decide(
        authz_actor(request),
        "gameday.edit",
        gameday,
        legacy=lambda: is_staff_or_author(request.user, gameday),
    )


def may_share_anywhere(actor, legacy_staff: bool) -> bool:
    """The designer config's coarse ``template.share`` hint (C-89, D59).

    A league-less config payload cannot decide a template, so it only says
    whether the actor holds ``template.share`` in *some* league. The mode it
    reads is the one a league-less template follows: the platform ``misc`` row
    (R3-8). Off or shadow keeps today's legacy staff answer; on gives the
    kernel's scopes. The per-template gate (``TemplateApply``, ``may_share``)
    stays the authority for any actual write.
    """
    probe = ScheduleTemplate()  # no league: the platform `misc` row decides it
    if mode_for(actor, "template.share", probe) != ON:
        return bool(legacy_staff)
    shared = scopes_for(actor, "template.share")
    return bool(shared.platform or shared.league_ids or shared.team_ids)
