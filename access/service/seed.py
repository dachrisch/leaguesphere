"""Day-one grants from a reviewed CSV per league (R2-4, D7, D13, D38, D41, D42).

Two steps, both run by ``seed_roles``:

1. **Propose** (``--propose <file>``): read who does the league's work today and
   write one CSV row per proposed grant. The file holds usernames, so it is
   written outside the repository and never committed.
2. **Seed** (``--csv <file>``): after the league's review (pre-check B7), create
   the ``Grant`` rows the CSV marks ``grant``, each through
   ``Grant.objects.grant(by=SYSTEM, source=...)``, so its ``RoleAudit`` row
   records the proposal source (``report_authz_disagreements`` reads it to tell
   intended widenings from unintended ones). The CSV is also the only way the
   first ``SYSTEM_ADMIN``\\ s exist: R66 refuses self-grants.

Proposal sources (plan R2-4, regression check §3), in the order that picks a
row's ``source`` when several propose the same grant:

==================== ========================== ===================================
source               who                        proposed grant (verdict)
==================== ========================== ===================================
``offd``             the ``offd`` account       ``OFFICIALS_COORDINATOR`` (grant)
association_account  username == an            ``ASSOCIATION_OFFICIALS``
                     ``Association.abbr``       (association, grant, D38)
team_account         username == a team's name  ``TEAM_ACCOUNT(team)`` (grant, D42)
teammanager_row      a "Teammanager" row on a   ``TEAM_MANAGER(team)`` (grant)
                     profile of the team
gameday_author       ``Gameday.author``         ``LEAGUE_ADMIN`` (grant, D7)
teamlog_author       ``TeamLog.author``         ``LEAGUE_ADMIN`` (to review)
event_author         ``GameEvent.author``       ``LEAGUE_ADMIN`` (to review)
transfer_approver    ``PlayerlistTransfer.``    ``LEAGUE_ADMIN`` (to review)
                     ``approved_by``
passcheck_user       ``PasscheckVerification.`` ``LEAGUE_ADMIN`` (to review)
                     ``user``
profile_team         ``UserProfile.team``       ``TEAM_MANAGER(team)`` (to review,
                     without a "Teammanager"    D41)
                     row
staff                every ``is_staff`` or      no preset: the reviewers set the
                     ``is_superuser`` user      role or ``skip`` (B4)
==================== ========================== ===================================

``named`` marks a row the reviewers added themselves (the ``SYSTEM_ADMIN``\\ s,
officials coordinators besides ``offd``); ``demo`` is the demo seeds' own.

The league's teams and its activity are those of one season: by default the
newest season with a finished game (the plan's ``latest``, §2.2). User 1 is
never proposed and never seeded (``Gameday.author`` and the other activity
authors default to pk 1). The activity sources skip accounts that already get
a team or officials row (a team account scoring its games is no league admin).
``is_staff`` is never read for a decision and never written (D7).
"""

import csv
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q

from access import actions as catalogue
from access.models import SYSTEM, Grant, RoleAudit

REPO_ROOT = Path(__file__).resolve().parents[2]
USER_ONE = 1  # the activity authors' default: never a real proposal
PLATFORM_SCOPE = catalogue.scope_key_of(None, None)  # "sys"

GRANT, SKIP = "grant", "skip"
VERDICTS = (GRANT, SKIP)

NAMED = "named"
DEMO = "demo"
# priority order: the first source of a merged row becomes its ``source``
SOURCE_PRESETS = {
    "offd": "OFFICIALS_COORDINATOR",
    "association_account": "ASSOCIATION_OFFICIALS",
    "team_account": "TEAM_ACCOUNT",
    "teammanager_row": "TEAM_MANAGER",
    "gameday_author": "LEAGUE_ADMIN",
    "teamlog_author": "LEAGUE_ADMIN",
    "event_author": "LEAGUE_ADMIN",
    "transfer_approver": "LEAGUE_ADMIN",
    "passcheck_user": "LEAGUE_ADMIN",
    "profile_team": "TEAM_MANAGER",
    "staff": "",
}
SOURCES = (NAMED,) + tuple(SOURCE_PRESETS)
PROPOSED_SOURCES = tuple(SOURCE_PRESETS)
# what a shared account (one password, several people) may be proposed for:
# its shared role, and a staff verdict (B4); never a role with people.manage
SHARED_SOURCES = frozenset({"offd", "association_account", "team_account", "staff"})
# sources whose proposal is clear enough to start as ``grant``; the rest start
# empty, and the seed refuses an empty verdict
GRANTED_BY_DEFAULT = frozenset(
    {"offd", "association_account", "team_account", "teammanager_row", "gameday_author"}
)
ACTIVITY = ("teamlog_author", "event_author", "transfer_approver", "passcheck_user")

