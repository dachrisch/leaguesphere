"""Export one league's data as files (R7-3, R22, R51).

python manage.py export_league --league <slug> --output <empty or new directory>

Writes ``manifest.json`` (row counts, tenant paths, checksums, the fields that
hold personal data) and one JSON file per model. Reads the database, never
writes it.
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from access.service.export_league import export_league
from gamedays.models import League


class Command(BaseCommand):
    help = "Export one league's rows with a manifest and row counts (read-only)."

    def add_arguments(self, parser):
        parser.add_argument("--league", required=True, help="the league's slug")
        parser.add_argument(
            "--output", required=True, help="a new or empty directory for the files"
        )

    def handle(self, *args, league, output, **options):
        try:
            target = League.objects.get(slug=league)
        except League.DoesNotExist:
            raise CommandError(f"no league {league!r}")
        try:
            manifest = export_league(target, Path(output))
        except FileExistsError as error:
            raise CommandError(str(error))
        personal = len(manifest["personal_data_models"])
        self.stdout.write(
            f"{manifest['total_rows']} row(s) of {len(manifest['models'])} model(s) "
            f"written to {output}; personal data in {personal} model(s)"
        )
