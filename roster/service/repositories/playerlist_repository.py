"""A transfer marks the leaving row as a *team change*, not a retirement.

``left_reason`` is what the roster and the reactivate action read: a row that
left because the player moved to another team must not be reactivated (that
would put one player on two teams) — the player has to be traded back.
"""

from roster.models import Playerlist

TEAM_CHANGE = "team_change"


class PlayerlistRepository:
    @staticmethod
    def update_left_on(playerlist: Playerlist, today):
        Playerlist.objects.filter(pk=playerlist.pk).update(
            left_on=today, left_reason=TEAM_CHANGE
        )

    @staticmethod
    def create(team, player, jersey_number, joined_on, season=None, sideline_role=None):
        return Playerlist.objects.create(
            team=team,
            player=player,
            jersey_number=jersey_number,
            sideline_role=sideline_role,
            joined_on=joined_on,
            season=season,
        )