FIELDS = (
    "username",
    "preset",
    "team",
    "source",
    "evidence",
    "verdict",
    "association",
)
REQUIRED_FIELDS = (
    "username",
    "preset",
    "team",
    "source",
    "verdict",
    "association",
)


class SeedError(ValueError):
    """A refused proposal path or CSV; nothing was written."""


# --- propose -----------------------------------------------------------------


@dataclass
class Proposal:
    """One proposed grant and every source that proposes it."""

    user_id: int
    preset: str
    team_id: Optional[int]
    association_id: Optional[int] = None
    association_label: str = ""
    sources: List[str] = field(default_factory=list)

    @property
    def source(self) -> str:
        return min(self.sources, key=SOURCES.index)

    @property
    def verdict(self) -> str:
        return GRANT if GRANTED_BY_DEFAULT & set(self.sources) else ""


def _model(label: str):
    return apps.get_model(*label.split("."))


def latest_season():
    """The newest season with a finished game (plan §2.2's ``latest``)."""
    return (
        _model("gamedays.Season")
        .objects.filter(gameday__gameinfo__gameFinished__isnull=False)
        .distinct()
        .order_by("-slug")
        .first()
    )


def _league_teams(league, season) -> Dict[int, str]:
    """The league's teams in ``season`` (``SeasonLeagueTeam``), id -> name."""
    through = _model("gamedays.SeasonLeagueTeam").teams.through
    return dict(
        through.objects.filter(
            seasonleagueteam__league=league, seasonleagueteam__season=season
        ).values_list("team_id", "team__name")
    )


def _activity(league, season, teams) -> Dict[str, Iterable[int]]:
    """The users behind the league's work in ``season``, per activity source."""
    games = {"gameday__league": league, "gameday__season": season}
    return {
        "gameday_author": _model("gamedays.Gameday").objects.filter(
            league=league, season=season
        ),
        "teamlog_author": _model("gamedays.TeamLog").objects.filter(
            **{f"gameinfo__{k}": v for k, v in games.items()}
        ),
        "event_author": _model("gameevents.GameEvent").objects.filter(
            **{f"game__{k}": v for k, v in games.items()}
        ),
        # a transfer has no league: its destination team's league (plan q3)
        "transfer_approver": _model("roster.PlayerlistTransfer")
        .objects.exclude(approved_by=None)
        .filter(new_team__in=list(teams)),
        "passcheck_user": _model("passcheck.PasscheckVerification").objects.filter(
            **games
        ),
    }


def _author_ids(source: str, rows) -> List[int]:
    column = {"transfer_approver": "approved_by_id", "passcheck_user": "user_id"}
    name = column.get(source, "author_id")
    return list(rows.values_list(name, flat=True).distinct().order_by())


