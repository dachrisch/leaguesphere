from dataclasses import dataclass

from dal import autocomplete
from django import forms
from django.contrib.auth.models import User
from django.db.models import Q
from django.forms import (
    modelformset_factory,
    BaseFormSet,
    formset_factory,
    inlineformset_factory,
)
from django.utils import timezone
from django.utils.text import slugify
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from gamedays.models import (
    Club,
    GamedayNotice,
    Season,
    League,
    Gameday,
    Gameinfo,
    Team,
    SeasonLeagueTeam,
    ResourceUrl,
)
from gamedays.service.club_visibility import dummy_club_q

SCHEDULE_CUSTOM_CHOICE_C = "CUSTOM"
SCHEDULE_MAP_GROUPS_C = "groups"
SCHEDULE_MAP_TEAMS_C = "teams"
SCHEDULE_CHOICES = (
    ("", gettext_lazy("gamedays.forms.select_placeholder")),
    (SCHEDULE_CUSTOM_CHOICE_C, gettext_lazy("gamedays.forms.schedule_custom")),
    ("3_1", gettext_lazy("gamedays.forms.schedule_3_1")),
    ("3_hinrunde_1", gettext_lazy("gamedays.forms.schedule_3_hinrunde_1")),
    ("4_1", gettext_lazy("gamedays.forms.schedule_4_1")),
    ("4_4spiele_1", gettext_lazy("gamedays.forms.schedule_4_4spiele_1")),
    ("4_final4_1", gettext_lazy("gamedays.forms.schedule_4_final4_1")),
    ("4_final4_day1", gettext_lazy("gamedays.forms.schedule_4_final4_day1")),
    ("4_final4_day2", gettext_lazy("gamedays.forms.schedule_4_final4_day2")),
    ("4_3_final8_day2", gettext_lazy("gamedays.forms.schedule_4_3_final8_day2")),
    ("5_2", gettext_lazy("gamedays.forms.schedule_5_2")),
    ("5_dfflf_2", gettext_lazy("gamedays.forms.schedule_5_dfflf_2")),
    ("5_dffl1_2", gettext_lazy("gamedays.forms.schedule_5_dffl1_2")),
    ("6_2", gettext_lazy("gamedays.forms.schedule_6_2")),
    # ("7_2", "7 Teams 2 Gruppen 2 Feldern"), -> kein Ranking für diesen Spielplan
    ("8_2", gettext_lazy("gamedays.forms.schedule_8_2")),
    ("8_vfpd_2", gettext_lazy("gamedays.forms.schedule_8_vfpd_2")),
    ("8_doublevictory_2", gettext_lazy("gamedays.forms.schedule_8_doublevictory_2")),
    # ("8_final8_3", "8 Teams 2 Gruppen 3 Felder - PD direkt - PO ab HF (Final8)"),
    # ("8_final8_2026", "8 Teams 2 Gruppen 2 Felder - keine PD - PO ab HF (Final8 2026)"),
    (
        "8_2_final8_day1",
        gettext_lazy("gamedays.forms.schedule_8_2_final8_day1"),
    ),
    (
        "8_doublevictory_2",
        gettext_lazy("gamedays.forms.schedule_8_doublevictory_2_short"),
    ),
    ("8_3", gettext_lazy("gamedays.forms.schedule_8_3")),
    ("9_2", gettext_lazy("gamedays.forms.schedule_9_2")),
    ("9_3", gettext_lazy("gamedays.forms.schedule_9_3")),
    # Spielpläne deaktiviert, weil erst einmal nicht mehr gebraucht werden
    # ("2_1", "2 Teams 1 Feld"),
    # ("6_oneDivision_2", "DFFL 7er Division"),
    # ("7_oneDivision_2", "DFFL 8er Division"),
    # ("6_sfl_2", "SFL - 3x3 Conference"),
    # ("7_sfl_2", "7 Teams 1 Gruppe 2 Felder - 3x4 Conference"),
    # ("9_groupfinals_2", "9 Teams 3 Gruppen 2 Felder mit Gruppen Finale"),
    # ("11_3", "11 Teams 3 Felder"), -> kein Ranking
)


