"""Day-one grants for one league from its reviewed CSV (R2-4, D7).

    manage.py seed_roles --league <slug> --propose <file outside the repo> [--season <slug>]
    manage.py seed_roles --league <slug> --csv <file> [--dry-run]
    manage.py seed_roles --league <slug> --csv <file> --revoke [--platform]

``--propose`` writes the proposal for the league's review: one row per proposed
grant with its sources, and every staff account with an empty verdict. After
the review, ``--csv`` creates the grants marked ``grant`` (idempotent, all or
nothing) and records each one's source on its ``RoleAudit`` row; ``--dry-run``
validates and prints the same lines without writing. ``--revoke`` is the
rollback: it revokes the CSV's grants that the seed made (audited); platform
grants, which every league's CSV shares, only with ``--platform``. The rules
are in ``access/service/seed.py``. Its output names users by id; a refused CSV
is quoted by line, with the file's own cells.
"""

from django.core.management.base import BaseCommand, CommandError

from access.service import seed as seeding
from gamedays.models import League, Season


class Command(BaseCommand):
    help = "Propose, seed or revoke one league's day-one grants (reviewed CSV)."

    def add_arguments(self, parser):
        parser.add_argument("--league", required=True, help="the league's slug")
        mode = parser.add_mutually_exclusive_group(required=True)
        mode.add_argument("--csv", help="the reviewed CSV to seed from")
        mode.add_argument(
            "--propose", metavar="FILE", help="write the proposal (outside the repo)"
        )
        parser.add_argument(
            "--season", help="with --propose: the season (default: latest finished)"
        )
        write = parser.add_mutually_exclusive_group()
        write.add_argument("--dry-run", action="store_true", help="write nothing")
        write.add_argument(
            "--revoke", action="store_true", help="rollback: revoke the CSV's grants"
        )
        parser.add_argument(
            "--platform",
            action="store_true",
            help="with --revoke: also the platform grants (shared by every league)",
        )

    def handle(
        self, *args, league, csv, propose, season, dry_run, revoke, platform, **opts
    ):
        if propose and (dry_run or revoke):
            raise CommandError("--dry-run and --revoke go with --csv")
        if platform and not revoke:
            raise CommandError("--platform goes with --revoke")
        if csv and season:
            raise CommandError("--season goes with --propose")
        try:
            target = League.objects.get(slug=league)
        except League.DoesNotExist:
            raise CommandError(f"no league {league!r}")
        try:
            if propose:
                self._propose(target, propose, season)
            else:
                self._seed(target, csv, dry_run, revoke, platform)
        except seeding.SeedError as error:
            raise CommandError(str(error))

    def _propose(self, league, path, season_slug):
        if season_slug:
            season = Season.objects.filter(slug=season_slug).first()
            if season is None:
                raise CommandError(f"no season {season_slug!r}")
        else:
            season = seeding.latest_season()
            if season is None:
                raise CommandError("no season with a finished game; pass --season")
        rows = seeding.propose(league, season)
        written = seeding.write_proposal(rows, path)
        open_rows = sum(1 for proposal, _, _ in rows if not proposal.verdict)
        self.stdout.write(
            f"league {league.slug} season {season.slug}: proposed={len(rows)} "
            f"to review={open_rows} -> {written}"
        )

    def _seed(self, league, path, dry_run, revoke, platform):
        try:
            with open(path, newline="", encoding="utf-8-sig") as handle:
                rows = seeding.read_csv(league, handle)
        except OSError as error:
            raise CommandError(f"cannot read {path}: {error}")
        if revoke:
            revoked = seeding.unseed(rows, platform=platform)
            self.stdout.write(f"league {league.slug}: revoked={revoked}")
            return
        result = seeding.seed(rows, dry_run=dry_run)
        verb = "would create" if dry_run else "created"
        for label, group in ((verb, result.created), ("exists", result.existing)):
            for row in group:
                scope = row.key()[2]
                self.stdout.write(
                    f"{label} user={row.user.pk} {row.preset} {scope} "
                    f"source={row.source}"
                )
        self.stdout.write(
            f"league {league.slug}: {verb}={len(result.created)} "
            f"exists={len(result.existing)}; system admins={result.system_admins}"
        )
        if result.system_admins < 2:
            self.stdout.write(
                self.style.WARNING(
                    "fewer than two SYSTEM_ADMINs: name them in the CSV "
                    "(the admin area refuses to go on without two)"
                )
            )
