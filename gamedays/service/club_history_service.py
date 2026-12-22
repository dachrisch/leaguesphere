"""Club data history (#3252).

``ClubHistoryService.record`` is the single choke point every club write path
uses to append a ``ClubHistoryEntry`` (mirroring ``RosterHistoryService``). The
table is append-only: no update or delete path exists.
"""

from gamedays.models import ClubHistoryEntry


class ClubHistoryService:
    @staticmethod
    def record(actor, action, club, changes=None, note="") -> ClubHistoryEntry:
        return ClubHistoryEntry.objects.create(
            club=club,
            actor=actor,
            action=action,
            changes=changes if changes is not None else {},
            note=note,
        )
