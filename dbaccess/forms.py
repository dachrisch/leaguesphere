"""Forms for the request flow. The table picker is a closed list on purpose."""

from __future__ import annotations

from django import forms
from django.db import connection
from django.utils.translation import gettext_lazy as _

from dbaccess.models import AccessRequest, GrantableTable, TTL_CAP_HOURS


class AccessRequestForm(forms.ModelForm):
    tables = forms.ModelMultipleChoiceField(
        queryset=GrantableTable.objects.filter(grantable=True),
        widget=forms.SelectMultiple(attrs={"class": "form-select", "size": 12}),
        help_text=_("dbaccess.form.tables_help"),
    )
    may_insert = forms.BooleanField(
        required=False,
        label=_("dbaccess.form.may_insert_label"),
        help_text=_("dbaccess.form.may_insert_help"),
    )
    may_delete = forms.BooleanField(
        required=False,
        label=_("dbaccess.form.may_delete_label"),
        help_text=_("dbaccess.form.may_delete_help"),
    )
    ttl_hours = forms.IntegerField(
        label=_("dbaccess.form.ttl_label"),
        min_value=1,
        max_value=TTL_CAP_HOURS,
        initial=4,
        widget=forms.NumberInput(
            attrs={"class": "form-control", "min": 1, "max": TTL_CAP_HOURS}
        ),
        help_text=_("dbaccess.form.ttl_help"),
    )

    class Meta:
        model = AccessRequest
        # `person` is not a choice: it is the requester's login, so the account
        # can always be traced back to one named human. RequestCreateView sets it.
        fields = ["purpose", "ticket_url", "ttl_hours", "may_insert", "may_delete"]
        labels = {
            "purpose": _("dbaccess.form.purpose_label"),
            "ticket_url": _("dbaccess.form.ticket_label"),
        }
        widgets = {
            "purpose": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 4,
                    "placeholder": _("dbaccess.form.purpose_placeholder"),
                }
            ),
            "ticket_url": forms.URLInput(
                attrs={
                    "class": "form-control",
                    "placeholder": _("dbaccess.form.ticket_placeholder"),
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The allow-list can lag behind the live schema after a migration
        # drops a table; never offer a row whose table is gone or the sidecar
        # rejects the whole request with "unknown table".
        live_tables = connection.introspection.table_names()
        self.fields["tables"].queryset = self.fields["tables"].queryset.filter(
            name__in=live_tables
        )
        # formatted per instance, so the cap placeholder follows the language
        self.fields["ttl_hours"].help_text = _("dbaccess.form.ttl_help") % {
            "cap": TTL_CAP_HOURS
        }
        if self.instance.pk and self.instance.tables_csv:
            self.fields["tables"].initial = self.instance.tables()

    def clean_tables(self):
        tables = self.cleaned_data["tables"]
        if not tables:
            raise forms.ValidationError(_("dbaccess.form.tables_required"))
        return tables

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.tables_csv = ",".join(
            sorted(t.name for t in self.cleaned_data["tables"])
        )
        if commit:
            instance.save()
        return instance
