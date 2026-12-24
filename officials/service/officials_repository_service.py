from collections import defaultdict
from datetime import date, datetime, timedelta

from django.db.models import (
    Sum,
    Count,
    Q,
    OuterRef,
    Subquery,
    Value,
    FloatField,
    CharField,
    F,
)
from django.db.models.functions import Coalesce

from officials.models import (
    Official,
    OfficialLicenseHistory,
    OfficialExternalGames,
)
from officials.service.boff_license_calculation import LicenseStrategy
from officials.service.funcs import GroupConcat
from officials.service.license_validity import is_valid_on


class OfficialsRepositoryService:
    # noinspection PyMethodMayBeStatic
    def get_officials_game_count_for_license(
        self,
        latest_date: datetime,
        external_ids: list[str],
        license_ids: list[int] = (1, 3),
    ):
        officials = (
            Official.objects.filter(external_id__in=external_ids)
            # TODO: move into QuerySet
            .annotate(
                license_years=Coalesce(
                    Subquery(
                        OfficialLicenseHistory.objects.filter(
                            official=OuterRef("pk"), license_id__in=license_ids
                        )
                        .annotate(year=F("created_at__year"))
                        .values("official")
                        .annotate(
                            years=GroupConcat(F("year"), ordering="created_at ASC")
                        )
                        .values("years"),
                        output_field=CharField(),
                    ),
                    Value("-", output_field=CharField()),
                ),
                license_name=Coalesce(
                    Subquery(self._license_name_subquery(latest_date.year)), Value("-")
                ),
                license_id=Subquery(self._license_id_subquery(latest_date.year)),
                total_games=Subquery(self._internal_games_subquery(latest_date))
                + Subquery(self._external_games_subquery(latest_date)),
                total_season_games=Subquery(
                    self._current_season_external_subquery(latest_date)
                )
                + Subquery(self._current_season_internal_subquery(latest_date)),
            ).order_by("last_name")
        )

        return officials

    @classmethod
    def _generic_games_subquery_with_calculation(cls, query_filter: Q):
        """
        Subquery that calculates and sums `calculated_number_games` for official external games.
        """
        calculated_number_games = OfficialExternalGames.calculated_games_expression(
            "officialexternalgames__"
        )

        return (
            Official.objects.filter(pk=OuterRef("pk"))
            .annotate(
                games=Coalesce(
                    Sum(
                        calculated_number_games,
                        filter=query_filter,
                        output_field=FloatField(),
                    ),
                    Value(0),
                    output_field=FloatField(),
                )
            )
            .values("games")[:1]
        )

    @staticmethod
    def _license_subquery(year: int, field: str):
        """
        Helper method to create subqueries for license name or ID in a specific year.

        :param year: The target year for the query filter.
        :param field: The specific field to retrieve (e.g., 'license__name' or 'license__pk').
        :return: Subquery to retrieve the desired field for the license in the specified year.
        """
        return OfficialLicenseHistory.objects.filter(
            official=OuterRef("pk"), created_at__year=year
        ).values(field)[:1]

    @staticmethod
    def _license_name_subquery(year: int):
        return OfficialsRepositoryService._license_subquery(
            year=year - 1, field="license__name"
        )

    @staticmethod
    def _license_id_subquery(year: int):
        return OfficialsRepositoryService._license_subquery(
            year=year - 1, field="license__pk"
        )

    @staticmethod
    def _generic_games_subquery(
        field: str,
        aggregation,
        query_filter: Q,
        exclude_scorecard_judge: bool = False,
        distinct: bool = False,
    ):
        """
        Helper method to generate subqueries for various game counts.

        :param field: The field to aggregate on.
        :param aggregation: Aggregation function (Sum, Count, etc.)
        :param query_filter: The query filter to filter down the aggregation.
        :param exclude_scorecard_judge: Boolean indicating if Scorecard Judge positions should be excluded.
        :param distinct: Passed through to the aggregation (e.g. Count(..., distinct=True)
            to count distinct games rather than every matching row).
        :return: Subquery for the aggregated games count.
        """
        if exclude_scorecard_judge:
            query_filter &= ~Q(gameofficial__position="Scorecard Judge")

        return (
            Official.objects.filter(pk=OuterRef("pk"))
            .annotate(
                games=Coalesce(
                    aggregation(field, filter=query_filter, distinct=distinct),
                    Value(0),
                )
            )
            .values("games")[:1]
        )

    @classmethod
    def _external_games_subquery(cls, date: datetime):
        return cls._generic_games_subquery_with_calculation(
            query_filter=Q(officialexternalgames__date__lte=date)
        )

    @classmethod
    def _current_season_external_subquery(cls, date: datetime):
        return cls._generic_games_subquery_with_calculation(
            query_filter=(
                Q(officialexternalgames__date__lte=date)
                & Q(
                    officialexternalgames__date__gte=OfficialsRepositoryService.sub_one_year_from(
                        date
                    )
                )
            )
        )

    @classmethod
    def sub_one_year_from(cls, date: datetime):
        return date - timedelta(days=365)

    @classmethod
    def _internal_games_subquery(cls, date: datetime):
        return cls._generic_games_subquery(
            field="gameofficial",
            query_filter=Q(gameofficial__gameinfo__gameday__date__lte=date),
            aggregation=Count,
            exclude_scorecard_judge=True,
        )

    @classmethod
    def _current_season_internal_subquery(cls, date: datetime):
        return cls._generic_games_subquery(
            field="gameofficial",
            query_filter=(
                Q(gameofficial__gameinfo__gameday__date__lte=date)
                & Q(
                    gameofficial__gameinfo__gameday__date__gte=OfficialsRepositoryService.sub_one_year_from(
                        date
                    )
                )
            ),
            aggregation=Count,
            exclude_scorecard_judge=True,
        )

    @classmethod
    def _position_games_subquery(cls, position: str, season: int):
        return cls._generic_games_subquery(
            field="gameofficial",
            aggregation=Count,
            query_filter=Q(
                gameofficial__position=position,
                gameofficial__gameinfo__gameday__date__year=season,
            ),
        )

    @classmethod
    def _external_games_total_subquery(cls, season: int):
        return cls._generic_games_subquery_with_calculation(
            query_filter=Q(officialexternalgames__date__year=season)
        )

    @classmethod
    def _unique_gamedays_subquery(cls, season: int):
        """
        Distinct-Spieltag version of the position-summed counts above: an
        official who works several games on the same tournament day (the
        common case) or two positions in the same game (an unusual data
        shape, but not prevented by the model) would otherwise be counted
        once per game/position by `total_games`, inflating how many
        distinct Spieltage they actually attended. "Scorecard Judge" is
        excluded, matching every other count on this leaderboard.
        """
        return cls._generic_games_subquery(
            field="gameofficial__gameinfo__gameday",
            aggregation=Count,
            query_filter=Q(gameofficial__gameinfo__gameday__date__year=season),
            exclude_scorecard_judge=True,
            distinct=True,
        )

    def get_officials_statistics_for_season(
        self, season: int, top_n: int = 50, minimum_games: int = 10
    ):
        """
        Two leaderboards of officials for `season`, built from a single
        fetched dataset - one query total, regardless of how many
        officials or games exist. Each is the top `top_n` officials by
        game count, intersected with a `minimum_games` floor (see
        `_rank_and_cutoff`) - never more than `top_n` rows, and possibly
        fewer if some of the top `top_n` don't clear the minimum:
        - "without_external": ranked and filtered by LeagueSphere-only
          games (`total_games`); external games are shown but don't
          affect this ranking or its `minimum_games` threshold. This is
          the default view.
        - "with_external": ranked and filtered the same way, but using
          LeagueSphere + external games combined (`total_games_with_external`).
        Both variants only include officials with at least one
        LeagueSphere game that season ("Scorecard Judge" is never one of
        the four counted positions, so it's implicitly excluded
        everywhere here); which officials qualify for that base
        population never depends on external games.
        """
        officials = list(
            Official.objects.select_related("team")
            .annotate(
                referee_count=Subquery(
                    self._position_games_subquery("Referee", season)
                ),
                down_judge_count=Subquery(
                    self._position_games_subquery("Down Judge", season)
                ),
                field_judge_count=Subquery(
                    self._position_games_subquery("Field Judge", season)
                ),
                side_judge_count=Subquery(
                    self._position_games_subquery("Side Judge", season)
                ),
                unique_gamedays_count=Subquery(self._unique_gamedays_subquery(season)),
                license_name=Subquery(
                    self._current_license_name_subquery(season),
                    output_field=CharField(),
                ),
                external_games_total=Subquery(
                    self._external_games_total_subquery(season)
                ),
            )
            # A second, chained annotate() so total_games can reference
            # the count columns above via F() instead of re-running each
            # of their 4 correlated subqueries a second time.
            .annotate(
                total_games=(
                    F("referee_count")
                    + F("down_judge_count")
                    + F("field_judge_count")
                    + F("side_judge_count")
                )
            )
            .annotate(
                total_games_with_external=F("total_games") + F("external_games_total")
            )
            .filter(total_games__gt=0)
        )
        return {
            "without_external": self._rank_and_cutoff(
                officials, "total_games", top_n, minimum_games
            ),
            "with_external": self._rank_and_cutoff(
                officials, "total_games_with_external", top_n, minimum_games
            ),
        }

    @staticmethod
    def _rank_and_cutoff(officials, sort_field, top_n, minimum_games):
        """
        Sorts `officials` (already-fetched model instances, annotated
        with `sort_field`) descending by that field - last/first name as
        a deterministic tie-break - takes the top `top_n`, then filters
        that slice down to officials with at least `minimum_games` on
        `sort_field`. This is an intersection (top N AND at least the
        minimum), never a union: the result never exceeds `top_n`
        officials, and can be smaller than `top_n` if not all of them
        clear the minimum. Pure in-memory work, no additional queries.
        """
        ordered = sorted(
            officials,
            key=lambda o: (-getattr(o, sort_field), o.last_name, o.first_name),
        )
        return [o for o in ordered[:top_n] if getattr(o, sort_field) >= minimum_games]

    @staticmethod
    def _current_license_name_subquery(as_of_year=None):
        """
        Subquery resolving the license an official currently holds: their
        single most recent `OfficialLicenseHistory` entry by year
        (excluding the "no license" sentinel), with rank breaking ties
        within that year - the same logic
        `OfficialSerializer._get_license_history()` already uses for the
        working per-team "Lizenzstufe" column and official profile pages.
        (An earlier version of this method instead shifted a license
        forward by a full calendar year, copying the Moodle-eligibility-
        specific `_license_name_subquery` by mistake - so e.g. a license
        earned 2025-03-31 didn't count until season 2026, even for an
        official whose games were all in season 2025.)
        When `as_of_year` is given, only history up to and including that
        year is considered, so a season's statistics never show a license
        the official didn't hold yet at that point; there is otherwise no
        expiration cutoff, matching the existing convention.
        """
        queryset = OfficialLicenseHistory.objects.filter(
            official=OuterRef("pk")
        ).exclude(license=LicenseStrategy.NO_LICENSE)
        if as_of_year is not None:
            queryset = queryset.filter(created_at__year__lte=as_of_year)
        return queryset.order_by_rank("-created_at__year").values("license__name")[:1]

    def get_team_license_breakdown(self, on_date=None) -> dict:
        """Currently valid licenses per team, excluding the "no team" row.

        Returns ``{team_id: {"total": n, "F1": n, ...}}``. Only an official
        with a currently valid F1-F4 license counts toward ``total`` and its
        level bucket; expired licenses and officials without any license are
        omitted (no-license is not a valid official). Two fixed queries,
        independent of the number of teams or officials.
        """
        from officials.service.official_service import (
            LICENSE_LEVELS,
            bulk_history_by_official,
        )

        on_date = on_date or date.today()
        rows = list(
            Official.objects.exclude(team_id=Official.OHNE_TEAM_ID).values_list(
                "pk", "team_id"
            )
        )
        if not rows:
            return {}
        histories = bulk_history_by_official([official_id for official_id, _ in rows])
        breakdown = defaultdict(lambda: defaultdict(int))
        for official_id, team_id in rows:
            valid_ranks = [
                rank
                for created_at, rank in histories.get(official_id, ())
                if is_valid_on(created_at, on_date)
            ]
            if not valid_ranks:
                continue
            level = LICENSE_LEVELS[min(valid_ranks)]
            breakdown[team_id][level] += 1
            breakdown[team_id]["total"] += 1
        return {team_id: dict(counts) for team_id, counts in breakdown.items()}

    # noinspection PyMethodMayBeStatic
    def get_all_years_with_team_official_licenses(self, team):
        return (
            OfficialLicenseHistory.objects.filter(official__team=team)
            .values_list("created_at__year", flat=True)
            .distinct()
        )
