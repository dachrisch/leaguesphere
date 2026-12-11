"""Report how one league's people would link to user accounts (R2-3, R7, R22).

python manage.py audit_identity_links --league <slug> [--list]
    [--apply --expect-matched N | --unlink]

Prints the number of people on the league's rosters that match exactly one
``UserProfile`` (matched), several or a contested one (ambiguous) or none
(unmatched), and how many of the league's officials are linked to a user.
``--list`` adds one line per person and official: ids only, no names. The
rules are in ``access/service/identity_matching.py``. Without a flag it reads the
database and never writes it.

``--apply --expect-matched N`` (R2-6) then sets ``Person.user`` for every
matched person and writes nothing else. ``N`` is the matched count of the audit
that was reviewed: a different count means the data changed since the review,
and the apply is refused. It is also refused, writing nothing, while any person
is ambiguous or a link clashes with one already stored. Running it again
changes nothing.
``--unlink`` is the rollback: ``Person.user`` back to NULL for the league's people.
"""

from django.core.management.base import BaseCommand, CommandError

from access.service.identity_matching import (
    AMBIGUOUS,
    MATCHED,
    UNMATCHED,
    LinksRefused,
    apply_links,
    audit_league,
    unlink_league,
)
from gamedays.models import League


def _ids(values) -> str:
    return ",".join(str(value) for value in values)


class Command(BaseCommand):
    help = (
        "Audit Person <-> UserProfile links of one league (ids only); "
        "--apply writes the matched links, --unlink removes them."
    )

    def add_arguments(self, parser):
        parser.add_argument("--league", required=True, help="the league's slug")
        parser.add_argument(
            "--list",
            dest="listing",
            action="store_true",
            help="one line per person and official",
        )
        write = parser.add_mutually_exclusive_group()
        write.add_argument(
            "--apply",
            action="store_true",
            help="set Person.user for the matched people (refused while ambiguous)",
        )
        parser.add_argument(
            "--expect-matched",
            type=int,
            metavar="N",
            help="with --apply: the reviewed audit's matched count",
        )
        write.add_argument(
            "--unlink",
            action="store_true",
            help="rollback: Person.user back to NULL for the league's people",
        )

    def handle(self, *args, league, listing, apply, unlink, expect_matched, **opts):
        if apply and expect_matched is None:
            raise CommandError(
                "--apply needs --expect-matched N from the reviewed audit"
            )
        if expect_matched is not None and not apply:
            raise CommandError("--expect-matched goes with --apply")
        if unlink and listing:
            raise CommandError("--unlink prints no listing; run --list first")
        try:
            target = League.objects.get(slug=league)
        except League.DoesNotExist:
            raise CommandError(f"no league {league!r}")
        if unlink:
            cleared = unlink_league(target)
            self.stdout.write(f"league {target.slug}: unlinked={cleared}")
            return
        audit = audit_league(target)
        counts = audit.counts()
        self.stdout.write(
            f"league {target.slug}: people matched={counts[MATCHED]} "
            f"ambiguous={counts[AMBIGUOUS]} unmatched={counts[UNMATCHED]}; "
            f"user profiles={counts['profiles']}; "
            f"officials linked={counts['officials_linked']} "
            f"unlinked={counts['officials_unlinked']}"
        )
        if listing:
            self._list(audit)
        if apply:
            if counts[MATCHED] != expect_matched:
                raise CommandError(
                    f"refused, nothing written: matched={counts[MATCHED]}, the "
                    f"reviewed audit had {expect_matched}; review the audit again"
                )
            try:
                applied = apply_links(audit)
            except LinksRefused as refused:
                raise CommandError(f"refused, nothing written: {refused}")
            self.stdout.write(
                f"league {target.slug}: applied linked={len(applied.linked)} "
                f"already={len(applied.kept)}"
            )

    def _list(self, audit):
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
