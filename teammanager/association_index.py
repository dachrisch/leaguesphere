"""Public association index at ``/association/`` (#3565)."""

from django.db.models import Count
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_safe

from gamedays.models import Association


def association_index_cards():
    """Visible associations with their direct league, club and team counts."""
    return (
        Association.objects.exclude(abbr="OHNE")
        .annotate(
            league_count=Count("leagues", distinct=True),
            club_count=Count("club", distinct=True),
            team_count=Count("team", distinct=True),
        )
        .order_by("name", "pk")
    )


@require_safe
def association_index(request):
    """Public association index: visible associations and their counts."""
    return render(
        request,
        "association_index.html",
        {
            "title": _("teammanager.association_index.title"),
            "association_cards": association_index_cards(),
        },
    )


association_index.public_read = True
