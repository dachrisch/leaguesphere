"""Association data history: single append choke point for audit entries."""

from gamedays.models import AssociationHistoryEntry


class AssociationHistoryService:
    @staticmethod
    def record(
        actor, action, association, changes=None, note=""
    ) -> AssociationHistoryEntry:
        return AssociationHistoryEntry.objects.create(
            association=association,
            actor=actor,
            action=action,
            changes=changes if changes is not None else {},
            note=note,
        )
