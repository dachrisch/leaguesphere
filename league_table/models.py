from django.db import models
from django.utils.translation import gettext_lazy as _

from gamedays.models import League, Season, Gameday, Team
from league_table.service.leaguetable_settings import SHOW_PLAYER_NAMES, TOP_N_PLAYER


class LeagueGroup(models.Model):
    league = models.ForeignKey(
        League, on_delete=models.CASCADE, related_name="groups_league"
    )
    season = models.ForeignKey(
        Season, on_delete=models.CASCADE, related_name="groups_season"
    )
    name = models.CharField(max_length=50)

    def __str__(self):
        return f"{self.league.name} - {self.name}"

    class Meta:
        verbose_name = _("Liga-Gruppe")
        verbose_name_plural = _("Liga-Gruppen")


class LeagueRuleset(models.Model):
    # Created by migration 0011 on every installation.
    SHARED_DEFAULT_NAME = "Standard Flag Tie Break Regeln"

    LEAGUE_POINT_FIELDS = [
        "points_win_same_league",
        "points_win_other_league",
        "points_draw_same_league",
        "points_draw_other_league",
        "max_points_same_league",
        "max_points_other_league",
    ]

    name = models.CharField(max_length=50, unique=True)
    # D22/D31 (R4-3): a league-owned ruleset. NULL is a shared default that
    # league admins only read; editing one gives the league its own copy.
    league = models.ForeignKey(
        League,
        on_delete=models.CASCADE,
        related_name="rulesets",
        null=True,
        blank=True,
        help_text=_(
            "Leer = geteilte Vorgabe (nur lesbar); eine Liga bearbeitet ihre eigene Kopie."
        ),
    )

    league_quotient_precision = models.PositiveSmallIntegerField(default=3)
    points_win_same_league = models.DecimalField(
        max_digits=4, decimal_places=2, default=1
    )
    points_win_other_league = models.DecimalField(
        max_digits=4, decimal_places=2, default=1
    )
    points_loss_same_league = models.DecimalField(
        max_digits=4, decimal_places=2, default=0
    )
    points_loss_other_league = models.DecimalField(
        max_digits=4, decimal_places=2, default=0
    )
    points_draw_same_league = models.DecimalField(
        max_digits=4, decimal_places=2, default=0.5
    )
    points_draw_other_league = models.DecimalField(
        max_digits=4, decimal_places=2, default=0.5
    )
    max_points_same_league = models.DecimalField(
        max_digits=4, decimal_places=2, default=1
    )
    max_points_other_league = models.DecimalField(
        max_digits=4, decimal_places=2, default=1
    )

    tie_break_steps = models.ManyToManyField(
        "TieBreakStep",
        through="LeagueRulesetTieBreak",
        related_name="rulesets",
    )

    @classmethod
    def shared_default(cls):
        """The ruleset of a league season that configures none.

        ``None`` when it was removed or has no ranking steps to rank by.
        """
        return (
            cls.objects.filter(
                name=cls.SHARED_DEFAULT_NAME,
                league__isnull=True,
                leaguerulesettiebreak__isnull=False,
            )
            .distinct()
            .first()
        )

    def league_points_map(self):
        return {
            field: float(getattr(self, field))
            for field in self.LEAGUE_POINT_FIELDS
            if getattr(self, field) is not None
        }

    def tie_break_order(self):
        """Return the tie-break order as a list of keys (used by the engine)."""
        return [
            {
                "key": league_ruleset_tiebreak.step.key,
                "is_ascending": league_ruleset_tiebreak.sort_order == "ascending",
            }
            for league_ruleset_tiebreak in self.leaguerulesettiebreak_set.select_related(
                "step"
            )
            .all()
            .order_by("order")
        ]

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = _("Liga-Regelwerk")
        verbose_name_plural = _("Liga-Regelwerke")


TIE_BREAK_CHOICES = [
    ("win_quotient", _("league_table.tiebreak.win_quotient")),
    ("win_points", _("league_table.tiebreak.win_points")),
    ("direct_wins", _("league_table.tiebreak.direct_wins")),
    ("direct_point_diff", _("league_table.tiebreak.direct_point_diff")),
    ("direct_points_scored", _("league_table.tiebreak.direct_points_scored")),
    ("overall_point_diff", _("league_table.tiebreak.overall_point_diff")),
    ("overall_points_scored", _("league_table.tiebreak.overall_points_scored")),
    ("name_ascending", _("league_table.tiebreak.name_ascending")),
]


class TieBreakStep(models.Model):
    key = models.CharField(
        max_length=50,
        choices=TIE_BREAK_CHOICES,
        unique=True,
    )
    label = models.CharField(max_length=100)

    def __str__(self):
        return self.label


