"""Report (never delete) signups created after their gameday's date (D43)."""

from django.core.management.base import BaseCommand
from django.db.models import F
from django.db.models.functions import TruncDate

from officials.models import OfficialGamedaySignup


class Command(BaseCommand):
    help = (
        "Zählt Spieltag-Anmeldungen von Schiedsrichtern, die nach dem Datum "
        "ihres Spieltags angelegt wurden. Es wird nichts gelöscht; die "
        "Rechte-Prüfung ignoriert solche Anmeldungen."
    )

    def handle(self, *args, **options):
        late = OfficialGamedaySignup.objects.annotate(
            created_on=TruncDate("created_at")
        ).filter(created_on__gt=F("gameday__date"))
        self.stdout.write(f"Late signups (created after gameday date): {late.count()}")
