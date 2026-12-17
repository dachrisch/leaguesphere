"""Wechselschluss §60b: the season's transfer deadline (plan Phase 8).

The deadline is one date per league and season on ``LeagueSeasonConfig``. It
applies to the league the transfer lands in: the receiving team's league in the
transfer's season, falling back to its current league - the same resolution
§60a's quote uses. A transfer decided after it needs a hardship reason; nothing
is stored on the transfer beyond the reason the Liga records.
"""

from dataclasses import dataclass
from datetime import date

from django.utils import timezone
from django.utils.translation import gettext

from gamedays.models import SeasonLeagueTeam
from gamedays.service.season import current_league_ids
from league_table.models import LeagueSeasonConfig

RULE_REFERENCE = "§60b"


@dataclass
class DeadlineVerdict:
    """What §60b says about one transfer, right now."""

    deadline: date | None
    passed: bool
    rule_reference: str = RULE_REFERENCE

    @property
    def reason(self) -> str:
        if self.deadline is None:
            return ""
        return gettext(
            "Der Wechselschluss war am {deadline}: ein Transfer ist nur als "
            "Härtefall möglich (§60b)."
        ).format(deadline=self.deadline.strftime("%d.%m.%Y"))


class TransferDeadlineService:
    def __init__(self, transfer):
        self.transfer = transfer

    def _season_id(self):
        return self.transfer.season_id or self.transfer.current_team.season_id

    def deadline(self) -> date | None:
        season_id = self._season_id()
        if season_id is None:
            return None
        league_ids = set(
            SeasonLeagueTeam.objects.filter(
                teams=self.transfer.new_team_id, season_id=season_id
            ).values_list("league_id", flat=True)
        )
        if not league_ids:
            league_ids = current_league_ids(self.transfer.new_team_id)
        config = (
            LeagueSeasonConfig.objects.filter(
                season_id=season_id, league_id__in=league_ids
            )
            .order_by("league_id")
            .first()
        )
        return config.transfer_deadline if config is not None else None

    def verdict(self, on_date: date | None = None) -> DeadlineVerdict:
        deadline = self.deadline()
        today = on_date or timezone.localdate()
        return DeadlineVerdict(
            deadline=deadline,
            passed=deadline is not None and today > deadline,
        )