class LeagueRulesetTieBreak(models.Model):
    ruleset = models.ForeignKey(LeagueRuleset, on_delete=models.CASCADE)
    step = models.ForeignKey(TieBreakStep, on_delete=models.CASCADE)
    order = models.PositiveIntegerField()
    sort_order = models.CharField(
        max_length=50,
        choices=[
            ("ascending", _("league_table.sort.ascending")),
            ("descending", _("league_table.sort.descending")),
        ],
        default="descending",
    )

    class Meta:
        unique_together = ("ruleset", "step")
        ordering = ["order"]

    def __str__(self):
        return f"{self.ruleset.name}: {self.order} - {self.step.label} ({self.get_sort_order_display()})"


class LeagueSeasonConfig(models.Model):
    league = models.ForeignKey(
        League, on_delete=models.CASCADE, related_name="config_league"
    )
    season = models.ForeignKey(
        Season, on_delete=models.CASCADE, related_name="config_season"
    )
    # D10 (R4-3): = league_id when this row names the league's current season,
    # else NULL. A plain unique constraint works on MariaDB, where a
    # conditional one is ignored (W036); NULLs never collide.
    current_for_league = models.PositiveIntegerField(
        null=True,
        blank=True,
        default=None,
        help_text=_(
            "= Liga-ID, wenn diese Zeile die aktuelle Saison der Liga festlegt."
        ),
    )
    ruleset = models.ForeignKey(LeagueRuleset, on_delete=models.SET_NULL, null=True)
    exclude_gamedays = models.ManyToManyField(
        Gameday,
        related_name="excluded_in_configs",
        blank=True,
    )
    team_point_adjustments = models.ManyToManyField(
        Team, through="TeamPointAdjustments"
    )

    leagues_for_league_points = models.ManyToManyField(
        League,
        blank=True,
        default=None,
    )

    group_by_leagues = models.BooleanField(default=False)

    allow_officials_to_register = models.BooleanField(
        help_text=_("league_table.config.allow_officials_register_help"),
        default=False,
    )
    # #3251: teams of this league+season may apply for a gameday that has an
    # application window. Off by default like allow_officials_to_register.
    allow_teams_to_apply = models.BooleanField(
        help_text=_("league_table.config.allow_teams_to_apply_help"),
        default=False,
    )
    officials_per_gameday_per_field = models.PositiveSmallIntegerField(
        help_text=_("league_table.config.officials_per_field_help"), default=0
    )
    officials_per_gameday_number = models.PositiveSmallIntegerField(
        help_text=_("league_table.config.officials_per_number_help"), default=0
    )

    check_officials_automatically = models.BooleanField(
        help_text=_("league_table.config.check_officials_help"),
        default=False,
    )
    min_officials_per_game = models.PositiveSmallIntegerField(
        help_text=_("league_table.config.min_officials_help"),
        default=0,
    )
    min_officials_f4_per_game = models.PositiveSmallIntegerField(
        help_text=_("league_table.config.min_officials_f4_help"),
        default=0,
    )
    min_officials_f3_per_game = models.PositiveSmallIntegerField(
        help_text=_("league_table.config.min_officials_f3_help"),
        default=0,
    )
    min_officials_f2_per_game = models.PositiveSmallIntegerField(
        help_text=_("league_table.config.min_officials_f2_help"),
        default=0,
    )
    min_officials_f1_per_game = models.PositiveSmallIntegerField(
        help_text=_("league_table.config.min_officials_f1_help"), default=0
    )

    show_player_names_in_season_statistics = models.BooleanField(
        help_text=_("league_table.config.show_names_season_help"),
        default=False,
    )

    top_n_players_in_season_statistics = models.PositiveSmallIntegerField(
        help_text=_("league_table.config.top_n_season_help"),
        default=10,
    )

    show_player_names_in_gameday_statistics = models.BooleanField(
        help_text=_("league_table.config.show_names_gameday_help"),
        default=False,
    )

    # F7 (#3203): the public ticker is a GDPR surface of its own. The name of a
    # player is only shown after the league actively opted in; while this is
    # false every public liveticker payload carries the jersey number alone.
    show_player_names_in_liveticker = models.BooleanField(
        help_text=_("league_table.config.show_names_liveticker_help"),
        default=False,
    )

    top_n_players_in_gameday_statistics = models.PositiveSmallIntegerField(
        help_text=_("league_table.config.top_n_gameday_help"),
        default=10,
    )

    staff_notification_email = models.EmailField(
        blank=True,
        default="",
        help_text=_(
            "Adresse der Liga-Organisation für Benachrichtigungen (z. B. Transfers). "
            "Leer = keine Benachrichtigung."
        ),
    )

    transfer_ban_gamedays = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        default=None,
        help_text=_(
            "Wechselsperre in Spieltagen (§60a). Leer = nächster Spieltag. "
            "Mindestens 1, bei männlichen Erwachsenen mindestens 3."
        ),
    )
    transfer_ban_gamedays_youth = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        default=None,
        help_text=_(
            "Verkürzte Wechselsperre für Jugendspieler (§60a). Leer = wie oben."
        ),
    )
    transfer_deadline = models.DateField(
        null=True,
        blank=True,
        default=None,
        help_text=_(
            "Wechselschluss (§60b): letzter Tag, an dem ein Transfer in dieser "
            "Saison abgeschlossen werden kann. Leer = kein Wechselschluss."
        ),
    )
    max_foreigner_marker_players = models.PositiveSmallIntegerField(
        default=3,
        verbose_name=_("Maximale A-Spieler pro Spielberichtsbogen"),
        help_text=_(
            "Höchstzahl an Spielern mit A-Kennzeichnung (§69) auf dem "
            "Spielberichtsbogen. Standard 3."
        ),
    )

    def league_points_league_ids(self) -> list[int]:
        """The leagues whose teams this table ranks; none chosen = its own."""
        chosen = self.leagues_for_league_points.values_list("pk", flat=True)
        return list(chosen) or [self.league_id]

    def effective_ruleset(self):
        """The configured ruleset, else the shared default one."""
        return self.ruleset or LeagueRuleset.shared_default()

    def get_gameday_statistic_settings(self):
        return {
            TOP_N_PLAYER: self.top_n_players_in_gameday_statistics,
            SHOW_PLAYER_NAMES: self.show_player_names_in_gameday_statistics,
        }

    def get_season_statistic_settings(self):
        return {
            TOP_N_PLAYER: self.top_n_players_in_season_statistics,
            SHOW_PLAYER_NAMES: self.show_player_names_in_season_statistics,
        }

    def get_team_point_adjustment_map(self):
        adjustments = TeamPointAdjustments.objects.filter(
            league_season_config=self
        ).select_related("team", "tie_step_for_sum_points")

        return [
            {
                "id": current_adjustment.team.pk,
                "name": current_adjustment.team.description,
                "points": current_adjustment.sum_points,
                "field": current_adjustment.tie_step_for_sum_points.key,
            }
            for current_adjustment in adjustments
        ]

    def get_excluded_gameday_ids(self):
        return list(self.exclude_gamedays.values_list("id", flat=True))

    def __str__(self):
        return f"{self.league.name} - {self.season.name} -> {self.ruleset.name if self.ruleset else 'Keine Konfiguration'}"

    class Meta:
        verbose_name = _("Liga-Saison-Konfiguration")
        verbose_name_plural = _("Liga-Saison-Konfigurationen")
        # Compliance checking (officials/service/officials_compliance_service.py)
        # and other config resolution look this up by (league, season) alone
        # and assume at most one row - without this constraint, a duplicate
        # would let whichever row the DB happens to return last silently win.
        constraints = [
            models.UniqueConstraint(
                fields=["league", "season"],
                name="unique_leagueseasonconfig_per_league_season",
            ),
            # D10 (R4-3): at most one override row per league. A plain unique
            # constraint: MariaDB ignores a conditional one (W036).
            models.UniqueConstraint(
                fields=["current_for_league"],
                name="unique_current_for_league",
            ),
            models.CheckConstraint(
                condition=models.Q(current_for_league__isnull=True)
                | models.Q(current_for_league=models.F("league")),
                name="current_for_league_matches_league",
            ),
        ]


