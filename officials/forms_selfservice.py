"""Forms for the officials self-service pages.

Kept apart from ``officials/forms.py`` (the staff import/manual-entry forms)
because these are end-user forms with different validation and a different
audience.
"""

from datetime import date

from django import forms
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from gamedays.models import Association, Gameday, Gameinfo
from officials.models import OfficialExternalGames
from officials.service.crew_positions import crew_positions_for_league
from officials.service.game_official_entries import EXTERNAL_ALLOWED_POSITIONS


def _gameday_label(gameday: Gameday) -> str:
    return f"{gameday.date:%d.%m.%Y} – {gameday.name}"


def _game_label(game: Gameinfo) -> str:
    results = list(game.gameresult_set.all())
    home = next((result.team.description for result in results if result.isHome), None)
    away = next(
        (result.team.description for result in results if not result.isHome), None
    )
    if home and away:
        return f"{home} vs {away} (#{game.pk})"
    return _("officials.forms_selfservice.game_option") % {"id": game.pk}


def allowed_position_choices(gameday: Gameday) -> list[tuple[str, str]]:
    """The crew slots of the gameday's league, minus the scorecard's own slot.

    "Scorecard Judge" is not an officiating duty - it is whoever runs the
    scorecard - so it is not offered for self-assignment.
    """
    return [
        (slot["position"], slot["label"])
        for slot in crew_positions_for_league(gameday.league_id)
        if slot["position"] != "Scorecard Judge"
    ]


class BootstrapInvalidMixin:
    """Mark a bound widget invalid the Bootstrap way.

    Django already puts ``aria-invalid`` on a widget whose field has errors;
    reusing that signal keeps the hand-rendered formset and the crispy single
    form in sync without rendering any field twice.
    """

    def build_attrs(self, base_attrs, extra_attrs=None):
        attrs = super().build_attrs(base_attrs, extra_attrs)
        if attrs.get("aria-invalid"):
            classes = attrs.get("class", "").split()
            if "is-invalid" not in classes:
                classes.append("is-invalid")
            attrs["class"] = " ".join(classes)
        return attrs


class BootstrapDateInput(BootstrapInvalidMixin, forms.DateInput):
    pass


class BootstrapNumberInput(BootstrapInvalidMixin, forms.NumberInput):
    pass


class BootstrapSelect(BootstrapInvalidMixin, forms.Select):
    pass


class BootstrapTextInput(BootstrapInvalidMixin, forms.TextInput):
    pass


class BootstrapCheckboxInput(BootstrapInvalidMixin, forms.CheckboxInput):
    pass


