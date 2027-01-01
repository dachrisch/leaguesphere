"""Forms for the Flag & Fun tournament registration pages (#3134).

The forms stay thin over ``gamedays.service.flagfun_service``: they resolve
the dynamic additional-team/additional-referee rows to the service's input
shapes, validate the pair rules for referees and keep the submitted rows for
re-rendering after an error. Permission checks and the writes live in the
service and views.
"""

from __future__ import annotations

from django import forms
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from gamedays.models import Team
from gamedays.service.club_visibility import public_teams

TEAM_AUTOCOMPLETE_LIST_ID = "flagfun-team-options"
TOURNAMENT_SUGGESTIONS_LIST_ID = "flagfun-tournament-suggestions"

ADDITIONAL_TEAM_FIELD = "additional_team_name"
ADDITIONAL_REFEREE_OFFICIAL_FIELD = "additional_referee_official"
ADDITIONAL_REFEREE_NAME_FIELD = "additional_referee_name"


def association_label(association) -> str:
    return f"{association.abbr} – {association.name}".strip()


def resolve_additional_team_entries(texts) -> list[dict]:
    """Resolve each non-blank text to a known public ``Team`` or free text.

    One query covers every row: exact (case-insensitive) matches against
    ``description``, ``name`` and ``display_name`` become ``{"team": team}``;
    anything else remains ``{"name": text}`` for the service to store.
    """
    names = []
    for text in texts or ():
        cleaned = (text or "").strip()
        if cleaned:
            names.append(cleaned)
    if not names:
        return []
    query = Q()
    for name in dict.fromkeys(names):
        query |= (
            Q(description__iexact=name)
            | Q(name__iexact=name)
            | Q(display_name__iexact=name)
        )
    candidates = list(
        public_teams(Team.objects.all())
        .filter(query)
        .select_related("club", "association")
        .order_by("pk")
    )
    by_description: dict[str, Team] = {}
    by_name: dict[str, Team] = {}
    by_display: dict[str, Team] = {}
    for team in candidates:
        by_description.setdefault(team.description.casefold(), team)
        by_name.setdefault(team.name.casefold(), team)
        if team.display_name:
            by_display.setdefault(team.display_name.casefold(), team)
    entries = []
    for name in names:
        key = name.casefold()
        team = by_description.get(key) or by_name.get(key) or by_display.get(key)
        if team is None:
            entries.append({"name": name})
        else:
            entries.append({"team": team})
    return entries


