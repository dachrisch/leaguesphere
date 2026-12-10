"""Report how one league's people would link to user accounts (R2-3, R7, R22).

python manage.py audit_identity_links --league <slug> [--list]

Prints the number of people on the league's rosters that match exactly one
``UserProfile`` (matched), several or a contested one (ambiguous) or none
(unmatched), and how many of the league's officials are linked to a user.
``--list`` adds one line per person and official: ids only, no names. The
rules are in ``access/service/identity_matching.py``. Reads the database, never
writes it; R2-6 applies the reviewed result.
"""

from django.core.management.base import BaseCommand, CommandError

from access.service.identity_matching import (
    AMBIGUOUS,
    MATCHED,
    UNMATCHED,
    audit_league,
)
from gamedays.models import League


def _ids(values) -> str:
    return ",".join(str(value) for value in values)


class Command(BaseCommand):
    help = "Audit Person <-> UserProfile links of one league (read-only, ids only)."

    def add_arguments(self, parser):
        parser.add_argument("--league", required=True, help="the league's slug")
        parser.add_argument(
            "--list",
            dest="listing",
            action="store_true",
            help="one line per person and official",
        )

    def handle(self, *args, league, listing, **options):
        try:
            target = League.objects.get(slug=league)
        except League.DoesNotExist:
            raise CommandError(f"no league {league!r}")
        audit = audit_league(target)
        counts = audit.counts()
        note = "" if audit.officials_linkable else " (Official.user not present yet)"
        self.stdout.write(
            f"league {target.slug}: people matched={counts[MATCHED]} "
            f"ambiguous={counts[AMBIGUOUS]} unmatched={counts[UNMATCHED]}; "
            f"user profiles={counts['profiles']}; "
            f"officials linked={counts['officials_linked']} "
            f"unlinked={counts['officials_unlinked']}{note}"
        )
        if not listing:
            return
        for match in audit.persons:
            line = f"{match.status} person={match.person_id}"
            if match.status == MATCHED:
                line += f" user={match.user_id}"
            if match.profile_ids:
                line += f" profiles={_ids(match.profile_ids)}"
            self.stdout.write(line)
        for official in audit.officials_linked:
            self.stdout.write(f"linked official={official}")
        for official in audit.officials_unlinked:
            self.stdout.write(f"unlinked official={official}")