def propose(league, season) -> List[Tuple[Proposal, str, str]]:
    """Every proposed grant of ``league`` as ``(proposal, username, team name)``."""
    User = get_user_model()
    teams = _league_teams(league, season)
    found: Dict[Tuple[int, str, Optional[int], Optional[int]], Proposal] = {}

    shared: Set[int] = set()  # offd, association and team accounts

    def add(
        source: str,
        user_id: Optional[int],
        team_id: Optional[int] = None,
        association_id: Optional[int] = None,
        association_label: str = "",
    ):
        if user_id is None or user_id == USER_ONE:
            return
        if user_id in shared and source not in SHARED_SOURCES:
            return  # D42: a shared password gets its shared role only
        preset = SOURCE_PRESETS[source]
        key = (user_id, preset, team_id, association_id)
        # each source yields a user (and team) once: its queries are distinct
        found.setdefault(
            key,
            Proposal(user_id, preset, team_id, association_id, association_label),
        ).sources.append(source)

    for user_id in User.objects.filter(username="offd").values_list("pk", flat=True):
        add("offd", user_id)
        shared.add(user_id)
    associations = dict(
        _model("gamedays.Association").objects.values_list("abbr", "pk")
    )
    for user_id, username in User.objects.filter(username__in=associations).values_list(
        "pk", "username"
    ):
        add(
            "association_account",
            user_id,
            association_id=associations[username],
            association_label=username,
        )
        shared.add(user_id)
    # case-insensitive, as officials/account_link.py: the same on every collation
    by_name = {name.casefold(): pk for pk, name in teams.items()}
    same_name = Q(pk__in=[])
    for name in teams.values():
        same_name |= Q(username__iexact=name)
    for user_id, username in User.objects.filter(same_name).values_list(
        "pk", "username"
    ):
        add("team_account", user_id, by_name[username.casefold()])
        shared.add(user_id)

    profiles = _model("gamedays.UserProfile").objects
    # a "Teammanager" row on a profile without a user links nobody; left in,
    # its NULL would make the D41 ``NOT IN`` below match no one at all
    managers = _model("gamedays.UserPermissions").objects.filter(
        permission__name="Teammanager", user__user__isnull=False
    )
    for user_id, team_id in (
        managers.filter(user__team__in=list(teams))
        .values_list("user__user_id", "user__team_id")
        .distinct()
    ):
        add("teammanager_row", user_id, team_id)
    # D41 reads an account: a "Teammanager" row on any profile is enough
    for user_id, team_id in (
        profiles.filter(team__in=list(teams), user__isnull=False)
        .exclude(user__in=managers.values("user__user"))
        .values_list("user_id", "team_id")
        .distinct()
    ):
        add("profile_team", user_id, team_id)

    covered = {key[0] for key in found}  # shared and team-level accounts
    for source, rows in _activity(league, season, teams).items():
        for user_id in _author_ids(source, rows):
            if source == "gameday_author" or user_id not in covered:
                add(source, user_id)  # add() still drops a shared account

    staff = User.objects.filter(Q(is_staff=True) | Q(is_superuser=True))
    for user_id in staff.values_list("pk", flat=True):
        add("staff", user_id)

    names = dict(
        User.objects.filter(pk__in={key[0] for key in found}).values_list(
            "pk", "username"
        )
    )
    rows = sorted(
        found.values(),
        key=lambda p: (SOURCES.index(p.source), names[p.user_id], p.preset),
    )
    return [(p, names[p.user_id], teams.get(p.team_id, "")) for p in rows]


def write_proposal(rows: Sequence[Tuple[Proposal, str, str]], path) -> Path:
    """Write the proposal CSV; refused inside the repository (personal data)."""
    target = Path(path).resolve()
    if target == REPO_ROOT or REPO_ROOT in target.parents:
        raise SeedError(
            f"refused: {target} is inside the repository; the proposal holds "
            "usernames and is never committed. Write it outside."
        )
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(FIELDS)
        for proposal, username, team in rows:
            writer.writerow(
                [
                    username,
                    proposal.preset,
                    team,
                    proposal.source,
                    "+".join(sorted(proposal.sources, key=SOURCES.index)),
                    proposal.verdict,
                    proposal.association_label
                    or (
                        str(proposal.association_id)
                        if proposal.association_id is not None
                        else ""
                    ),
                ]
            )
    return target


# --- seed --------------------------------------------------------------------


@dataclass(frozen=True)
class SeedRow:
    line: int
    user: object  # a User
    preset: str
    team: object  # a Team, or None
    league: object  # the league for a league preset, else None
    source: str
    association: object = None  # the Association for an association preset

    def key(self) -> Tuple[int, str]:
        scope = catalogue.scope_key_of(
            getattr(self.league, "pk", None),
            getattr(self.team, "pk", None),
            None,
            getattr(self.association, "pk", None),
        )
        return (
            self.user.pk,
            f"preset:{self.preset}",
            scope,
        )


def _cell(row: Dict[str, Optional[str]], name: str) -> str:
    return (row.get(name) or "").strip()


