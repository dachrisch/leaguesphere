"""``roster_parity_check`` -- passcheck's frozen snapshot against roster's tables.

Since the R2 cutover roster owns the roster tables and passcheck's copies are a
**frozen rollback snapshot**. This command is the alpha gate's evidence that the
copy is faithful, in two layers:

- **snapshot** -- every row passcheck froze, compared column by column with
  roster's row of the same primary key. A frozen row missing from roster, or a
  value that differs, is *drift*: data the copy lost or mangled. A row that only
  roster has is **roster-only** -- expected, because roster is the system of
  record and its writes do not flow back into the frozen copy.
- **read** -- the *verification* read, for one gameday / season / league (or all
  gamedays): the players the port answers, with their roster jersey, the jersey
  worn that day and the selection, against the same question asked of
  passcheck's frozen tables. This is what a pass check shows on the field, so a
  difference is drift even when both tables are intact.

The read goes through ``core.roster_port`` -- the same entry point passcheck's
verification uses -- so the command proves the path consumers take, not a
private query. Passcheck's frozen models are read by *name*
(``apps.get_model``), like :mod:`roster.legacy_copy`, because the two apps are
siblings and must not import each other.

Exit code 1 on drift, 0 when snapshot and read agree.

The snapshot loads each table into memory (the largest is participation, ~26 000
rows on the production clone): this is an operator's one-off command, never a
request path, and comparing two whole tables is what makes the check honest.
"""

from dataclasses import dataclass, field

from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from core import roster_port
from gamedays.models import Gameday, Gameinfo, Gameresult
from roster.legacy_copy import LEGACY_MODELS, ROSTER_APP, source_model

READ_FIELDS = ("jersey_number", "gameday_jersey", "is_selected")
SCOPE_NOTE = (
    "no read comparison: pass --gameday, --season, --league or --all-gamedays "
    "to ask what verification would see"
)


@dataclass
class ModelParity:
    """One frozen model against its roster twin."""

    label: str
    frozen: int = 0
    roster: int = 0
    missing: list = field(default_factory=list)
    differing: list = field(default_factory=list)  # (pk, field, frozen, roster)
    roster_only: list = field(default_factory=list)
    note: str = ""

    @property
    def drift(self) -> bool:
        return bool(self.missing or self.differing)


@dataclass
class ReadParity:
    """One gameday/team pair: the port's answer against the frozen read."""

    gameday: int
    team: int
    missing: list = field(default_factory=list)
    differing: list = field(default_factory=list)  # (pk, field, frozen, roster)
    roster_only: list = field(default_factory=list)

    @property
    def drift(self) -> bool:
        return bool(self.missing or self.differing)


def compared_columns(frozen, current):
    """The columns both tables have, minus the primary key (the join key)."""
    frozen_fields = {f.attname for f in frozen._meta.concrete_fields}
    return [
        f.attname
        for f in current._meta.concrete_fields
        if f.attname != current._meta.pk.attname and f.attname in frozen_fields
    ]


def rows_by_pk(model, columns):
    """Every row of ``model`` as ``{pk: {column: value}}``, in fixed chunks."""
    pk = model._meta.pk.attname
    rows = model.objects.values(pk, *columns).iterator(chunk_size=2000)
    return {row[pk]: row for row in rows}


def model_parity(name, frozen):
    """Compare one frozen model with roster's model of the same name."""
    current = apps.get_model(ROSTER_APP, name)
    if frozen is None:
        return ModelParity(name, note="no frozen table on this schema")
    columns = compared_columns(frozen, current)
    old = rows_by_pk(frozen, columns)
    new = rows_by_pk(current, columns)
    missing, differing = [], []
    for pk, row in old.items():
        other = new.get(pk)
        if other is None:
            missing.append(pk)
            continue
        differing.extend(
            (pk, column, row[column], other[column])
            for column in columns
            if row[column] != other[column]
        )
    return ModelParity(
        label=name,
        frozen=len(old),
        roster=len(new),
        missing=sorted(missing),
        differing=differing,
        roster_only=sorted(set(new) - set(old)),
    )


def gameday_teams(gameday, only_team=None):
    """The teams whose roster this gameday asks for: players and officials."""
    teams = set(
        Gameresult.objects.filter(gameinfo__gameday=gameday).values_list(
            "team_id", flat=True
        )
    )
    teams |= set(
        Gameinfo.objects.filter(gameday=gameday)
        .exclude(officials=None)
        .values_list("officials_id", flat=True)
    )
    if only_team is not None:
        # one team asked for: the scope is empty when it is not on the gameday
        teams &= {only_team}
    return sorted(teams)


def frozen_read(frozen_playerlist, frozen_participation, team_id, gameday):
    """The pre-R2 verification read, re-expressed over the frozen tables."""
    jerseys = dict(
        frozen_participation.objects.filter(
            gameday=gameday, playerlist__team_id=team_id
        ).values_list("playerlist_id", "gameday_jersey")
    )
    rows = frozen_playerlist.objects.filter(
        team_id=team_id, joined_on__lte=gameday.date
    ).filter(Q(left_on__isnull=True) | Q(left_on__gt=gameday.date))
    return {
        row.pk: {
            "jersey_number": row.jersey_number,
            "gameday_jersey": jerseys.get(row.pk),
            "is_selected": row.pk in jerseys,
        }
        for row in rows.only("pk", "jersey_number")
    }


def port_read(team_id, gameday):
    """The same question through ``core.roster_port`` -- verification's path."""
    rows = roster_port.roster_for_gameday(team_id, gameday.pk, on_date=gameday.date)
    return {
        row["id"]: {
            "jersey_number": row["jersey_number"],
            "gameday_jersey": row["gameday_jersey"],
            "is_selected": bool(row["is_selected"]),
        }
        for row in rows
    }


