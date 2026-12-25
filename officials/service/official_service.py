import re
from collections import defaultdict
from typing import Optional

from django.db.models import Sum, Prefetch, Q
from django.db.models.functions import Coalesce
from django.utils.translation import gettext as _

from gamedays.models import GameOfficial
from gamedays.service.team_repository_service import TeamRepositoryService
from officials.api.serializers import (
    ANNOTATED_CALCULATED_GAMES,
    OfficialGameCountSerializer,
    prefetch_official_license_history,
)
from officials.models import Official, OfficialExternalGames, OfficialLicenseHistory
from officials.service.game_official_entries import (
    InternalGameOfficialEntry,
    ExternalGameOfficialEntry,
    GameOfficialCorrectionEntry,
)
from officials.service.moodle.moodle_api import ApiCourse
from officials.service.moodle.moodle_service import MoodleService
from officials.service.officials_repository_service import OfficialsRepositoryService
from officials.service.serializers import OfficialLicenseCheckSerializer

# Closed set of license levels an official can hold, ordered highest to
# lowest (mirrors LicenseStrategy.COURSE_MAPPING's F1..F4 course names).
LICENSE_LEVELS = ["F1", "F2", "F3", "F4"]

# OfficialLicense.name is a free CharField with no choices/enum, and the
# established convention elsewhere in this codebase (see
# matchreport/tests/test_model_wrapper.py) is to suffix it with a year, e.g.
# "F1 2027" - so license levels are resolved by prefix, not exact match,
# matching how OfficialLicenseHistoryQuerySet.order_by_rank() already
# relies on plain alphabetical sorting rather than an exact-match filter.
_LICENSE_LEVEL_PATTERN = re.compile(r"^(F[1-4])\b")


def license_rank(license_name) -> Optional[int]:
    """Resolves a license name (e.g. "F2" or "F2 2022") to its rank index
    (0 = F1, the best, through 3 = F4), or None if it doesn't match a
    recognized F1-F4 level at all (e.g. a "-"/no-license placeholder)."""
    if not license_name:
        return None
    match = _LICENSE_LEVEL_PATTERN.match(license_name)
    if not match:
        return None
    return LICENSE_LEVELS.index(match.group(1))


def bulk_history_by_official(official_ids) -> dict:
    """For each of the given official ids, resolves their full recognized
    (F1-F4) license history as a list of (created_at, rank) tuples - the
    shared shape officials_compliance_service.best_valid_rank() consumes to
    pick the best currently-valid one. One query regardless of how many
    official ids are passed in. Shared by
    officials_compliance_service.compute_gameday_officials_compliance() and
    game_official_licenses.resolve_game_official_licenses() so the two
    can't independently drift on which history rows count."""
    history_by_official = defaultdict(list)
    if not official_ids:
        return history_by_official

    histories = OfficialLicenseHistory.objects.filter(
        official_id__in=official_ids
    ).values("official_id", "license__name", "created_at")
    for h in histories:
        rank = license_rank(h["license__name"])
        if rank is None:
            continue
        history_by_official[h["official_id"]].append((h["created_at"], rank))
    return history_by_official