def read_csv(league, handle) -> List[SeedRow]:
    """Validate the reviewed CSV of ``league``; every error at once, or the rows.

    Refused: a missing column, an unknown user, user 1, an unknown preset or
    source, a team that is not the league's (``SeasonLeagueTeam``, any season)
    or a team on a preset that takes none, an empty verdict, a ``grant``
    without a preset, a grant holding ``people.manage`` to a team account
    (D42), and a staff or superuser account without a row (B4: every one needs
    an explicit verdict). Rows marked ``skip`` are checked and left out.
    Refusals quote the CSV's own cells, so they name users like the file does.
    """
    reader = csv.DictReader(handle)
    missing = [f for f in REQUIRED_FIELDS if f not in (reader.fieldnames or ())]
    if missing:
        raise SeedError(f"missing columns: {', '.join(missing)}")
    lines = list(reader)
    User = get_user_model()
    users = {
        u.username: u
        for u in User.objects.filter(username__in={_cell(r, "username") for r in lines})
    }
    through = _model("gamedays.SeasonLeagueTeam").teams.through
    team_ids = through.objects.filter(seasonleagueteam__league=league).values("team_id")
    teams = {
        t.name: t
        for t in _model("gamedays.Team").objects.filter(
            pk__in=team_ids, name__in={_cell(r, "team") for r in lines}
        )
    }
    team_names = {
        n.casefold()
        for n in _model("gamedays.Team").objects.values_list("name", flat=True)
    }
    associations = {}
    association_values = {_cell(r, "association") for r in lines} - {""}
    if association_values:
        for association in _model("gamedays.Association").objects.all():
            associations[str(association.pk)] = association
            associations.setdefault(association.abbr.casefold(), association)
            associations.setdefault(association.name.casefold(), association)
    association_abbrs = {
        association.abbr.casefold() for association in associations.values()
    }
    errors: List[str] = []
    rows: List[SeedRow] = []
    for number, line in enumerate(lines, start=2):  # line 1 is the header
        problems, row = _check(number, line, users, teams, league, associations)
        if row is not None and _shares_people_manage(
            row, team_names, association_abbrs
        ):
            if row.user.username.casefold() in team_names:
                problems.append(
                    f"{row.preset} holds people.manage; a team account gets "
                    "TEAM_ACCOUNT (D42)"
                )
            else:
                problems.append(
                    f"{row.preset} holds people.manage; an association account "
                    "gets ASSOCIATION_OFFICIALS (D42)"
                )
        errors.extend(f"line {number}: {p}" for p in problems)
        if row is not None and not problems:
            rows.append(row)
    named = {_cell(r, "username") for r in lines}
    for username in (
        User.objects.filter(Q(is_staff=True) | Q(is_superuser=True))
        .exclude(pk=USER_ONE)
        .exclude(username__in=named)
        .order_by("username")
        .values_list("username", flat=True)
    ):
        errors.append(f"staff account {username!r} has no row: give it a verdict")
    if errors:
        raise SeedError("refused, nothing written:\n" + "\n".join(errors))
    return rows


def _shares_people_manage(
    row: SeedRow, team_names: Set[str], association_abbrs: Set[str]
) -> bool:
    actions = catalogue.PRESETS[row.preset].actions
    name = row.user.username.casefold()
    return "people.manage" in actions and (
        name in team_names or name in association_abbrs
    )


def _check(
    number, line, users, teams, league, associations
) -> Tuple[List[str], Optional[SeedRow]]:
    username, preset = _cell(line, "username"), _cell(line, "preset")
    team_name, source = _cell(line, "team"), _cell(line, "source")
    association_name = _cell(line, "association")
    verdict = _cell(line, "verdict").lower()
    problems = []
    user = users.get(username)
    if user is None:
        problems.append(f"unknown user {username!r}")
    elif user.pk == USER_ONE:
        problems.append("user 1 is never seeded")
    if source not in SOURCES:
        problems.append(f"unknown source {source!r}")
    if verdict not in VERDICTS:
        problems.append(f"verdict must be {' or '.join(VERDICTS)}, not {verdict!r}")
    definition = catalogue.PRESETS.get(preset)
    if preset and definition is None:
        problems.append(f"unknown preset {preset!r}")
    if verdict == GRANT and not preset:
        problems.append("a grant needs a preset")
    team = None
    association = None
    if definition is not None and definition.scope == catalogue.TEAM:
        team = teams.get(team_name)
        if team is None:
            problems.append(f"{preset} needs a team of this league, not {team_name!r}")
    elif definition is not None and definition.scope == catalogue.CLUB:
        problems.append(f"{preset} needs a club, not a league CSV row")
    elif definition is not None and definition.scope == catalogue.ASSOCIATION:
        if association_name.isdigit():
            association = associations.get(association_name)
        else:
            association = associations.get(association_name.casefold())
        if association is None:
            problems.append(f"{preset} needs an association, not {association_name!r}")
    elif team_name:
        problems.append(f"{preset or 'no preset'} takes no team")
    if definition is None or definition.scope != catalogue.ASSOCIATION:
        if association_name:
            problems.append(f"{preset or 'no preset'} takes no association")
    if problems or verdict != GRANT:
        return problems, None
    scoped = league if definition.scope == catalogue.LEAGUE else None
    return [], SeedRow(number, user, preset, team, scoped, source, association)