class FlagFunRegistrationFieldsForm(forms.Form):
    """The editable fields shared by the create and the edit form."""

    tournament_name = forms.CharField(
        max_length=200,
        label=_("gamedays.flagfun.field_tournament_name"),
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "autocomplete": "off",
                "list": TOURNAMENT_SUGGESTIONS_LIST_ID,
            }
        ),
        error_messages={
            "required": _("gamedays.flagfun.error_tournament_name_required"),
            "max_length": _("gamedays.flagfun.error_tournament_name_too_long"),
        },
    )
    date_from = forms.DateField(
        label=_("gamedays.flagfun.field_date_from"),
        widget=forms.DateInput(
            attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
        ),
        input_formats=["%Y-%m-%d"],
        error_messages={
            "required": _("gamedays.flagfun.error_date_from_required"),
            "invalid": _("gamedays.flagfun.error_date_invalid"),
        },
    )
    date_to = forms.DateField(
        required=False,
        label=_("gamedays.flagfun.field_date_to"),
        widget=forms.DateInput(
            attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"
        ),
        input_formats=["%Y-%m-%d"],
        error_messages={"invalid": _("gamedays.flagfun.error_date_invalid")},
    )
    comment = forms.CharField(
        required=False,
        label=_("gamedays.flagfun.field_comment"),
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )
    is_international = forms.BooleanField(
        required=False,
        label=_("gamedays.flagfun.field_is_international"),
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def __init__(
        self,
        *args,
        official_options=None,
        official_names=None,
        additional_team_rows=None,
        additional_referee_rows=None,
        **kwargs,
    ):
        options = []
        names = {int(key): value for key, value in (official_names or {}).items()}
        for option in official_options or ():
            option_id = int(option["id"])
            option_name = str(option["name"])
            options.append({"id": option_id, "name": option_name})
            names.setdefault(option_id, option_name)
        self.official_options = sorted(
            options, key=lambda option: (option["name"].casefold(), option["id"])
        )
        self.official_names = names
        super().__init__(*args, **kwargs)
        self.cleaned_additional_teams: list = []
        self.cleaned_additional_referees: list = []
        self.has_team_rows_field = self.is_bound and ADDITIONAL_TEAM_FIELD in self.data
        self.has_referee_rows_field = self.is_bound and (
            ADDITIONAL_REFEREE_OFFICIAL_FIELD in self.data
            or ADDITIONAL_REFEREE_NAME_FIELD in self.data
        )
        if self.is_bound:
            self.additional_team_rows = list(self.data.getlist(ADDITIONAL_TEAM_FIELD))
            officials = list(self.data.getlist(ADDITIONAL_REFEREE_OFFICIAL_FIELD))
            names_in_post = list(self.data.getlist(ADDITIONAL_REFEREE_NAME_FIELD))
            row_count = max(len(officials), len(names_in_post))
            self.additional_referee_rows = [
                {
                    "official_id": str(
                        officials[index] if index < len(officials) else ""
                    ).strip(),
                    "name": str(
                        names_in_post[index] if index < len(names_in_post) else ""
                    ),
                }
                for index in range(row_count)
            ]
        else:
            self.additional_team_rows = list(additional_team_rows or [])
            self.additional_referee_rows = [
                {
                    "official_id": str(row.get("official_id") or "").strip(),
                    "name": str(row.get("name") or ""),
                }
                for row in (additional_referee_rows or ())
            ]
        if not self.additional_team_rows:
            self.additional_team_rows = [""]
        if not self.additional_referee_rows:
            self.additional_referee_rows = [{"official_id": "", "name": ""}]

    def clean(self):
        cleaned = super().clean()
        date_from = cleaned.get("date_from")
        date_to = cleaned.get("date_to")
        if date_from is not None and date_to is not None and date_to < date_from:
            self.add_error("date_to", _("gamedays.flagfun.error_date_order"))
        self.cleaned_additional_teams = resolve_additional_team_entries(
            self.additional_team_rows
        )
        try:
            self.cleaned_additional_referees = self._clean_additional_referees()
        except forms.ValidationError as error:
            self.add_error(None, error)
        return cleaned

    def _clean_additional_referees(self) -> list[dict]:
        entries = []
        for row in self.additional_referee_rows:
            official_raw = str(row.get("official_id") or "").strip()
            name = str(row.get("name") or "").strip()
            if not official_raw and not name:
                continue
            if official_raw and name:
                raise forms.ValidationError(_("gamedays.flagfun.error_referee_both"))
            if official_raw:
                if not official_raw.isdecimal():
                    raise forms.ValidationError(
                        _("gamedays.flagfun.error_referee_unknown")
                    )
                official_id = int(official_raw)
                if official_id not in self.official_names:
                    raise forms.ValidationError(
                        _("gamedays.flagfun.error_referee_unknown")
                    )
                entries.append(
                    {
                        "official_id": official_id,
                        "name": self.official_names[official_id],
                    }
                )
            else:
                entries.append({"official_id": None, "name": name})
        return entries


class FlagFunEditForm(FlagFunRegistrationFieldsForm):
    """The editable fields of an existing registration."""


class FlagFunCreateForm(FlagFunRegistrationFieldsForm):
    """Pick a manageable team, an optional association and the event fields."""

    team = forms.ChoiceField(
        label=_("gamedays.flagfun.field_team"),
        widget=forms.Select(attrs={"class": "form-select"}),
        error_messages={"required": _("gamedays.flagfun.error_team_required")},
    )
    association = forms.CharField(
        required=False,
        label=_("gamedays.flagfun.field_association"),
    )

    def __init__(
        self,
        *args,
        teams,
        associations,
        initial_team=None,
        **kwargs,
    ):
        self.teams = {str(team.pk): team for team in teams}
        self.associations = {
            str(association.pk): association for association in associations
        }
        super().__init__(*args, **kwargs)
        self.cleaned_team = None
        self.cleaned_association = None
        self.fields["team"].choices = [
            ("", _("gamedays.flagfun.select_team")),
            *[(str(team.pk), team.description) for team in teams],
        ]
        choices = [
            ("", _("gamedays.flagfun.select_association")),
            *[
                (str(association.pk), association_label(association))
                for association in associations
            ],
        ]
        self.fields["association"].widget = forms.Select(
            choices=choices, attrs={"class": "form-select"}
        )
        if not self.is_bound and initial_team is not None:
            self.initial["team"] = str(initial_team.pk)

    def clean(self):
        cleaned = super().clean()
        raw_team = str(cleaned.get("team") or "").strip()
        team = self.teams.get(raw_team) if raw_team else None
        if team is None:
            return cleaned
        self.cleaned_team = team
        if team.association_id is not None:
            # The team's association always wins; a posted value is ignored.
            self.cleaned_association = team.association
            cleaned["association"] = team.association
            return cleaned
        raw_association = str(cleaned.get("association") or "").strip()
        association = (
            self.associations.get(raw_association) if raw_association else None
        )
        if association is None:
            self.add_error(
                "association",
                _("gamedays.flagfun.error_association_required"),
            )
            return cleaned
        self.cleaned_association = association
        cleaned["association"] = association
        return cleaned