def read_parity(frozen_playerlist, frozen_participation, team_id, gameday):
    frozen = frozen_read(frozen_playerlist, frozen_participation, team_id, gameday)
    current = port_read(team_id, gameday)
    missing, differing = [], []
    for pk, row in frozen.items():
        other = current.get(pk)
        if other is None:
            missing.append(pk)
            continue
        differing.extend(
            (pk, name, row[name], other[name])
            for name in READ_FIELDS
            if row[name] != other[name]
        )
    return ReadParity(
        gameday=gameday.pk,
        team=team_id,
        missing=sorted(missing),
        differing=differing,
        roster_only=sorted(set(current) - set(frozen)),
    )


def model_lines(parity):
    lines = [
        f"passcheck.{parity.label} pk={pk}: missing in roster" for pk in parity.missing
    ]
    lines.extend(
        f"passcheck.{parity.label} pk={pk}: {name} frozen={old!r} roster={new!r}"
        for pk, name, old, new in parity.differing
    )
    return lines


def read_lines(parity):
    scope = f"read gameday={parity.gameday} team={parity.team}"
    lines = [f"{scope} pk={pk}: missing from the port answer" for pk in parity.missing]
    lines.extend(
        f"{scope} pk={pk}: {name} frozen={old!r} roster={new!r}"
        for pk, name, old, new in parity.differing
    )
    return lines


def capped(lines, limit):
    """At most ``limit`` drift lines; 0 means all of them."""
    if limit and len(lines) > limit:
        return lines[:limit] + [f"  ... +{len(lines) - limit} more"]
    return lines


class Command(BaseCommand):
    help = "Compare passcheck's frozen roster snapshot with roster's tables"

    def add_arguments(self, parser):
        parser.add_argument("--gameday", type=int, help="compare one gameday")
        parser.add_argument("--season", type=int, help="compare a season's gamedays")
        parser.add_argument("--league", type=int, help="compare a league's gamedays")
        parser.add_argument(
            "--team", type=int, help="restrict the read comparison to one team"
        )
        parser.add_argument(
            "--all-gamedays",
            action="store_true",
            help="compare the read of every gameday (slow on a full database)",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=20,
            help="drift lines to print in total; 0 prints all of them",
        )

    def handle(self, *args, **options):
        if not roster_port.reader_registered():
            raise CommandError(
                "roster port is not registered: nothing to compare the read with "
                "(is 'roster' in INSTALLED_APPS?)"
            )
        gamedays = self._gamedays(options)
        frozen_models = {
            name: source_model(apps.get_model, name) for name in LEGACY_MODELS
        }
        parities = [model_parity(name, frozen_models[name]) for name in LEGACY_MODELS]
        reads = self._reads(gamedays, options["team"], frozen_models)
        self._report(parities, reads, options["limit"])
        drift = [parity for parity in parities if parity.drift] + [
            parity for parity in reads or () if parity.drift
        ]
        if drift:
            raise CommandError(
                "drift between passcheck's frozen snapshot and roster", returncode=1
            )

    def _gamedays(self, options):
        for option, lookup in (
            ("gameday", {"pk": options["gameday"]} if options["gameday"] else None),
            ("season", {"season_id": options["season"]} if options["season"] else None),
            ("league", {"league_id": options["league"]} if options["league"] else None),
        ):
            if lookup is None:
                continue
            found = Gameday.objects.filter(**lookup)
            if not found.exists():
                raise CommandError(
                    f"no gameday matches --{option} {list(lookup.values())[0]}"
                )
            return found
        if options["all_gamedays"]:
            return Gameday.objects.all()
        return None

    def _reads(self, gamedays, only_team, frozen_models):
        if gamedays is None:
            return None
        frozen_playerlist = frozen_models["Playerlist"]
        frozen_participation = frozen_models["PlayerlistGameday"]
        if frozen_playerlist is None or frozen_participation is None:
            return []
        reads = []
        for gameday in gamedays.order_by("pk").iterator(chunk_size=200):
            for team_id in gameday_teams(gameday, only_team):
                reads.append(
                    read_parity(
                        frozen_playerlist, frozen_participation, team_id, gameday
                    )
                )
        return reads

    def _report(self, parities, reads, limit):
        write = self.stdout.write
        write("roster parity check: passcheck's frozen snapshot vs roster")
        write("")
        write(
            f"{'model':34} {'frozen':>7} {'roster':>7} {'missing':>8} "
            f"{'differ':>7} {'roster-only':>12}"
        )
        for parity in parities:
            if parity.note:
                write(f"passcheck.{parity.label:24} {'-':>7} {'-':>7}   {parity.note}")
                continue
            write(
                f"passcheck.{parity.label:24} {parity.frozen:>7} {parity.roster:>7} "
                f"{len(parity.missing):>8} {len(parity.differing):>7} "
                f"{len(parity.roster_only):>12}"
            )
        write("")
        if reads is None:
            write(SCOPE_NOTE)
        else:
            pairs = len(reads)
            drifted = [parity for parity in reads if parity.drift]
            write(f"read parity: {pairs} gameday/team pair(s), {len(drifted)} drifted")
        lines = []
        for parity in parities:
            lines.extend(model_lines(parity))
        for parity in reads or ():
            lines.extend(read_lines(parity))
        if lines:
            write("")
            write(
                "drift: passcheck holds a row roster lost or changed; roster-only "
                "rows are alpha writes and not drift"
            )
            for line in capped(lines, limit):
                write(f"DRIFT {line}")
        if not any(parity.drift for parity in parities) and not any(
            parity.drift for parity in reads or ()
        ):
            write("")
            write("no drift: roster answers what passcheck's frozen snapshot holds")
