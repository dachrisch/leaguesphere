"""Summarise a shadow weekend from the ``authz.shadow`` log lines (R43, pre-check D1).

Reads the lines ``access.shadow`` writes (a log export: files, or stdin with
``-``; a prefix such as a timestamp or container name is ignored) and prints,
per area: the compared decisions (each counted once, from the ``league=*``
lines) against the area's floor,
the widening disagreements split into intended and unintended, and the
narrowing ones. An area below its floor is *not exercised*, never green.
Exits 1 when any widening is unintended: that fails the go-live gate. With
``--strict`` it exits 2 when no widening is unintended but an area with an R43
floor is not exercised, so a pipeline can enforce the floor too.

    manage.py report_authz_disagreements weekend.log
    docker logs web 2>&1 | manage.py report_authz_disagreements -
"""

import re
import sys
from collections import Counter, defaultdict

from django.core.management.base import BaseCommand, CommandError

from access import actions as catalogue
from access.shadow import (
    ALL_LEAGUES,
    DECISIONS,
    DISAGREEMENT,
    NARROWING,
    NONE,
    WIDENING,
)

# R43: at least 100 decisions per weekend in these areas; every other compared
# area must have at least one, or it is not exercised either.
FLOORS = {"gamedays": 100, "scoring": 100, "rosters": 100, "officials": 100}
DEFAULT_FLOOR = 1
# `people` has no legacy path: proven by the R4 tests, not by this gate.
AREAS = tuple(a for a in catalogue.AREAS if a not in ("people", "team-accounts"))

_FIELD = re.compile(r"(\w+)=(\S+)")


def parse(lines):
    """``(decisions, disagreements)`` from log lines; other lines are skipped."""
    decisions = Counter()
    disagreements = []
    for line in lines:
        if DECISIONS in line:
            fields = dict(_FIELD.findall(line.split(DECISIONS, 1)[1]))
            if fields.get("league") != ALL_LEAGUES:
                continue  # per-league lines are for visibility only
            try:
                decisions[fields["area"]] += int(fields["n"])
            except (KeyError, ValueError):
                continue
        elif DISAGREEMENT in line:
            fields = dict(_FIELD.findall(line.split(DISAGREEMENT, 1)[1]))
            if "kind" in fields and "area" in fields:
                disagreements.append(fields)
    return decisions, disagreements


def summarise(decisions, disagreements, floors):
    """One row per area: decisions, floor, status and disagreement counts."""
    split = defaultdict(Counter)
    for row in disagreements:
        if row["kind"] == WIDENING:
            bucket = "unintended" if row.get("intended", NONE) == NONE else "intended"
        else:
            bucket = NARROWING
        split[row["area"]][bucket] += 1
    rows = []
    for area in AREAS:
        floor = floors.get(area, DEFAULT_FLOOR)
        counts = split[area]
        if counts["unintended"]:
            status = "FAIL"
        elif decisions[area] < floor:
            status = "not exercised"
        else:
            status = "ok"
        rows.append(
            {
                "area": area,
                "decisions": decisions[area],
                "floor": floor,
                "status": status,
                "unintended": counts["unintended"],
                "intended": counts["intended"],
                "narrowing": counts[NARROWING],
            }
        )
    return rows


class Command(BaseCommand):
    help = (
        "Summarise authz.shadow log lines per area; exit 1 on an unintended widening."
    )

    def add_arguments(self, parser):
        parser.add_argument("logs", nargs="+", help="log files, or - for stdin")
        parser.add_argument(
            "--floor",
            action="append",
            default=[],
            metavar="AREA=N",
            help="override an area's minimum decision count",
        )
        parser.add_argument(
            "--strict",
            action="store_true",
            help="exit 2 when an area with an R43 floor is not exercised",
        )

    def handle(self, *args, **options):
        floors = dict(FLOORS)
        for item in options["floor"]:
            area, _, value = item.partition("=")
            if area not in AREAS or not value.isdigit():
                raise CommandError(f"bad --floor {item!r}: use AREA=N")
            floors[area] = int(value)
        lines = []
        for name in options["logs"]:
            if name == "-":
                lines.extend(sys.stdin)
                continue
            try:
                with open(name, encoding="utf-8", errors="replace") as handle:
                    lines.extend(handle)
            except OSError as error:
                raise CommandError(f"cannot read {name}: {error}")
        decisions, disagreements = parse(lines)
        rows = summarise(decisions, disagreements, floors)
        self._print(rows, disagreements)
        if any(row["unintended"] for row in rows):
            sys.exit(1)
        if options["strict"] and any(
            row["status"] == "not exercised" and row["area"] in FLOORS for row in rows
        ):
            sys.exit(2)

    def _print(self, rows, disagreements):
        out = self.stdout
        out.write(
            f"{'area':<15}{'decisions':>10}{'floor':>7}  {'status':<14}"
            f"{'unintended':>11}{'intended':>9}{'narrowing':>10}"
        )
        for r in rows:
            out.write(
                f"{r['area']:<15}{r['decisions']:>10}{r['floor']:>7}  {r['status']:<14}"
                f"{r['unintended']:>11}{r['intended']:>9}{r['narrowing']:>10}"
            )
        unintended = Counter(
            (d["area"], d.get("action", NONE), d.get("rule", NONE))
            for d in disagreements
            if d["kind"] == WIDENING and d.get("intended", NONE) == NONE
        )
        if unintended:
            out.write("\nunintended widenings (area action rule: count):")
            for (area, action, rule), n in sorted(unintended.items()):
                out.write(f"  {area} {action} {rule}: {n}")
