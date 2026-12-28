"""The public club index at ``/club/`` (#3471)."""

from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_safe

from gamedays.service.team_repository_service import TeamRepositoryService


@require_safe
def club_index(request):
    """Every public club with its teams, linked to ``/club/<slug>/``.

    Public read without personal data. It renders the shared club directory
    itself instead of redirecting to the roster team picker, because that page
    is decided on ``roster.read``: with the area on, it refuses visitors who have
    an active league but no grant.
    """
    return render(
        request,
        "team/all_teams_list.html",
        {
            "title": _("teammanager.club_index.title"),
            "club_cards": TeamRepositoryService.get_club_directory(),
        },
    )


club_index.public_read = True