SCHEDULE_MAP = {
    "3_1": {
        "name": gettext_lazy("gamedays.forms.schedule_3_1"),
        "fields": 1,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 3}],
    },
    "3_hinrunde_1": {
        "name": gettext_lazy("gamedays.forms.schedule_3_hinrunde_1"),
        "fields": 1,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 3}],
    },
    "4_1": {
        "name": gettext_lazy("gamedays.forms.schedule_4_1"),
        "fields": 1,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 4}],
    },
    "4_4spiele_1": {
        "name": gettext_lazy("gamedays.forms.schedule_4_4spiele_1"),
        "fields": 1,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 4}],
    },
    "4_final4_1": {
        "name": gettext_lazy("gamedays.forms.schedule_4_final4_1"),
        "fields": 1,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 4}],
    },
    "5_dffl1_2": {
        "name": gettext_lazy("gamedays.forms.schedule_5_dffl1_2"),
        "fields": 2,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 5}],
    },
    "5_2": {
        "name": gettext_lazy("gamedays.forms.schedule_5_2"),
        "fields": 2,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 5}],
    },
    "6_2": {
        "name": gettext_lazy("gamedays.forms.schedule_6_2"),
        "fields": 2,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 3}, {SCHEDULE_MAP_TEAMS_C: 3}],
    },
    "7_2": {
        "name": gettext_lazy("gamedays.forms.schedule_name_7_2"),
        "fields": 2,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 4}, {SCHEDULE_MAP_TEAMS_C: 3}],
    },
    "8_2": {
        "name": gettext_lazy("gamedays.forms.schedule_8_2"),
        "fields": 2,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 4}, {SCHEDULE_MAP_TEAMS_C: 4}],
    },
    "8_vfpd_2": {
        "name": gettext_lazy("gamedays.forms.schedule_8_vfpd_2"),
        "fields": 2,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 8}],
    },
    "8_doublevictory_2": {
        "name": gettext_lazy("gamedays.forms.schedule_8_doublevictory_2"),
        "fields": 2,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 8}],
    },
    "8_3": {
        "name": gettext_lazy("gamedays.forms.schedule_8_3"),
        "fields": 3,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 4}, {SCHEDULE_MAP_TEAMS_C: 4}],
    },
    "9_2": {
        "name": gettext_lazy("gamedays.forms.schedule_9_2"),
        "fields": 2,
        SCHEDULE_MAP_GROUPS_C: [
            {SCHEDULE_MAP_TEAMS_C: 3},
            {SCHEDULE_MAP_TEAMS_C: 3},
            {SCHEDULE_MAP_TEAMS_C: 3},
        ],
    },
    "9_groupfinals_2": {
        "name": gettext_lazy("gamedays.forms.schedule_name_9_groupfinals_2"),
        "fields": 2,
        SCHEDULE_MAP_GROUPS_C: [
            {SCHEDULE_MAP_TEAMS_C: 3},
            {SCHEDULE_MAP_TEAMS_C: 3},
            {SCHEDULE_MAP_TEAMS_C: 3},
        ],
    },
    "9_3": {
        "name": gettext_lazy("gamedays.forms.schedule_9_3"),
        "fields": 3,
        SCHEDULE_MAP_GROUPS_C: [
            {SCHEDULE_MAP_TEAMS_C: 3},
            {SCHEDULE_MAP_TEAMS_C: 3},
            {SCHEDULE_MAP_TEAMS_C: 3},
        ],
    },
    "5_dfflf_2": {
        "name": gettext_lazy("gamedays.forms.schedule_5_dfflf_2"),
        "fields": 2,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 5}],
    },
    "8_final8_3": {
        "name": gettext_lazy("gamedays.forms.schedule_name_8_final8_3"),
        "fields": 3,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 4}, {SCHEDULE_MAP_TEAMS_C: 4}],
    },
    "8_2_final8_day1": {
        "name": gettext_lazy("gamedays.forms.schedule_8_2_final8_day1"),
        "fields": 2,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 4}, {SCHEDULE_MAP_TEAMS_C: 4}],
    },
    "4_3_final8_day2": {
        "name": gettext_lazy("gamedays.forms.schedule_4_3_final8_day2"),
        "fields": 3,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 2}, {SCHEDULE_MAP_TEAMS_C: 2}],
    },
    "4_final4_day1": {
        "name": gettext_lazy("gamedays.forms.schedule_4_final4_day1"),
        "fields": 2,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 4}],
    },
    "4_final4_day2": {
        "name": gettext_lazy("gamedays.forms.schedule_4_final4_day2"),
        "fields": 1,
        SCHEDULE_MAP_GROUPS_C: [{SCHEDULE_MAP_TEAMS_C: 4}],
    },
}


