"""Forms of the role-management pages (F5 follow-up)."""

from dal import autocomplete
from django import forms
from django.utils.translation import gettext_lazy as _


class GrantScopeForm(forms.Form):
    """The concrete scope picker on the per-user access profile.

    A Select2 widget, the same searchable autocomplete the team pickers use:
    one field that filters its options while typing instead of a search input
    plus a second list box.
    """

    grant_scope = forms.ChoiceField(
        required=False,
        label=_("access.ui.area"),
        widget=autocomplete.Select2(
            attrs={
                "data-placeholder": _("access.forms.area_placeholder"),
                "data-width": "100%",
                "data-minimum-input-length": 0,
                "id": "grant-scope",
            }
        ),
    )

    def __init__(self, *args, scopes=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["grant_scope"].choices = [
            (scope["key"], scope["label"]) for scope in scopes
        ]
