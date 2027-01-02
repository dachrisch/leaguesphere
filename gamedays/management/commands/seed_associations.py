"""Seed the association hierarchy and explicit league ownership.

Run with ``--dry-run`` first to review the mapping and the unassigned report.
The command is idempotent and never derives an association from a team: a
league without an explicit mapping stays NULL.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from gamedays.models import Association, Club, League, Team

ROOT = ("IFAF", "International Federation of American Football")
FEDERAL = ("AFVD", "American Football Verband Deutschland")
INTERNATIONAL = {"LUX", "SAFV", "BAFL"}
HIDDEN_ABBR = "OHNE"

# Explicit league ownership.  Anything not listed here stays unassigned for
# the owner to review; regional/ambiguous leagues are deliberately not guessed.
LEAGUE_ASSOCIATION_NAMES = {
    "afvd schul flag bowl": "AFVD",
    "schul flag bowl": "AFVD",
}
LEAGUE_PREFIX_ASSOCIATIONS = {
    "dfFL".lower(): "AFVD",
}
# Pure state leagues: a unique association name/abbr token in the league name.
STATE_LEAGUE_TOKENS = (
    ("Bayern", "AFVBy"),
    ("Bayerisch", "AFVBy"),
    ("Berlin", "AFVBerlin"),
    ("Brandenburg", "AFVBB"),
    ("Bremen", "AFVBremen"),
    ("Hamburg", "AFVHH"),
    ("Hessen", "AFVH"),
    ("Mecklenburg", "AFVMV"),
    ("Niedersachsen", "AFVN"),
    ("Nordrhein", "AFCVNRW"),
    ("Westfalen", "AFVW"),
    ("Rheinland", "AFVRP"),
    ("Pfalz", "AFVRP"),
    ("Saarland", "AFVS"),
    ("Sachsen", "AFVSachsen"),
    ("Sachsen-Anhalt", "AFVSA"),
    ("Schleswig", "AFVSH"),
    ("Thüringen", "AFVTH"),
    ("Württemberg", "AFVWUE"),
)


class Command(BaseCommand):
    help = "Seed IFAF/AFVD, association parents and explicit league ownership."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report intended changes without writing anything.",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        with transaction.atomic():
            created, updated = self._seed_hierarchy(dry_run)
            mapped = self._seed_leagues(dry_run)
            if dry_run:
                transaction.set_rollback(True)
        self.stdout.write(
            f"associations: {created} created, {updated} updated; "
            f"leagues mapped: {mapped}"
        )
        self._report_unassigned()
        self._report_other_associations()

    def _ensure(self, abbr, name, *, dry_run):
        existing = Association.objects.filter(abbr=abbr).first()
        if existing is not None:
            return existing, False
        if dry_run:
            return Association(abbr=abbr, name=name), True
        return Association.objects.create(abbr=abbr, name=name), True

    def _seed_hierarchy(self, dry_run):
        root, c1 = self._ensure(*ROOT, dry_run=dry_run)
        federal, c2 = self._ensure(*FEDERAL, dry_run=dry_run)
        created = int(c1) + int(c2)
        updated = 0
        if federal.parent_id != root.pk:
            federal.parent = root
            updated += 1
            if not dry_run:
                federal.save(update_fields=["parent"])
        for assoc in Association.objects.exclude(
            pk__in=[p.pk for p in (root, federal) if p.pk]
        ).order_by("pk"):
            if assoc.abbr == HIDDEN_ABBR:
                if assoc.parent_id is not None:
                    assoc.parent = None
                    updated += 1
                    if not dry_run:
                        assoc.save(update_fields=["parent"])
                continue
            desired = root if assoc.abbr in INTERNATIONAL else federal
            if assoc.parent_id != desired.pk:
                assoc.parent = desired
                updated += 1
                if not dry_run:
                    assoc.save(update_fields=["parent"])
        return created, updated

    def _target_association_abbr(self, league) -> str | None:
        name = (league.name or "").strip()
        lower = name.casefold()
        if lower in LEAGUE_ASSOCIATION_NAMES:
            return LEAGUE_ASSOCIATION_NAMES[lower]
        for prefix, abbr in LEAGUE_PREFIX_ASSOCIATIONS.items():
            if lower.startswith(prefix):
                return abbr
        for token, abbr in STATE_LEAGUE_TOKENS:
            if token.casefold() in lower:
                return abbr
        return None

    def _seed_leagues(self, dry_run):
        if dry_run:
            associations = {a.abbr: a for a in Association.objects.all()}
            for abbr, name in (ROOT, FEDERAL):
                associations.setdefault(abbr, Association(abbr=abbr, name=name))
        else:
            associations = {a.abbr: a for a in Association.objects.all()}
        mapped = 0
        for league in League.objects.filter(association__isnull=True):
            abbr = self._target_association_abbr(league)
            if not abbr:
                continue
            assoc = associations.get(abbr)
            if assoc is None:
                self.stdout.write(f"skip {league.name}: unknown association {abbr}")
                continue
            if not dry_run:
                league.association = assoc
                league.save(update_fields=["association"])
            mapped += 1
            self.stdout.write(f"league {league.name!r} -> {abbr}")
        return mapped

    def _report_unassigned(self):
        leagues = list(
            League.objects.filter(association__isnull=True)
            .order_by("name")
            .values_list("name", flat=True)
        )
        teams = Team.objects.filter(association__isnull=True).count()
        clubs = Club.objects.filter(association__isnull=True).count()
        self.stdout.write(
            f"unassigned: {len(leagues)} leagues, {teams} teams, {clubs} clubs"
        )
        for name in leagues:
            self.stdout.write(f"  league: {name}")

    def _report_other_associations(self):
        known = {ROOT[0], FEDERAL[0]}
        others = list(
            Association.objects.exclude(abbr__in=known)
            .order_by("abbr")
            .values_list("abbr", flat=True)
        )
        if others:
            self.stdout.write("associations: " + ", ".join(others))
