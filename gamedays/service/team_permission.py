from gamedays.models import Team


class UserRequestPermission:
    def __init__(self, is_staff=False, is_user=False):
        self.is_staff = is_staff
        self.is_user = is_user

    def is_user_or_staff(self):
        return self.is_staff or self.is_user


class PermissionHelper:
    @staticmethod
    def manages_team(user, team):
        """The one place of the legacy rule: staff, or the team account itself.

        Team accounts are users whose username equals ``Team.name``. The
        multi-tenant RBAC plan (#2601, P2-7/P7-1) replaces this rule with
        roles; every caller goes through here so the cut-over finds them all.
        """
        return bool(user.is_staff or team.name == user.username)

    @staticmethod
    def has_staff_or_user_permission(request, team_id=None):
        if request.user.is_staff:
            return True
        try:
            team = Team.objects.get(pk=team_id)
        except Team.DoesNotExist:
            return False
        return PermissionHelper.manages_team(request.user, team)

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
