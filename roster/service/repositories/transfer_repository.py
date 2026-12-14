from django.utils import timezone

from roster.models import PlayerlistTransfer


class TransferRepository:
    @staticmethod
    def create(
        current_team,
        new_team,
        season=None,
        initiated_by=None,
        team_confirmed_at=None,
        release_note="",
    ):
        return PlayerlistTransfer.objects.create(
            current_team=current_team,
            new_team=new_team,
            season=season,
            initiated_by=initiated_by,
            team_confirmed_at=team_confirmed_at or timezone.now(),
            release_note=release_note,
        )
