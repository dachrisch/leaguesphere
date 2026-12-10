"""Player roster history (plan §4.1 / §5).

``RosterHistoryService.record`` is the single way to append a
``PlayerHistoryEntry``; the create/update/leave/reactivate choke points call it.
"""

from passcheck.models import PlayerHistoryEntry


class RosterHistoryService:
    @staticmethod
    def record(
        actor, action, player, playerlist=None, changes=None, note=""
    ) -> PlayerHistoryEntry:
        return PlayerHistoryEntry.objects.create(
            player=player,
            playerlist=playerlist,
            actor=actor,
            action=action,
            changes=changes if changes is not None else {},
            note=note,
        )
