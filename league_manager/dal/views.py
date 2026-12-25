from dal import autocomplete
from django.db.models import Q
from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_page

from gamedays.models import Team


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
