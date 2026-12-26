"""Links from a page to the admin form that sets up what the page is missing."""

from urllib.parse import urlencode

from django.contrib.admin.sites import all_sites
from django.urls import reverse

# The Django admin first, then the league admins' site (``/league-admin/``).
ADMIN_SITE_NAMES = ("admin", "access")


def admin_add_url(request, model, **initial) -> str:
    """The prefilled "add" form for ``model``, or "" where the user has none.

    Each site decides with its own permission rules, so the link never leads
    to a refusal. ``initial`` holds the form's initial values (FKs as pks).
    """
    sites = {site.name: site for site in all_sites}
    for name in ADMIN_SITE_NAMES:
        site = sites.get(name)
        if site is None or not site.is_registered(model):
            continue
        if site.has_permission(request) and site.get_model_admin(
            model
        ).has_add_permission(request):
            url = reverse(f"{name}:{model._meta.label_lower.replace('.', '_')}_add")
            return f"{url}?{urlencode(initial)}" if initial else url
    return ""
