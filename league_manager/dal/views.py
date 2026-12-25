from dal import autocomplete
from django.db.models import Q
from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_page

from gamedays.models import Club, Team
from gamedays.service.club_visibility import public_clubs


@method_decorator(cache_page(60 * 60 * 24), name="dispatch")
class TeamAutocompleteView(autocomplete.Select2QuerySetView):
    paginate_by = 500

    def get_queryset(self):
        qs = Team.objects.exclude(location="dummy").order_by("description")
        if self.q:
            # A team goes by its full, short or fan name, depending on the page.
            qs = qs.filter(
                Q(description__icontains=self.q)
                | Q(name__icontains=self.q)
                | Q(display_name__icontains=self.q)
            )
        return qs

    def get_result_label(self, item):
        return item.description


@method_decorator(cache_page(60 * 60 * 24), name="dispatch")
class ClubAutocompleteView(autocomplete.Select2QuerySetView):
    """Public club search: returns only visible public clubs (no dummy club)."""

    public_read = True
    paginate_by = 500

    def get_queryset(self):
        qs = public_clubs(Club.objects.all()).order_by("name")
        if self.q:
            qs = qs.filter(
                Q(name__icontains=self.q) | Q(display_name__icontains=self.q)
            )
        return qs

    def get_result_label(self, item):
        return item.name
