from typing import Any

import pandas as pd
from django.db.models import QuerySet, F

from gamedays.models import Gameday, Gameresult, SeasonLeagueTeam
from gamedays.service.season import current_season
from gamedays.service.team_name_history import (
    former_names_from_rows,
    history_by_team_ids,
    season_reference_date,
    team_name_as_of_rows,
)
from league_table.models import LeagueRuleset, LeagueSeasonConfig
from league_table.service.datatypes import LeagueConfig
from league_table.service.leaguetable_repository import LeagueTableRepository
from league_table.service.ranking.engine import LeagueRankingEngine, TieBreakerEngine

LEAGUE_TABLE_GAME_COLUMNS = [
    "gameinfo",
    "team_id",
    "team__description",
    "fh",
    "sh",
    "pa",
    "isHome",
    "gameinfo__standing",
    "gameinfo__status",
]

LEAGUE_TABLE_TEAM_AND_LEAGUE_COLUMNS = [
    "teams__id",
    "league_id",
    "teams__description",
    "league__name",
]


class LeagueTableService:

    def __init__(self, league_season_config: LeagueSeasonConfig | None):
        self.league_season_config = league_season_config

    @classmethod
    def from_league_and_season(
        cls, league_slug: str, season_slug: str
    ) -> "LeagueTableService":
        try:
            league_season_config = (
                LeagueTableRepository.get_league_season_config_by_slug(
                    league_slug, season_slug
                )
            )
            return cls(league_season_config)
        except LeagueSeasonConfig.DoesNotExist:
            return cls(None)

    def get_standing(self, until_date=None):
        """Standings for this league/season.

        ``until_date`` restricts the results to gamedays on or before that date,
        which is how the home page compares "rank before the last gameday" with
        the current rank. Defaults to the full season.
        """
        try:
            if self.league_season_config is None:
                raise LeagueSeasonConfig.DoesNotExist
            league_config = LeagueConfig.from_league_season_config(
                self.league_season_config
            )
            current_season = self.league_season_config.season
            results = (
                Gameresult.objects.filter(
                    gameinfo__gameday__season=current_season,
                    gameinfo__gameday__league=self.league_season_config.league,
                    gameinfo__status="beendet",
                )
                # A draft gameday is not public, so its finished games must not
                # rank (they would leak through the public table and dashboard).
                .exclude(gameinfo__gameday__status=Gameday.STATUS_DRAFT)
                # .exclude(gameinfo__gameday__gte=627)
                .exclude(
                    gameinfo__gameday__in=league_config.excluded_gameday_ids
                ).select_related("gameinfo", "team")
            )
            if until_date is not None:
                results = results.filter(gameinfo__gameday__date__lte=until_date)
            results = results.values(*LEAGUE_TABLE_GAME_COLUMNS)
            team_and_league_ids = (
                SeasonLeagueTeam.objects.filter(
                    season=current_season,
                    league__in=league_config.leagues_for_league_points_ids,
                )
                .values(*LEAGUE_TABLE_TEAM_AND_LEAGUE_COLUMNS)
                .annotate(
                    team_id=F("teams__id"), team__description=F("teams__description")
                )
            )
            # evaluated once here, the dataframe below reads the same rows
            if not team_and_league_ids:
                raise SeasonLeagueTeam.DoesNotExist
            games_with_results = self._get_games_with_results_as_dataframe(
                results, team_and_league_ids
            )
            if not league_config.ruleset.tie_break_order:
                raise LeagueRuleset.DoesNotExist  # nothing to rank by
            engine = LeagueRankingEngine(league_config)
            league_table = engine.compute_league_table(games_with_results)

            tb_engine = TieBreakerEngine(league_config.ruleset)
            final_league_table = tb_engine.rank(league_table, games_with_results)
            final_league_table = self._with_historical_names(
                final_league_table, current_season
            )

        except (
            SeasonLeagueTeam.DoesNotExist,
            LeagueSeasonConfig.DoesNotExist,
            LeagueRuleset.DoesNotExist,
        ):
            final_league_table = pd.DataFrame()
            final_league_table["standing"] = None
        return final_league_table

    def _with_historical_names(self, table: pd.DataFrame, season):
        """Render each row with the team name valid at season end.

        Current-season tables also carry the ``formerly`` hint and a search
        text that matches former names; historical seasons show only the name
        of their time. Rankings stay keyed by ``team_id``.
        """
        if table.empty or "team_id" not in table.columns:
            return table
        reference_date = season_reference_date(season)
        active_season = current_season(self.league_season_config.league_id)
        is_current = active_season is not None and active_season.pk == season.pk
        team_ids = sorted(
            {int(team_id) for team_id in table["team_id"].dropna().tolist()}
        )
        histories = history_by_team_ids(team_ids)
        descriptions = []
        formerly = []
        search_text = []
        for team_id, current_description in zip(
            table["team_id"], table["team__description"]
        ):
            rows = histories.get(int(team_id), [])
            name = team_name_as_of_rows(current_description, rows, reference_date)
            former = (
                former_names_from_rows(current_description, rows) if is_current else []
            )
            descriptions.append(name)
            formerly.append(", ".join(former))
            search_text.append(" ".join([name, *former]))
        table = table.copy()
        table["team__description"] = descriptions
        table["team__formerly"] = formerly
        table["team__search_text"] = search_text
        return table

    def _get_games_with_results_as_dataframe(
        self,
        results: QuerySet[Gameresult, dict[str, Any]],
        team_and_league_ids: QuerySet,
    ) -> pd.DataFrame:

        # Always start with all teams
        # teams_df = self._get_all_teams_df(team_and_league_ids)
        teams_df = pd.DataFrame(team_and_league_ids)

        # A team can be registered via multiple SeasonLeagueTeam rows for the same
        # league (observed for ff-bl s6). Left unchecked, each duplicate row fans out
        # every game in the team merge below, and the opponent self-join fans it out
        # again — inflating games/points (~4x). Keep one row per distinct membership.
        if not teams_df.empty:
            teams_df = teams_df.drop_duplicates(ignore_index=True)

        results_df = pd.DataFrame(list(results))

        if results_df.empty:
            # No games played → return base team list only
            df = teams_df.copy()

            # Columns that must exist for the ranking engine
            return self._init_df_with_default_values(df)

        # Compute PF/PA/etc.
        results_df["pf"] = (
            results_df["fh"].fillna(0) + results_df["sh"].fillna(0)
        ).astype(int)
        results_df["pa"] = results_df["pa"].fillna(0).astype(int)
        results_df["diff"] = results_df["pf"] - results_df["pa"]

        # Merge results ONTO teams
        merged = teams_df.merge(
            results_df,
            on="team_id",
            how="left",
            suffixes=("", "_game"),
        )

        df_empty = merged[merged["gameinfo"].isna()].copy()
        df_empty = self._init_df_with_default_values(df_empty)
        df_games = merged[merged["gameinfo"].notna()].copy()

        df_opponent = merged[["gameinfo", "team_id", "league_id"]].copy()
        df_opponent = df_opponent.rename(
            columns={
                "team_id": "opponent_team_id",
                "league_id": "opponent_league_id",
            }
        )

        df_games = df_games.merge(df_opponent, on="gameinfo", how="left")
        df_games = df_games[df_games["team_id"] != df_games["opponent_team_id"]]

        merged_final = pd.concat([df_empty, df_games], ignore_index=True)

        return merged_final

    def _init_df_with_default_values(self, df) -> Any:
        df["pf"] = 0
        df["pa"] = 0
        df["diff"] = 0
        df["win_points"] = 0
        df["win_quotient"] = 0
        df["max_win_points"] = 0
        df["wins"] = 0
        df["draws"] = 0
        df["losses"] = 0
        df["games_played"] = 0

        # Game fields
        df["gameinfo"] = pd.NA
        df["fh"] = pd.NA
        df["sh"] = pd.NA
        df["isHome"] = pd.NA
        df["gameinfo__status"] = "Initial"
        df["gameinfo__standing"] = "Initial"

        df["league__name"] = "Initial"
        df["opponent_team_id"] = df["team_id"]
        df["opponent_league_id"] = df["league_id"]

        return df

    def _get_all_teams_df(self, team_and_league_ids: QuerySet) -> pd.DataFrame:
        df = pd.DataFrame(team_and_league_ids)

        if df.empty:
            # Should never happen unless config is broken
            return pd.DataFrame(columns=LEAGUE_TABLE_TEAM_AND_LEAGUE_COLUMNS)
        return df

    def get_seasons_for_league_slug(self, league_slug) -> list[str]:
        return LeagueTableRepository.get_seasons_for_league_slug(league_slug)

    def get_season_name(self):
        if self.league_season_config is None:
            return None
        return self.league_season_config.season.name

    def get_season_slug(self):
        if self.league_season_config is None:
            return None
        return self.league_season_config.season.slug

    def get_league_name(self):
        if self.league_season_config is None:
            return None
        return self.league_season_config.league.name
