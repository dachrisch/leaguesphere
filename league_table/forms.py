from django import forms
from django.core.exceptions import ValidationError

from gamedays.models import Gameday
from gamedays.service.season import current_season
from league_table.models import LeagueSeasonConfig, OverrideOfficialGamedaySetting


class LeagueSeasonConfigForm(forms.ModelForm):
    """The league/season config, with the D10 current-season override (R4-3).

    ``current_for_league`` is not a number the admin types: a checkbox says
    "this row names the league's current season". It is forward only: never to
    a season older than the derived one (or than the row that overrides it
    today), so the current season cannot be rolled back.
    """

    is_current = forms.BooleanField(
        required=False,
        label="Aktuelle Saison dieser Liga",
        help_text=(
            "Überschreibt die abgeleitete aktuelle Saison (die neueste Saison "
            "mit einer Teamzuordnung). Nur vorwärts, nie auf eine ältere Saison."
        ),
    )

    class Meta:
        model = LeagueSeasonConfig
        exclude = ("current_for_league",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["is_current"].initial = (
                self.instance.current_for_league == self.instance.league_id
            )
        if self.instance and self.instance.season_id:
            self.fields["exclude_gamedays"].queryset = Gameday.objects.filter(
                season=self.instance.season, league=self.instance.league
            )

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("is_current"):
            return cleaned
        league = cleaned.get("league") or self.instance.league
        season = cleaned.get("season") or self.instance.season
        if league is None or season is None:
            raise ValidationError(
                "Für die aktuelle Saison werden Liga und Saison benötigt."
            )
        other = (
            LeagueSeasonConfig.objects.filter(current_for_league=league.pk)
            .exclude(pk=self.instance.pk)
            .first()
        )
        if other is not None:
            raise ValidationError(
                f"Die Saison {other.season.name} ist bereits als aktuelle Saison "
                f"von {league.name} markiert. Entferne dort zuerst das Häkchen."
            )
        derived = current_season(league)
        if derived is not None and season.slug < derived.slug:
            raise ValidationError(
                f"Die aktuelle Saison von {league.name} kann nur vorwärts "
                f"gesetzt werden, nicht auf {season.name} (aktuell: "
                f"{derived.name})."
            )
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.current_for_league = (
            instance.league_id if self.cleaned_data.get("is_current") else None
        )
        if commit:
            instance.save()
            self.save_m2m()
        return instance


class OverrideOfficialGamedaySettingForm(forms.ModelForm):
    class Meta:
        model = OverrideOfficialGamedaySetting
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance: OverrideOfficialGamedaySetting
        if self.instance and self.instance.league_season_config_id:
            self.fields["gameday"].queryset = Gameday.objects.filter(
                season=self.instance.league_season_config.season,
                league=self.instance.league_season_config.league,
            )
