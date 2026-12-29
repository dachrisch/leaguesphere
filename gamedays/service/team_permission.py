from django.utils.functional import SimpleLazyObject

from core.authz import ON, can, decide, mode_for
from gamedays.models import Team
from gamedays.permissions import authz_actor
from gamedays.service.team_name_history import team_short_name_matches


class UserRequestPermission:
    def __init__(self, is_staff=False, is_user=False):
        self.is_staff = is_staff
        self.is_user = is_user

    def is_user_or_staff(self):
        return self.is_staff or self.is_user


class PermissionHelper:
    @staticmethod
    def has_staff_or_user_permission(request, team_id=None, action="roster.read"):
        """Staff, or the team's shared account (``Team.name == username``).

        The legacy check; ``decide()`` compares it with the kernel's ``action``
        on the team (R2-5): ``roster.read`` by default, and the write the caller
        guards (``roster.edit``, ``transfer.approve``) where it writes. The team
        loads lazily: staff with every area *off* never read it.
        """

        def load():
            try:
                return Team.objects.get(pk=team_id)
            except Team.DoesNotExist:
                return None

        team = SimpleLazyObject(load)
        return decide(
            authz_actor(request),
            action,
            team,
            # a missing team has no name: getattr answers None for it
            legacy=lambda: request.user.is_staff
            or team_short_name_matches(team, request.user.username),
        )

    @staticmethod
    def get_user_request_permission(request, team_id, *, use_rbac=True):
        """Who may read the team's roster unmasked.

        With the ``rosters`` area on, the kernel's ``roster.read`` on the team
        decides (F1): a grant (``roster.read``, a team manager, a league or club
        admin) unmasks; staff and a username equal to the team name no longer
        do on their own (D7). While the area is off or in shadow the legacy
        rule (staff, or the team's shared account name) answers, as today.
        A team-name match without a grant does not unmask an area that is on.

        ``use_rbac=False`` skips the kernel answer for callers that decide the
        read themselves on another object (the pass-check API decides on its
        game and sets the resulting flags afterwards).
        """
        user_request = UserRequestPermission()
        is_staff = bool(request.user.is_staff)
        if is_staff:
            user_request.is_staff = True
        try:
            team = Team.objects.get(pk=team_id)
        except Team.DoesNotExist:
            return user_request
        matched = team_short_name_matches(team, request.user.username)
        actor = authz_actor(request) if use_rbac else None
        if actor is not None and mode_for(actor, "roster.read", team) == ON:
            allowed = can(actor, "roster.read", team)
            user_request.is_user = allowed and not is_staff
        else:
            allowed = is_staff or matched
            user_request.is_user = matched
        # `is_staff` stays the legacy staff flag for the today-only pass-check
        # guard; with the area on it no longer grants a roster view by itself.
        user_request.is_staff = is_staff and allowed
        return user_request
