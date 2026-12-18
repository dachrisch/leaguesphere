"""The league/season config form (R4-3): D10's forward-only override.

Branch coverage for the form lives here because ``league_table`` is the
python-gamedays shard; the /league-admin/ page tests live in ``access`` and do
not count for this shard's gate.
"""

from django.test import TestCase

from gamedays.models import League, Season, SeasonLeagueTeam, Team
from league_table.forms import LeagueSeasonConfigForm
from league_table.models import LeagueSeasonConfig


class FormBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.s25 = Season.objects.create(name="2025")
        cls.s27 = Season.objects.create(name="2027")
        cls.league = League.objects.create(name="L")
        cls.team = Team.objects.create(name="T", description="t", location="x")

    def data(self, config, is_current=None, season=None, league=None):
        data = {
            "league": (league or config.league).pk,
            "season": (season or config.season).pk,
            "ruleset": "",
            "leagues_for_league_points": [],
            "group_by_leagues": "",
            "allow_officials_to_register": "",
            "officials_per_gameday_per_field": 0,
            "officials_per_gameday_number": 0,
            "check_officials_automatically": "",
            "min_officials_per_game": 0,
            "min_officials_f4_per_game": 0,
            "min_officials_f3_per_game": 0,
            "min_officials_f2_per_game": 0,
            "min_officials_f1_per_game": 0,
            "show_player_names_in_season_statistics": "",
            "top_n_players_in_season_statistics": 10,
            "show_player_names_in_gameday_statistics": "",
            "top_n_players_in_gameday_statistics": 10,
            "exclude_gamedays": [],
            "max_foreigner_marker_players": 3,
        }
        if is_current is not None:
            data["is_current"] = is_current
        return data

    def form(self, data, instance=None):
        form = LeagueSeasonConfigForm(data=data, instance=instance)
        # the plain form (not the admin's) marks two fields required
        form.fields["ruleset"].required = False
        form.fields["team_point_adjustments"].required = False
        return form


class CleanTest(FormBase):
    def setUp(self):
        self.config = LeagueSeasonConfig.objects.create(
            league=self.league, season=self.s25
        )

    # query-assertion-exempt: form-validation branch coverage; the admin page budgets are in access QueryBudgetTest
    def test_without_the_checkbox_nothing_is_forward_checked(self):
        form = self.form(self.data(self.config), self.config)
        assert form.is_valid()
        assert form.cleaned_data["is_current"] is False

    # query-assertion-exempt: form-validation branch coverage; the admin page budgets are in access QueryBudgetTest
    def test_a_new_row_without_the_checkbox(self):
        form = self.form(self.data(self.config, season=self.s27))
        assert form.is_valid()

    # query-assertion-exempt: form-validation branch coverage; the admin page budgets are in access QueryBudgetTest
    def test_the_checkbox_on_a_new_row_needs_the_forward_check_to_pass(self):
        form = self.form(self.data(self.config, is_current="on", season=self.s27))
        assert form.is_valid()

    # query-assertion-exempt: form-validation branch coverage; the admin page budgets are in access QueryBudgetTest
    def test_a_missing_league_is_an_error(self):
        data = self.data(self.config, is_current="on", season=self.s27)
        data.pop("league")
        form = self.form(data)  # a new row: no instance league to fall back to
        assert not form.is_valid()

    # query-assertion-exempt: form-validation branch coverage; the admin page budgets are in access QueryBudgetTest
    def test_a_missing_season_is_an_error(self):
        data = self.data(self.config, is_current="on", season=self.s27)
        data.pop("season")
        form = self.form(data)
        assert not form.is_valid()

    # query-assertion-exempt: form-validation branch coverage; the admin page budgets are in access QueryBudgetTest
    def test_a_second_override_row_is_refused(self):
        other = LeagueSeasonConfig.objects.create(
            league=self.league, season=self.s27, current_for_league=self.league.pk
        )
        form = self.form(self.data(self.config, season=self.s27, is_current="on"))
        assert not form.is_valid()
        assert other.current_for_league == self.league.pk

    # query-assertion-exempt: form-validation branch coverage; the admin page budgets are in access QueryBudgetTest
    def test_a_season_below_the_derived_one_is_refused(self):
        row = SeasonLeagueTeam.objects.create(season=self.s27, league=self.league)
        row.teams.add(self.team)
        form = self.form(self.data(self.config, is_current="on"), self.config)
        assert not form.is_valid()

    # query-assertion-exempt: form-validation branch coverage; the admin page budgets are in access QueryBudgetTest
    def test_clearing_a_forward_override_is_refused(self):
        row = SeasonLeagueTeam.objects.create(season=self.s25, league=self.league)
        row.teams.add(self.team)
        forward = LeagueSeasonConfig.objects.create(
            league=self.league, season=self.s27, current_for_league=self.league.pk
        )
        form = self.form(self.data(forward), forward)
        assert not form.is_valid()

    # query-assertion-exempt: form-validation branch coverage; the admin page budgets are in access QueryBudgetTest
    def test_clearing_a_stale_override_is_allowed(self):
        # the derived season (2027) is already newer than the stored override
        row = SeasonLeagueTeam.objects.create(season=self.s27, league=self.league)
        row.teams.add(self.team)
        self.config.current_for_league = self.league.pk
        self.config.save()
        form = self.form(self.data(self.config), self.config)
        assert form.is_valid()


class SaveTest(FormBase):
    def setUp(self):
        self.config = LeagueSeasonConfig.objects.create(
            league=self.league, season=self.s25
        )

    # query-assertion-exempt: asserts the configured marker limit is saved, not a budget
    def test_a_configured_marker_limit_is_saved(self):
        data = self.data(self.config)
        data["max_foreigner_marker_players"] = 5
        form = self.form(data, self.config)
        assert form.is_valid(), form.errors
        form.save()
        self.config.refresh_from_db()
        assert self.config.max_foreigner_marker_players == 5

    def test_the_liveticker_name_flag_defaults_off_and_saves_on(self):
        assert self.config.show_player_names_in_liveticker is False
        data = self.data(self.config)
        data["show_player_names_in_liveticker"] = "on"
        form = self.form(data, self.config)
        assert form.is_valid(), form.errors
        form.save()
        self.config.refresh_from_db()
        assert self.config.show_player_names_in_liveticker is True

    # query-assertion-exempt: form-validation branch coverage; the admin page budgets are in access QueryBudgetTest
    def test_commit_false_sets_the_override_without_writing(self):
        form = self.form(self.data(self.config, is_current="on"), self.config)
        assert form.is_valid()
        instance = form.save(commit=False)
        assert instance.current_for_league == self.league.pk
        self.config.refresh_from_db()
        assert self.config.current_for_league is None

    # query-assertion-exempt: form-validation branch coverage; the admin page budgets are in access QueryBudgetTest
    def test_commit_true_writes_the_override(self):
        form = self.form(self.data(self.config, is_current="on"), self.config)
        assert form.is_valid()
        form.save()
        self.config.refresh_from_db()
        assert self.config.current_for_league == self.league.pk

    # query-assertion-exempt: form-validation branch coverage; the admin page budgets are in access QueryBudgetTest
    def test_unchecking_writes_null(self):
        self.config.current_for_league = self.league.pk
        self.config.save()
        form = self.form(self.data(self.config), self.config)
        assert form.is_valid()
        form.save()
        self.config.refresh_from_db()
        assert self.config.current_for_league is None