FORM_CONTROL = {"class": "form-control"}
FORM_CONTROL_AUTO = {**FORM_CONTROL, "style": "width: auto"}
FORM_CONTROL_REQUIRED_TRUE = {**FORM_CONTROL, "required": True}

ResourceUrlFormSet = inlineformset_factory(
    Gameday,
    ResourceUrl,
    fields=["url", "description"],
    labels={
        "url": gettext_lazy("gamedays.forms.link_url_label"),
        "description": gettext_lazy("gamedays.forms.link_description_label"),
    },
    widgets={
        "url": forms.URLInput(attrs=FORM_CONTROL),
        "description": forms.TextInput(attrs=FORM_CONTROL),
    },
    extra=1,  # how many empty rows to show by default
    can_delete=True,  # lets users remove existing URLs
)


@dataclass
class GamedayFormContext:
    author: User | None = None
    init_format: bool = False


class GamedayForm(forms.ModelForm):
    name = forms.CharField(
        label=gettext_lazy("gamedays.forms.name_label"), max_length=100
    )
    season = forms.ModelChoiceField(
        label=gettext_lazy("gamedays.forms.season_label"), queryset=Season.objects.all()
    )
    league = forms.ModelChoiceField(
        label=gettext_lazy("gamedays.forms.league_label"),
        queryset=League.objects.all(),
        empty_label=gettext_lazy("gamedays.forms.select_placeholder"),
    )
    address = forms.CharField(
        label=gettext_lazy("gamedays.forms.address_label"),
        required=False,
        help_text=gettext_lazy("gamedays.forms.address_venue_help"),
        widget=forms.TextInput(attrs=FORM_CONTROL),
    )
    venue = forms.ModelChoiceField(
        queryset=Club.objects.all(),
        required=False,
        label=gettext_lazy("gamedays.forms.venue_label"),
        widget=forms.Select(attrs=FORM_CONTROL),
    )

    class Meta:
        model = Gameday
        fields = [
            "name",
            "season",
            "league",
            "date",
            "start",
            "address",
            "venue",
            "application_opens_at",
            "application_closes_at",
            "allow_teams_to_apply_override",
        ]
        labels = {
            "date": gettext_lazy("gamedays.forms.date_label"),
            "start": gettext_lazy("gamedays.forms.start_label"),
            "application_opens_at": gettext_lazy(
                "gamedays.forms.application_opens_label"
            ),
            "application_closes_at": gettext_lazy(
                "gamedays.forms.application_closes_label"
            ),
            "allow_teams_to_apply_override": gettext_lazy(
                "gamedays.forms.allow_teams_to_apply_label"
            ),
        }
        widgets = {
            "date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "start": forms.TimeInput(
                format="%H:%M", attrs={"type": "time", "value": "10:00"}
            ),
            "application_opens_at": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={"type": "datetime-local"},
            ),
            "application_closes_at": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={"type": "datetime-local"},
            ),
        }

    def clean(self):
        cleaned = super().clean()
        opens = cleaned.get("application_opens_at")
        closes = cleaned.get("application_closes_at")
        if opens and closes and closes <= opens:
            raise forms.ValidationError(_("gamedays.forms.application_window_invalid"))
        return cleaned

    def __init__(self, *args, context: GamedayFormContext | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.context = context or GamedayFormContext(init_format=False, author=None)
        # the dummy club is no venue; a stored one stays valid, so editing works
        self.fields["venue"].queryset = Club.objects.filter(
            ~dummy_club_q() | Q(pk=self.instance.venue_id)
        )
        last_season = Season.objects.last()
        if last_season:
            self.fields["season"].initial = last_season.id

    def save(self, commit=True):
        is_new = self.instance.pk is None
        gameday = super().save(commit=False)
        gameday.author = self.context.author
        if self.context.init_format:
            gameday.format = "INITIAL_EMPTY"
        if is_new:
            # Legacy gamedays have no draft/design phase -- unlike the visual
            # Designer, this form creates a fully-specified gameday in one
            # submission, so it should be live immediately rather than
            # inheriting the model's DRAFT default.
            gameday.status = Gameday.STATUS_PUBLISHED
            gameday.published_at = timezone.now()
        if commit:
            gameday.save()
        return gameday


class GamedayNoticeForm(forms.ModelForm):
    """The public notice / cancellation of a gameday (staff edit page).

    An empty message clears an info notice; a cancellation without text gets
    a default wording so the public banner is never blank, so an existing
    cancellation is removed with the explicit "Hinweis entfernen" control.
    """

    clear = forms.BooleanField(
        label=gettext_lazy("Hinweis entfernen"), required=False, initial=False
    )

    class Meta:
        model = GamedayNotice
        fields = ["kind", "message"]
        labels = {"kind": "Art", "message": "Hinweis"}
        widgets = {
            "kind": forms.Select(attrs=FORM_CONTROL),
            "message": forms.Textarea(
                attrs={
                    "rows": 2,
                    "maxlength": GamedayNotice.MESSAGE_MAX_LENGTH,
                    **FORM_CONTROL,
                }
            ),
        }

    def clean_message(self):
        return (self.cleaned_data.get("message") or "").strip()

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("clear"):
            cleaned["message"] = ""
        elif cleaned.get("kind") == GamedayNotice.KIND_CANCEL and not cleaned.get(
            "message"
        ):
            cleaned["message"] = "Spieltag abgesagt"
        return cleaned


class GamedayGaminfoFieldsAndGroupsForm(forms.Form):
    FORMAT_C = "format"
    NUMBER_FIELDS_C = "number_fields"
    GROUP_NAMES_C = "group_names"
    NUMBER_GROUPS_C = "number_groups"

    number_groups = forms.IntegerField(
        label=gettext_lazy("gamedays.forms.number_groups_label"),
        required=False,
        widget=forms.NumberInput(attrs=FORM_CONTROL_REQUIRED_TRUE),
    )
    group_names = forms.MultipleChoiceField(
        choices=(),
        label=gettext_lazy("gamedays.forms.group_names_label"),
        required=False,
        widget=forms.SelectMultiple(attrs=FORM_CONTROL_REQUIRED_TRUE),
    )
    number_fields = forms.IntegerField(
        label=gettext_lazy("gamedays.forms.number_fields_label"),
        required=True,
        widget=forms.NumberInput(attrs=FORM_CONTROL_REQUIRED_TRUE),
    )
    format = forms.ChoiceField(
        choices=SCHEDULE_CHOICES,
        label=gettext_lazy("gamedays.forms.schedule_format_label"),
        widget=forms.Select(attrs=FORM_CONTROL_REQUIRED_TRUE),
    )

    def clean(self):
        cleaned = super().clean()
        names = cleaned.get(self.GROUP_NAMES_C)
        groups = SCHEDULE_MAP.get(cleaned.get(self.FORMAT_C), {}).get(
            SCHEDULE_MAP_GROUPS_C
        )
        if names and groups and len(names) != len(groups):
            self.add_error(
                self.GROUP_NAMES_C,
                _("gamedays.forms.exact_group_count") % {"count": len(groups)},
            )
        return cleaned


class GamedayFormatBaseFormSet(BaseFormSet):
    def __init__(self, *args, needed_teams_list=None, **kwargs):
        self.needed_teams_list = needed_teams_list or []
        super().__init__(*args, **kwargs)

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        seen = set()
        for form in self.forms:
            for team in form.cleaned_data.get(GamedayFormatForm.GROUP_C) or []:
                if team.pk in seen:
                    raise forms.ValidationError(
                        _("gamedays.forms.team_in_two_groups")
                        % {"team": team.description}
                    )
                seen.add(team.pk)

    def get_form_kwargs(self, index):
        kwargs = super().get_form_kwargs(index)
        if index < len(self.needed_teams_list):
            kwargs["needed_teams"] = self.needed_teams_list[index]
        return kwargs


class GamedayFormatForm(forms.Form):
    GROUP_C = "group"
    LEAGUE_GROUP_C = "league_group"
    GROUP_NAME_C = "group_name"
    group = forms.ModelMultipleChoiceField(
        label=gettext_lazy("gamedays.forms.group_label"),
        queryset=Team.objects.all(),
        required=True,
        widget=autocomplete.ModelSelect2Multiple(
            url="/dal/team", attrs={"required": True, **FORM_CONTROL_AUTO}
        ),
    )
    league_group = forms.IntegerField(widget=forms.HiddenInput(), required=False)
    group_name = forms.CharField(widget=forms.HiddenInput(), required=False)

    def __init__(self, *args, needed_teams=0, **kwargs):
        super().__init__(*args, **kwargs)
        if needed_teams is not None:
            self.needed_teams = needed_teams

    def clean(self):
        cleaned = super().clean()
        group = cleaned.get(self.GROUP_C)

        # Preserve selection order
        raw_order = self.data.getlist(self.add_prefix(self.GROUP_C))
        if raw_order:
            id_to_team = {str(team.id): team for team in cleaned[self.GROUP_C]}
            ordered_teams = [id_to_team[pk] for pk in raw_order if pk in id_to_team]
            cleaned[self.GROUP_C] = ordered_teams

        if group and len(group) != self.needed_teams:
            self.add_error(
                f"{self.GROUP_C}",
                _("gamedays.forms.exact_team_count") % {"count": self.needed_teams},
            )
        return cleaned


def get_gameday_format_formset(extra, needed_teams_list, data=None, prefix=None):
    FormSetClass = formset_factory(
        form=GamedayFormatForm, formset=GamedayFormatBaseFormSet, extra=extra
    )
    return FormSetClass(data=data, prefix=prefix, needed_teams_list=needed_teams_list)


class ModelSelect2(autocomplete.ModelSelect2):
    """The team picker, drawn without a query for teams the page has loaded.

    The widget looks its selected team up again to print the name; a schedule
    has three pickers per game.
    """

    known_teams: dict[str, str] = {}

    def filter_choices_to_render(self, selected_choices):
        if all(pk in self.known_teams for pk in selected_choices):
            empty = [("", self.choices.field.empty_label)]
            self.choices = empty + [
                (pk, self.known_teams[pk]) for pk in selected_choices
            ]
        else:
            super().filter_choices_to_render(selected_choices)


# Far above any flag football half; the columns end at 32767.
MAX_HALF_SCORE = 999


def time_with_seconds() -> forms.TimeInput:
    """A time input for a stored time with microseconds, which a browser
    refuses to show: it sent the field back empty and the save cleared it."""
    return forms.TimeInput(
        format="%H:%M:%S", attrs={**FORM_CONTROL, "type": "time", "step": "1"}
    )


class GameinfoForm(forms.ModelForm):
    home = forms.ModelChoiceField(
        label="",
        queryset=Team.objects.all(),
        widget=ModelSelect2(url="/dal/team"),
        required=True,
    )
    fh_home = forms.IntegerField(
        min_value=0,
        max_value=MAX_HALF_SCORE,
        required=False,
        label="",
        widget=forms.NumberInput(
            attrs={
                **FORM_CONTROL,
                "aria-label": gettext_lazy("gamedays.forms.points_first_half_home"),
            }
        ),
    )
    sh_home = forms.IntegerField(
        min_value=0,
        max_value=MAX_HALF_SCORE,
        required=False,
        label="",
        widget=forms.NumberInput(
            attrs={
                **FORM_CONTROL,
                "aria-label": gettext_lazy("gamedays.forms.points_second_half_home"),
            }
        ),
    )
    away = forms.ModelChoiceField(
        label="",
        queryset=Team.objects.all(),
        widget=ModelSelect2(url="/dal/team"),
        required=True,
    )
    fh_away = forms.IntegerField(
        min_value=0,
        max_value=MAX_HALF_SCORE,
        required=False,
        label="",
        widget=forms.NumberInput(
            attrs={
                **FORM_CONTROL,
                "aria-label": gettext_lazy("gamedays.forms.points_first_half_away"),
            }
        ),
    )
    sh_away = forms.IntegerField(
        min_value=0,
        max_value=MAX_HALF_SCORE,
        required=False,
        label="",
        widget=forms.NumberInput(
            attrs={
                **FORM_CONTROL,
                "aria-label": gettext_lazy("gamedays.forms.points_second_half_away"),
            }
        ),
    )
    field = forms.ChoiceField(
        choices=(),
        label="",
        required=True,
        initial="",
        widget=forms.Select(attrs=FORM_CONTROL_AUTO),
    )
    standing = forms.ChoiceField(
        choices=(),
        required=True,
        initial="",
        label="",
        widget=forms.Select(attrs=FORM_CONTROL_AUTO),
    )
    stage = forms.CharField(
        label="",
        required=True,
        initial="Hauptrunde",
        widget=forms.TextInput(
            attrs={"class": "form-control", "style": "width: 110px"}
        ),
    )
    officials = forms.ModelChoiceField(
        label="",
        queryset=Team.objects.all(),
        widget=ModelSelect2(url="/dal/team"),
        required=True,
    )

    class Meta:
        model = Gameinfo
        fields = [
            "scheduled",
            "field",
            "officials",
            "stage",
            "status",
            "gameStarted",
            "gameHalftime",
            "gameFinished",
        ]
        widgets = {
            "scheduled": forms.TimeInput(
                attrs={"class": "form-control", "type": "time"}
            ),
            "status": forms.Select(
                choices=(
                    ("Geplant", gettext_lazy("gamedays.forms.game_status_planned")),
                    (
                        "1. Halbzeit",
                        gettext_lazy("gamedays.forms.game_status_first_half"),
                    ),
                    (
                        "2. Halbzeit",
                        gettext_lazy("gamedays.forms.game_status_second_half"),
                    ),
                    ("beendet", gettext_lazy("gamedays.forms.game_status_finished")),
                ),
                attrs=FORM_CONTROL_AUTO,
            ),
            "gameStarted": time_with_seconds(),
            "gameHalftime": time_with_seconds(),
            "gameFinished": time_with_seconds(),
        }

    def __init__(
        self, *args, group_choices=None, field_choices=None, teams=None, **kwargs
    ):
        super().__init__(*args, **kwargs)
        for name in ("home", "away", "officials"):
            self.fields[name].widget.known_teams = teams or {}
        self._set_empty_labels()
        self._set_choices(group_choices, field_choices)
        if self.instance.pk:
            self._initialize_from_instance()

    def _set_empty_labels(self):
        for name in self.Meta.fields:
            self.fields[name].label = ""

    def _set_choices(self, group_choices, field_choices):
        if group_choices is not None:
            self.fields["standing"].choices = self._add_placeholder(group_choices)
        if field_choices is not None:
            self.fields["field"].choices = self._add_placeholder(field_choices)

    def _initialize_from_instance(self):
        # ``all()`` reads the results the page prefetched for every game
        results = sorted(self.instance.gameresult_set.all(), key=lambda r: r.pk)
        home_result = next((r for r in results if r.isHome), None)
        away_result = next((r for r in results if not r.isHome), None)

        self.fields["standing"].initial = (
            self.instance.league_group_id or self.instance.standing
        )
        # a choice is text: compared with the number, every row looked changed
        self.initial["field"] = str(self.instance.field)
        if home_result:
            self.fields["home"].initial = home_result.team
            self.fields["fh_home"].initial = home_result.fh
            self.fields["sh_home"].initial = home_result.sh
        if away_result:
            self.fields["away"].initial = away_result.team
            self.fields["fh_away"].initial = away_result.fh
            self.fields["sh_away"].initial = away_result.sh

    # noinspection PyMethodMayBeStatic
    def _add_placeholder(
        self,
        choices,
        placeholder=gettext_lazy("gamedays.forms.select_placeholder"),
    ):
        if not choices:
            return [("", placeholder)]
        return (
            [("", placeholder)] + list(choices) if len(choices) > 1 else list(choices)
        )


def schedule_group_choices(games) -> list:
    """The groups of a schedule, in its order (a set changed it per worker)."""
    return list(
        dict.fromkeys(
            (
                (game.league_group.id, game.league_group.name)
                if game.league_group
                else (game.standing, game.standing)
            )
            for game in sorted(games, key=lambda game: game.pk)
            if game.league_group or game.standing
        )
    )


def schedule_team_names(games) -> dict[str, str]:
    """``{pk: name}`` of every team in the games, from their loaded relations."""
    teams = {game.officials for game in games} | {
        result.team
        for game in games
        for result in game.gameresult_set.all()
        if result.team is not None
    }
    return {str(team.pk): str(team) for team in teams}


def get_gameinfo_formset(extra=0):
    return modelformset_factory(
        Gameinfo,
        form=GameinfoForm,
        extra=extra,
        can_delete=True,
        validate_min=True,
        min_num=1,
    )


class SeasonForm(forms.ModelForm):
    """Name-only season form; the slug is derived and must not collide.

    The slug is only derived on create: a rename keeps the existing slug so
    links that already point at the season keep working.
    """

    class Meta:
        model = Season
        fields = ["name"]
        widgets = {"name": forms.TextInput(attrs={"class": "form-control"})}

    def clean(self):
        cleaned_data = super().clean()
        name = (cleaned_data.get("name") or "").strip()
        if not name:
            raise forms.ValidationError(_("gamedays.forms.season_name_required"))
        cleaned_data["name"] = name

        if self.instance.pk is None:
            slug = slugify(name)
            if not slug:
                raise forms.ValidationError(_("gamedays.forms.season_slug_impossible"))
            existing = Season.objects.filter(slug=slug).first()
            if existing is not None:
                raise forms.ValidationError(
                    _("gamedays.forms.season_slug_taken")
                    % {"slug": slug, "name": existing.name}
                )
        return cleaned_data


class SeasonLeagueTeamForm(forms.ModelForm):
    class Meta:
        model = SeasonLeagueTeam
        fields = "__all__"
        widgets = {"teams": autocomplete.ModelSelect2Multiple(url="/dal/team")}

    def clean(self):
        """Duplicate (season, league) rows cannot be created through the UI.

        The database refuses them too (``unique_season_league_team``, R2-1);
        this check turns that into a form error instead of a 500.
        """
        cleaned_data = super().clean()
        season = cleaned_data.get("season") or getattr(self.instance, "season", None)
        league = cleaned_data.get("league") or getattr(self.instance, "league", None)
        if season is None or league is None:
            return cleaned_data

        duplicates = SeasonLeagueTeam.objects.filter(season=season, league=league)
        if self.instance.pk is not None:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError(
                _("gamedays.forms.season_league_duplicate")
                % {"league": league.name, "season": season.name}
            )
        return cleaned_data


class SeasonLeagueTeamAssignForm(forms.Form):
    teams = forms.ModelMultipleChoiceField(
        queryset=Team.objects.all(),
        required=False,
        label=gettext_lazy("gamedays.forms.teams_label"),
    )
