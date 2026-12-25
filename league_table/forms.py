from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from gamedays.models import Gameday, Season
from gamedays.service.season import current_season
from league_table.models import LeagueSeasonConfig, OverrideOfficialGamedaySetting


def derived_current_season(league):
    """The newest season with an SLT row for ``league``, ignoring any override.

    The override may only move this forward; clearing it (or deleting its row)
    moves the league back to this answer, which is exactly the rollback D10
    forbids once the override is ahead.
    """
    return (
        Season.objects.filter(seasonleagueteam__league_id=league.pk)
        .order_by("-slug")
        .first()
    )


class LeagueSeasonConfigForm(forms.ModelForm):
    """The league/season config, with the D10 current-season override (R4-3).

    ``current_for_league`` is not a number the admin types: a checkbox says
    "this row names the league's current season". It is forward only: never to
    a season older than the derived one (or than the row that overrides it
    today), so the current season cannot be rolled back.
    """

    is_current = forms.BooleanField(
        required=False,
        label=_("Aktuelle Saison dieser Liga"),
        help_text=_(
            "Überschreibt die abgeleitete aktuelle Saison (die neueste Saison "
            "mit einer Teamzuordnung). Nur vorwärts, nie auf eine ältere Saison."
        ),
    )

    class Meta:
        model = LeagueSeasonConfig
        exclude = ("current_for_league",)
        # on the form, not the model: a help text there needs a migration
        help_texts = {
            "leagues_for_league_points": _(
                "league_table.config.leagues_for_league_points_help"
            ),
        }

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
            # clearing a forward override would move the current season back
            instance = self.instance
            if instance.pk and instance.current_for_league is not None:
                derived = derived_current_season(instance.league)
                if derived is not None and instance.season.slug > derived.slug:
                    raise ValidationError(
                        _(
                            "Diese Zeile setzt die aktuelle Saison vor die "
                            "abgeleitete Saison; das Häkchen kann nicht entfernt "
                            "werden (D10: nur vorwärts)."
                        )
                    )
            return cleaned
        # the instance's FKs may be unset on an add form; read the ids so a
        # missing field is the validation error below, not a descriptor error
        league = cleaned.get("league") or (
            self.instance.league if self.instance.league_id else None
        )
        season = cleaned.get("season") or (
            self.instance.season if self.instance.season_id else None
        )
        if league is None or season is None:
            raise ValidationError(
                _("Für die aktuelle Saison werden Liga und Saison benötigt.")
            )
        other = (
            LeagueSeasonConfig.objects.filter(current_for_league=league.pk)
            .exclude(pk=self.instance.pk)
            .first()
        )
        if other is not None:
            raise ValidationError(
                _(
                    "Die Saison %(season)s ist bereits als aktuelle Saison "
                    "von %(league)s markiert. Entferne dort zuerst das Häkchen."
                )
                % {"season": other.season.name, "league": league.name}
            )
        derived = current_season(league)
        if derived is not None and season.slug < derived.slug:
            raise ValidationError(
                _(
                    "Die aktuelle Saison von %(league)s kann nur vorwärts "
                    "gesetzt werden, nicht auf %(season)s (aktuell: "
                    "%(current)s)."
                )
                % {
                    "league": league.name,
                    "season": season.name,
                    "current": derived.name,
                }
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