class AddAssignmentForm(forms.Form):
    """Gameday → game → position, all server-rendered (no JS cascade)."""

    gameday = forms.ModelChoiceField(
        queryset=Gameday.objects.none(),
        label=_("officials.forms_selfservice.gameday_label"),
    )
    gameinfo = forms.ModelChoiceField(
        queryset=Gameinfo.objects.none(),
        label=_("officials.forms_selfservice.game_label"),
    )
    position = forms.ChoiceField(
        choices=(), label=_("officials.forms_selfservice.position_label")
    )

    def __init__(self, *args, season=None, gameday_id=None, staff=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.staff = staff
        season = season or date.today().year
        # The page is season-scoped. A gameday at the year boundary belongs to
        # its season, not only to the calendar year of its date; keep the date
        # year as well so existing seasons without a matching FK stay visible.
        gamedays = Gameday.objects.filter(
            Q(date__year=season) | Q(season__name=str(season))
        )
        if not staff:
            # Officials may only report duties that already happened; an
            # early claim would occupy a slot the scorecard will fill later.
            gamedays = Gameday.objects.filter(date__year=season, date__lte=date.today())
        self.fields["gameday"].queryset = gamedays.order_by("-date", "name")
        self.fields["gameday"].label_from_instance = _gameday_label
        self.fields["gameinfo"].widget.attrs["class"] = "form-select"
        self.fields["position"].widget.attrs["class"] = "form-select"
        if gameday_id:
            self.configure_games(gameday_id)

    def configure_games(self, gameday_id) -> None:
        try:
            gameday = Gameday.objects.filter(pk=gameday_id).first()
        except (TypeError, ValueError):
            gameday = None
        if gameday is None or (not self.staff and gameday.date > date.today()):
            return
        self.fields["gameinfo"].queryset = (
            Gameinfo.objects.filter(gameday_id=gameday_id)
            .select_related("gameday")
            .prefetch_related("gameresult_set__team")
        )
        self.fields["gameinfo"].label_from_instance = _game_label
        self.fields["position"].choices = allowed_position_choices(gameday)


#: The fields an official may edit on their own external game. Staff get
#: ``notification_date``, ``reporter_name`` and the official picker on top.
EXTERNAL_FORM_FIELDS = [
    "date",
    "number_games",
    "position",
    "association",
    "halftime_duration",
    "has_clockcontrol",
    "is_international",
    "comment",
]


def _association_label(association: Association) -> str:
    return f"{association.name} ({association.abbr})"


def load_association_choices() -> list[Association]:
    """Fetch the association dropdown once, to share across formset rows."""
    return list(Association.objects.order_by("name"))


class AssociationChoiceField(forms.ChoiceField):
    """A ChoiceField backed by an already-fetched list of associations.

    A plain ModelChoiceField re-queries on every row at render *and* at
    validation time (Django 6's ModelChoiceIterator always calls
    ``queryset.iterator()``). Sharing this field's backing list keeps both
    paths flat as the number of rows grows.
    """

    def __init__(self, associations, **kwargs):
        self._by_pk = {association.pk: association for association in associations}
        choices = [("", _("officials.forms_selfservice.choose_placeholder"))] + [
            (association.pk, _association_label(association))
            for association in associations
        ]
        super().__init__(choices=choices, **kwargs)

    def clean(self, value):
        cleaned = super().clean(value)
        if cleaned in self.empty_values:
            return None
        return self._by_pk.get(int(cleaned))


class ExternalGameForm(forms.ModelForm):
    association = forms.ModelChoiceField(
        queryset=Association.objects.order_by("name"),
        label=_("officials.forms_selfservice.association_label"),
        help_text=_("officials.forms_selfservice.association_help"),
        empty_label=_("officials.forms_selfservice.choose_placeholder"),
        widget=BootstrapSelect,
    )
    position = forms.ChoiceField(
        choices=[("", _("officials.forms_selfservice.choose_placeholder"))]
        + [(position, position) for position in EXTERNAL_ALLOWED_POSITIONS],
        label=_("officials.forms_selfservice.position_label"),
        widget=BootstrapSelect,
    )

    class Meta:
        model = OfficialExternalGames
        fields = EXTERNAL_FORM_FIELDS
        labels = {
            "date": _("officials.forms_selfservice.date_label"),
            "number_games": _("officials.forms_selfservice.number_games_label"),
            "position": _("officials.forms_selfservice.position_label"),
            "association": _("officials.forms_selfservice.association_label"),
            "halftime_duration": _(
                "officials.forms_selfservice.halftime_duration_label"
            ),
            "has_clockcontrol": _("officials.forms_selfservice.clock_control_label"),
            "is_international": _("officials.forms_selfservice.international_label"),
            "comment": _("officials.forms_selfservice.comment_label"),
        }
        widgets = {
            "date": BootstrapDateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "number_games": BootstrapNumberInput(),
            "halftime_duration": BootstrapNumberInput(),
            "has_clockcontrol": BootstrapCheckboxInput(),
            "is_international": BootstrapCheckboxInput(),
            "comment": BootstrapTextInput(),
        }

    def __init__(self, *args, staff=False, associations=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.staff = staff
        self.fields["date"].input_formats = ["%Y-%m-%d"]
        if associations is not None:
            # Shared by the formset: one fetch for every row's dropdown and
            # no lookup query when a posted association id is validated.
            self.fields["association"] = AssociationChoiceField(
                associations,
                label=_("officials.forms_selfservice.association_label"),
                help_text=_("officials.forms_selfservice.association_help"),
                widget=BootstrapSelect,
            )
        else:
            self.fields["association"].label_from_instance = _association_label
        # Bootstrap classes, so the formset rows (rendered by hand) match the
        # crispy-rendered single form.
        for name, css in (
            ("date", "form-control form-control-sm"),
            ("number_games", "form-control form-control-sm"),
            ("position", "form-select form-select-sm"),
            ("association", "form-select form-select-sm"),
            ("halftime_duration", "form-control form-control-sm"),
            ("comment", "form-control form-control-sm"),
        ):
            self.fields[name].widget.attrs["class"] = css
        if staff:
            self.fields["notification_date"] = forms.DateField(
                label=_("officials.forms_selfservice.notification_date_label"),
                required=False,
                widget=BootstrapDateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                input_formats=["%Y-%m-%d"],
            )
            self.fields["reporter_name"] = forms.CharField(
                label=_("officials.forms_selfservice.reporter_name_label"),
                required=False,
                widget=BootstrapTextInput(),
            )
            self.fields["official_id"] = forms.IntegerField(
                label=_("officials.forms_selfservice.official_id_label"),
                required=False,
                min_value=1,
                widget=BootstrapNumberInput(),
            )
            if self.instance.pk:
                self.fields["notification_date"].initial = (
                    self.instance.notification_date
                )
                self.fields["reporter_name"].initial = self.instance.reporter_name
                self.fields["official_id"].initial = self.instance.official_id

    def clean_date(self):
        value = self.cleaned_data.get("date")
        if value and value > date.today():
            raise forms.ValidationError(_("officials.forms_selfservice.date_in_future"))
        return value

    def clean_halftime_duration(self):
        value = self.cleaned_data.get("halftime_duration")
        if value is not None and not 5 <= value <= 35:
            raise forms.ValidationError(
                _("officials.forms_selfservice.halftime_duration_invalid")
            )
        return value

    def clean(self):
        cleaned = super().clean()
        # An omitted Meldedatum means "unchanged", not "clear it" - the
        # column is not nullable.
        if self.staff and cleaned.get("notification_date") is None and self.instance.pk:
            cleaned["notification_date"] = self.instance.notification_date
        return cleaned

    def save(self, commit=True):
        # ``notification_date``/``reporter_name`` are staff-only fields added
        # in __init__, i.e. not part of Meta.fields, so ModelForm's
        # construct_instance would drop them; write them by hand.
        entry = super().save(commit=False)
        if self.staff:
            entry.notification_date = (
                self.cleaned_data.get("notification_date")
                or self.instance.notification_date
            )
            entry.reporter_name = self.cleaned_data.get("reporter_name") or ""
        if commit:
            entry.save()
        return entry


def _external_identity(data: dict) -> tuple:
    """The same identity key the staff import uses for duplicate detection."""
    association = data.get("association")
    return (
        data.get("date"),
        data.get("position"),
        association.pk if association else None,
        data.get("number_games"),
    )


class ExternalGameFormSetBase(forms.BaseFormSet):
    """Reject repeated external games within one submission and against the
    target official's existing entries, the same way the staff import does."""

    def __init__(self, *args, official_id=None, **kwargs):
        self.official_id = official_id
        super().__init__(*args, **kwargs)

    def clean(self):
        super().clean()
        keys = [
            _external_identity(form.cleaned_data)
            for form in self.forms
            if form.has_changed() and not form.errors and form.cleaned_data
        ]
        if len(keys) != len(set(keys)):
            raise forms.ValidationError(_("officials.forms_selfservice.duplicate_rows"))
        if self.official_id and keys:
            existing = set(
                OfficialExternalGames.objects.filter(
                    official_id=self.official_id,
                    date__in=[key[0] for key in keys if key[0]],
                ).values_list("date", "position", "association_id", "number_games")
            )
            if existing.intersection(keys):
                raise forms.ValidationError(
                    _("officials.forms_selfservice.duplicate_entry")
                )


ExternalGameFormSet = forms.formset_factory(
    ExternalGameForm, formset=ExternalGameFormSetBase, extra=1
)
