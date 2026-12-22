from django.utils.functional import SimpleLazyObject

from core.authz import decide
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
    def get_user_request_permission(request, team_id):
        user_request = UserRequestPermission()
        if request.user.is_staff:
            user_request.is_staff = True
        try:
            team = Team.objects.get(pk=team_id)
            user_request.is_user = team_short_name_matches(team, request.user.username)
        except Team.DoesNotExist:
            pass
        return user_request
