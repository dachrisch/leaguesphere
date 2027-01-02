"""Public club/team visibility rules for the ``dummy`` placeholder.

Every list and public aggregate hides the dummy club, teams with location
``dummy`` and teams whose parent club is the dummy club.  The migration and
``Team.save()`` keep that placeholder club out of real club identity while the
database constraint still requires every non-SG team to have a club.
"""

from django.db.models import Q

from gamedays.models import Club, Team
from gamedays.models.club import DUMMY_CLUB_NAME, DUMMY_LOCATION


def dummy_club_q(prefix="") -> Q:
    return Q(**{f"{prefix}name__iexact": DUMMY_CLUB_NAME}) | Q(
        **{f"{prefix}slug__iexact": DUMMY_CLUB_NAME}
    )


def dummy_team_q(prefix="") -> Q:
    return (
        Q(**{f"{prefix}location__iexact": DUMMY_LOCATION})
        | Q(**{f"{prefix}club__name__iexact": DUMMY_CLUB_NAME})
        | Q(**{f"{prefix}club__slug__iexact": DUMMY_CLUB_NAME})
    )


def exclude_dummy_clubs(queryset=None):
    manager = Club.objects.all() if queryset is None else queryset
    return manager.exclude(dummy_club_q())


def exclude_dummy_teams(queryset=None, prefix=""):
    manager = Team.objects.all() if queryset is None else queryset
    return manager.exclude(dummy_team_q(prefix))


def public_clubs(queryset=None):
    return exclude_dummy_clubs(queryset).exclude(is_representative=True)


def public_teams(queryset=None):
    return exclude_dummy_teams(queryset).exclude(club__is_representative=True)
