from core.authz import decide
from gamedays.models import Team
from gamedays.permissions import authz_actor


class UserRequestPermission:
    def __init__(self, is_staff=False, is_user=False):
        self.is_staff = is_staff
        self.is_user = is_user

    def is_user_or_staff(self):
        return self.is_staff or self.is_user


class PermissionHelper:
    @staticmethod
    def has_staff_or_user_permission(request, team_id=None):
        """Staff, or the team's shared account (``Team.name == username``).

        The legacy check; ``decide()`` compares it with the kernel's
        ``roster.read`` on the team (R2-5). The team is looked up for staff too:
        its leagues name the switch that applies.
        """
        try:
            team = Team.objects.get(pk=team_id)
        except Team.DoesNotExist:
            team = None
        return decide(
            authz_actor(request),
            "roster.read",
            team,
            legacy=lambda: request.user.is_staff
            or (team is not None and team.name == request.user.username),
        )

    @staticmethod
    def get_user_request_permission(request, team_id):
        user_request = UserRequestPermission()
        if request.user.is_staff:
            user_request.is_staff = True
        try:
            team = Team.objects.get(pk=team_id)
            user_request.is_user = team.name == request.user.username
        except Team.DoesNotExist:
            pass
        return user_request