class OverrideOfficialGamedaySetting(models.Model):
    league_season_config = models.ForeignKey(
        LeagueSeasonConfig, on_delete=models.CASCADE
    )
    gameday = models.OneToOneField(
        Gameday, on_delete=models.CASCADE, related_name="official_override"
    )
    allow_officials_to_register = models.BooleanField(
        help_text=_("league_table.override.allow_officials_register_help"),
        default=False,
    )
    officials_per_gameday_per_field = models.PositiveSmallIntegerField(
        help_text=_("league_table.override.officials_per_field_help"), default=0
    )
    officials_per_gameday_number = models.PositiveSmallIntegerField(
        help_text=_("league_table.override.officials_per_number_help"), default=0
    )

    def get_officials_per_gameday(self, number_of_fields: int):
        if not self.allow_officials_to_register:
            return 0
        if number_of_fields == 0:
            return self.officials_per_gameday_number
        return self.officials_per_gameday_per_field * number_of_fields

    def __str__(self):
        if not self.allow_officials_to_register:
            return f"{self.gameday}: Offiziellen-Anmeldung deaktiviert."
        return f"{self.gameday}: {self.officials_per_gameday_per_field if self.officials_per_gameday_per_field else self.officials_per_gameday_number} Offizielle"

    class Meta:
        verbose_name = _("Abweichende Offiziellen-Einstellung")
        verbose_name_plural = _("Abweichende Offiziellen-Einstellungen")


class TeamPointAdjustments(models.Model):
    league_season_config = models.ForeignKey(
        LeagueSeasonConfig, on_delete=models.CASCADE
    )
    team = models.ForeignKey(Team, on_delete=models.CASCADE)
    sum_points = models.DecimalField(max_digits=5, decimal_places=2)
    tie_step_for_sum_points = models.ForeignKey(TieBreakStep, on_delete=models.CASCADE)

    def __str__(self):
        return f"{self.team.description}: {self.sum_points} -> {self.tie_step_for_sum_points} ### {self.league_season_config}"

    class Meta:
        verbose_name = _("Team-Punktkorrektur")
        verbose_name_plural = _("Team-Punktkorrekturen")