@dataclass(frozen=True)
class SeedResult:
    created: Tuple[SeedRow, ...]
    existing: Tuple[SeedRow, ...]
    system_admins: int


def _existing(rows: Sequence[SeedRow]) -> Set[Tuple[int, str, str]]:
    held = Grant.objects.filter(user__in={r.user.pk for r in rows}).values_list(
        "user_id", "grant_key", "scope_key"
    )
    return set(held)


def _system_admins() -> Set[int]:
    return set(
        Grant.objects.filter(preset="SYSTEM_ADMIN").values_list("user_id", flat=True)
    )


def seed(rows: Sequence[SeedRow], *, dry_run: bool = False) -> SeedResult:
    """Grant every row (idempotent, all or nothing); ``dry_run`` writes nothing."""
    held = _existing(rows)
    seen: Set[Tuple[int, str, str]] = set()
    created, existing = [], []
    for row in rows:
        if row.key() in held or row.key() in seen:
            existing.append(row)
        else:
            created.append(row)
        seen.add(row.key())
    if not dry_run and created:
        with transaction.atomic():
            for row in created:
                Grant.objects.grant(
                    row.user,
                    by=SYSTEM,
                    preset=row.preset,
                    league=row.league,
                    team=row.team,
                    association=row.association,
                    source=row.source,
                )
    admins = _system_admins()
    if dry_run:  # count the ones the seed would add
        admins |= {r.user.pk for r in created if r.preset == "SYSTEM_ADMIN"}
    return SeedResult(tuple(created), tuple(existing), len(admins))


def seeded_sources(users) -> Dict[Tuple[int, str, str], str]:
    """``{(user id, preset or action, scope key): source}`` of seeded live grants.

    One query over the users' ``RoleAudit`` rows; a grant counts while its
    latest row is a grant with a source (a later revoke ends it).
    """
    latest = {}
    rows = (
        RoleAudit.objects.filter(subject_id__in=users)
        .order_by("at", "pk")
        .values_list("subject_id", "preset_or_action", "scope_key", "change", "source")
    )
    for user, name, scope, change, source in rows:
        latest[(user, name, scope)] = source if change == RoleAudit.GRANT else ""
    return {key: source for key, source in latest.items() if source}


def unseed(rows: Sequence[SeedRow], *, platform: bool = False) -> int:
    """The rollback: revoke the CSV's grants the seed made (audited).

    A grant made another way stays. Platform grants (``SYSTEM_ADMIN``,
    ``OFFICIALS_COORDINATOR``) are shared by every league's CSV, so they stay
    unless ``platform`` is set. Returns how many were revoked.
    """
    wanted = {
        row.key()
        for row in rows
        if platform
        or (row.key()[2] != PLATFORM_SCOPE and row.source != "association_account")
    }
    users = {r.user.pk for r in rows}
    seeded = seeded_sources(users)
    grants = [
        g
        for g in Grant.objects.filter(user__in=users)
        if (g.user_id, g.grant_key, g.scope_key) in wanted
        and (g.user_id, g.preset or g.action, g.scope_key) in seeded
    ]
    with transaction.atomic():
        for grant in grants:
            Grant.objects.revoke(grant, by=SYSTEM)
    return len(grants)


# --- demo seeds ----------------------------------------------------------------


def seed_demo(grants: Iterable[Dict]) -> int:
    """The demo seeds' grants and rollout rows: every row *off*, grants as ``demo``.

    ``grants`` holds ``Grant.objects.grant`` keyword arguments (``subject``,
    ``preset`` and its scope). Idempotent; returns the grants created.
    """
    from access.service.rollout import seed_rows

    seed_rows()
    made = 0
    for spec in grants:
        _, created = Grant.objects.grant(by=SYSTEM, source=DEMO, **spec)
        made += created
    return made
