import os

from django import forms
from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _

from officials.service.game_official_entries import EXTERNAL_ALLOWED_POSITIONS

IMPORT_UPLOAD_ALLOWED_EXTENSIONS = (".csv", ".xlsx", ".xls")


class AddInternalGameOfficialEntryForm(forms.Form):
    entries = forms.CharField(
        widget=forms.Textarea,
        label=_("officials.forms.internal_entries_label"),
        help_text=_("officials.forms.internal_entries_help"),
    )


class MoodleLoginForm(forms.Form):
    username = forms.CharField(
        label=_("officials.forms.moodle_username_label"),
        widget=forms.TextInput(
            attrs={"placeholder": _("officials.forms.moodle_username_placeholder")}
        ),
    )
    password = forms.CharField(
        label=_("officials.forms.moodle_password_label"),
        widget=forms.PasswordInput(
            attrs={"placeholder": _("officials.forms.moodle_password_placeholder")}
        ),
    )
    remember_me = forms.BooleanField(
        required=False,
        label=_("officials.forms.moodle_remember_me"),
    )
    next = forms.CharField(required=False, widget=forms.HiddenInput)


class GameOfficialImportUploadForm(forms.Form):
    file = forms.FileField(
        label=_("officials.forms.import_file_label"),
        help_text=_("officials.forms.import_file_help"),
    )

    def clean_file(self):
        uploaded_file = self.cleaned_data["file"]
        extension = os.path.splitext(uploaded_file.name.lower())[1]
        if extension not in IMPORT_UPLOAD_ALLOWED_EXTENSIONS:
            raise forms.ValidationError(_("officials.forms.import_unsupported_format"))
        return uploaded_file


class AddExternalGameOfficialEntryForm(forms.Form):
    """Manual, no-upload fallback for the "außerhalb DFFL" branch -
    mirrors AddInternalGameOfficialEntryForm's one-line-per-entry
    convention (already familiar to staff) instead of inventing a new
    one, just with the additional comma-separated fields
    ExternalGameOfficialEntry needs."""

    entries = forms.CharField(
        widget=forms.Textarea,
        label=_("officials.forms.external_entries_label"),
        help_text=format_lazy(
            _("officials.forms.external_entries_help"),
            positions=", ".join(EXTERNAL_ALLOWED_POSITIONS),
        ),
    )