class OfficialService:
    def __init__(self):
        self.official_repository_service = OfficialsRepositoryService()

    def get_all_teams_with_license_breakdown(self):
        """Visible clubs with their visible teams and valid license counts.

        The club/team directory reuses the cached all-teams data; the
        per-team license breakdown is fresh on every call because licenses
        expire and change. ``total`` and the F1-F4 buckets count only
        currently valid licenses - expired and no-license officials are not
        counted as valid officials.
        """
        cards = TeamRepositoryService.get_club_directory()
        breakdown = self.official_repository_service.get_team_license_breakdown()
        club_cards = []
        teams_with_breakdown = []
        seen = set()
        for card in cards:
            entries = []
            for member in card.teams:
                entry = {
                    "team": member.team,
                    "display_name": member.display_name,
                    "leagues": member.leagues,
                    "license_breakdown": breakdown.get(member.team.pk, {}),
                }
                entries.append(entry)
                if member.team.pk not in seen:
                    seen.add(member.team.pk)
                    teams_with_breakdown.append(entry)
            club_cards.append(
                {
                    "club": card.club,
                    "teams": entries,
                    "search_text": card.search_text,
                }
            )
        teams_with_breakdown.sort(
            key=lambda entry: (entry["team"].description, entry["team"].pk)
        )
        return {
            "club_cards": club_cards,
            "teams_with_breakdown": teams_with_breakdown,
            "license_levels": LICENSE_LEVELS,
        }

    def get_all_officials_with_team_infos(self, team_id, season, is_staff):
        team_repository_service = TeamRepositoryService(team_id)

        game_official_prefetch = Prefetch(
            "gameofficial_set",
            queryset=GameOfficial.objects.filter(
                gameinfo__gameday__date__year=season
            ).select_related("gameinfo__gameday"),
        )
        external_games_prefetch = Prefetch(
            "officialexternalgames_set",
            queryset=OfficialExternalGames.objects.filter(date__year=season).annotate(
                **{
                    ANNOTATED_CALCULATED_GAMES: (
                        OfficialExternalGames.calculated_games_expression()
                    )
                }
            ),
        )

        all_team_officials = (
            Official.objects.select_related("team__association")
            .prefetch_related(
                game_official_prefetch,
                external_games_prefetch,
                prefetch_official_license_history(),
            )
            .filter(
                officiallicensehistory__created_at__gte=f"{season - 1}-10-01",
                officiallicensehistory__created_at__lte=f"{season}-12-31",
                team=team_repository_service.team,
            )
            .order_by("last_name", "first_name")
            .distinct()
        )
        all_team_years_with_official_license = sorted(
            self.official_repository_service.get_all_years_with_team_official_licenses(
                team_repository_service.team
            ),
            reverse=True,
        )
        from officials.urls import OFFICIALS_LIST_FOR_TEAM_AND_YEAR

        return {
            "season": season,
            "url_pattern": OFFICIALS_LIST_FOR_TEAM_AND_YEAR,
            "pk": team_id,
            "team_id": team_id,
            "team": team_repository_service.get_team_description(),
            "years": all_team_years_with_official_license,
            "officials_list": OfficialGameCountSerializer(
                many=True, instance=all_team_officials, season=season, is_staff=is_staff
            ).data,
        }

    def _obfuscate_result_list(self, result_list):
        for current_official in result_list.get("officials_list").get("list"):
            obfuscated_first_name = self._obfuscate_name(
                current_official.get("first_name")
            )
            obfuscated_last_name = self._obfuscate_name(
                current_official.get("last_name")
            )
            current_official.update(
                first_name=obfuscated_first_name, last_name=obfuscated_last_name
            )

    def _obfuscate_name(self, name: str):
        first_letter = name[0]
        all_other_letters = name[1:]
        return "".join(
            (first_letter, all_other_letters.replace(all_other_letters, "****"))
        )

    @staticmethod
    def create_game_official_entry(result) -> str:
        entry = InternalGameOfficialEntry(*result)
        return entry.save()

    def create_external_official_entry(self, data: dict) -> str:
        entry = ExternalGameOfficialEntry(**data)
        return entry.save()

    def create_internal_fix_entry(self, data: dict) -> str:
        entry = GameOfficialCorrectionEntry(**data)
        return entry.save()

    def get_game_count_for_license(self, course_id: int) -> tuple[dict, ApiCourse]:
        moodle_service = MoodleService()
        course = moodle_service.get_course_by_id(course_id)
        external_ids: [] = moodle_service.get_all_users_for_course(course_id)
        officials = list(
            self.official_repository_service.get_officials_game_count_for_license(
                course.get_date(), external_ids
            ).values(*OfficialLicenseCheckSerializer.ALL_FIELD_VALUES)
        )
        for official in officials:
            external_ids.remove(int(official["external_id"]))
        for current_external_id in external_ids:
            officials.append(self._get_official_not_in_database(current_external_id))
        return (
            OfficialLicenseCheckSerializer(
                instance=officials,
                context={"license_id": course.get_license_id()},
                many=True,
            ).data,
            course,
        )

    def _get_official_not_in_database(self, external_id):
        return {
            "external_id": f"{external_id}",
            "id": None,
            "first_name": "",
            "last_name": "",
            "license_name": "-",
            "license_years": "-",
            "team__description": _("officials.official.never_attended_course"),
            "total_games": 0,
            "total_season_games": 0,
        }

    def _aggregate_games(self, external_official_qs):
        all_external_games_count = (
            external_official_qs.aggregate(num_games=Sum("number_games")).get(
                "num_games", 0
            )
            or 0
        )
        return all_external_games_count
