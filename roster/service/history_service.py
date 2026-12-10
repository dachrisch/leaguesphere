"""Player roster history (plan rev3 §3, rev2 §4.1 / §5).

``RosterHistoryService.record`` is the single way to append a
``PlayerHistoryEntry``; the create/update/leave/reactivate choke points call it.
``record_many`` is its batch twin for flows that create many rows at once (the
season carry-over), so appending N entries stays one statement.
"""

from roster.models import PlayerHistoryEntry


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

    @staticmethod
    def record_many(actor, action, playerlists, note="") -> list:
        """Append one entry per ``playerlists`` row in a single INSERT.

        The same fields as :meth:`record`, with an empty ``changes`` payload:
        a batch action has one reason for every row it touched.
        """
        return PlayerHistoryEntry.objects.bulk_create(
            [
                PlayerHistoryEntry(
                    player_id=playerlist.player_id,
                    playerlist=playerlist,
                    actor=actor,
                    action=action,
                    changes={},
                    note=note,
                )
                for playerlist in playerlists
            ]
        )
