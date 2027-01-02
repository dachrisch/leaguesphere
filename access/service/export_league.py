"""One league's data as files: a manifest, row counts and one JSON file per model (R7-3).

R51 asks for a per-league export before tenancy ships, so a league leaving the
platform can be extracted without hand-written SQL; R22 (D23) makes
``export_league`` the one command that takes ``--league``.

Which model belongs to a league, and by which path, follows the tenancy matrix
of R0-4 (``scripts/tenancy_matrix.txt``): ``EXPORTED`` carries the same tenant
path per model, and ``access/tests/test_export_league.py`` holds the two in
step. A model whose path is ``global`` is shared across leagues and is not
exported; ``NOT_EXPORTED`` gives the reason for each one.

The export only reads, and it writes files, never rows. It runs in one
transaction, but under MariaDB's READ COMMITTED each query sees what was
committed before it: export a league when none of its gamedays is live. A failed
export removes the files it wrote, so the same directory can be used again.
The directory and every file are readable by the owner only (personal data).

A foreign key from an exported row to a league model whose row is not in the
export (another league's team as an official's home team, the far end of a
cross-league transfer) is listed under ``external_references``: ids only.
"""

import hashlib
import json
import os
from pathlib import Path
from typing import Callable, Dict, Iterable, Iterator, List, Optional, Tuple

from django.apps import apps
from django.core import serializers
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

FORMAT = "leaguesphere-league-export"
VERSION = 1
CHUNK = 2000

# Columns never written to an export: a one-time link's token hash would let
# whoever holds the export test candidate links offline (R4-2, R4-8).
SECRET_FIELDS = {
    "access.Invitation": ("token_hash",),
    "access.JoinLink": ("token_hash",),
}

# Models whose rows describe a person: a foreign key to one is personal data.
PERSON_MODELS = (
    "auth.User",
    "gamedays.Person",
    "gamedays.UserProfile",
    "officials.Official",
    "roster.Player",
)

# Personal data in the row itself (names, birth dates, licence results, free text
# that may name people). Foreign keys to PERSON_MODELS are flagged on top.
PERSONAL_FIELDS = {
    "access.AuditEvent": ("actor_label",),  # user:<id>, kept after the user goes
    "access.RoleAudit": ("subject_label",),  # user:<id>, kept after the user goes
    "access.Invitation": ("email",),  # the invited person's address (R4-2)
    "access.AccessRequest": ("reason", "note"),  # free text (R4-7)
    "access.DenialAudit": ("actor_label",),  # user:<id>, kept after the user goes
    "access.ImpersonationAudit": (
        "admin_label",
        "target_label",
    ),  # user:<id>, kept after the user goes
    "gamedays.UserProfile": (
        "avatar",
        "firstname",
        "lastname",
        "playernumber",
        "position",
        "location",
        "birth_date",
    ),
    "gamedays.GameOfficial": ("name",),
    "gamedays.Person": ("first_name", "last_name", "sex", "year_of_birth"),
    # a jersey number in a game names the player; device and client ids identify
    # the person scoring; input, payload and notes are free text
    "gamedays.GameSetup": (
        "qbHome",
        "qbAway",
        "homeCaptain",
        "awayCaptain",
        "note",
        "device_id",
    ),
    "gamedays.GameLogSubmission": ("client_id",),
    "gamedays.TeamLog": ("player", "input"),
    "gameevents.GameEvent": ("client_id", "player", "payload"),
    "officials.Official": ("first_name", "last_name", "external_id"),
    "officials.OfficialLicenseHistory": ("result",),
    "officials.OfficialExternalGames": ("reporter_name", "comment"),
    "roster.Player": ("pass_number",),
    "roster.Playerlist": (
        "jersey_number",
        "joined_on",
        "left_on",
        "left_reason",
    ),
    "roster.PlayerlistGameday": ("gameday_jersey",),
    "roster.PlayerlistTransfer": (
        "note",
        "release_note",
        "acceptance_note",
        "hardship_note",
    ),
    "roster.PlayerBan": ("note",),
    # the staff address a transfer notification is sent to
    "league_table.LeagueSeasonConfig": ("staff_notification_email",),
    "notifications.Notification": ("params",),
    "notifications.EmailDelivery": ("recipient_email", "params"),
    "passcheck.PasscheckVerification": ("official_name", "note"),
}


def _teams(league) -> Iterable[int]:
    """Ids of the teams that played in ``league`` in any season (``derived:slt``)."""
    through = apps.get_model("gamedays", "SeasonLeagueTeam").teams.through
    return through.objects.filter(seasonleagueteam__league=league).values("team_id")


def _officials(league) -> Q:
    """Officials signed up for or assigned to a gameday of ``league`` (``assignment``)."""
    signups = apps.get_model("officials", "OfficialGamedaySignup").objects
    assigned = apps.get_model("gamedays", "GameOfficial").objects
    return Q(pk__in=signups.filter(gameday__league=league).values("official_id")) | Q(
        pk__in=assigned.filter(
            gameinfo__gameday__league=league, official__isnull=False
        ).values("official_id")
    )


def _players(league) -> Q:
    rosters = apps.get_model("roster", "Playerlist").objects
    return Q(pk__in=rosters.filter(team__in=_teams(league)).values("player_id"))


def _player_ids(league):
    """The player ids on the rosters of a league's teams (``derived:slt``)."""
    rosters = apps.get_model("roster", "Playerlist").objects
    return rosters.filter(team__in=_teams(league)).values("player_id")


def _by(lookup: str) -> Callable[[object], Q]:
    return lambda league: Q(**{lookup: league})


def _by_team(lookup: str) -> Callable[[object], Q]:
    return lambda league: Q(**{f"{lookup}__in": _teams(league)})


def _by_scope(teams: bool) -> Callable[[object], Q]:
    """Audit rows by ``scope_key``: ``league:<id>``, ``club:<id>`` and
    ``team:<id>`` of its teams."""

    def rows(league) -> Q:
        found = Q(scope_key=f"league:{league.pk}")
        if teams:
            # built here, not in SQL: MariaDB refuses to compare a concatenated
            # string with the column (mixed collations); one small query
            through = apps.get_model("gamedays", "SeasonLeagueTeam").teams.through
            rows = list(
                through.objects.filter(seasonleagueteam__league=league).values(
                    "team_id",
                    "team__club_id",
                    "team__is_sg",
                    "team__sg_clubs__pk",
                )
            )
            ids = {row["team_id"] for row in rows}
            found |= Q(scope_key__in=sorted(f"team:{pk}" for pk in ids))
            club_ids = {
                club_id
                for row in rows
                for club_id in (
                    (
                        row["team__sg_clubs__pk"]
                        if row["team__is_sg"]
                        else row["team__club_id"]
                    ),
                )
                if club_id is not None
            }
            if club_ids:
                found |= Q(scope_key__in=sorted(f"club:{pk}" for pk in club_ids))
        return found

    return rows


def _by_official(lookup: str) -> Callable[[object], Q]:
    def rows(league) -> Q:
        official = apps.get_model("officials", "Official")
        return Q(**{f"{lookup}__in": official._base_manager.filter(_officials(league))})

    return rows


_GAMEDAY = _by("gameday__league")
_GAME = _by("gameinfo__gameday__league")
_EVENT_GAME = _by("game__gameday__league")
_CONFIG = _by("league_season_config__league")

# label -> (tenant path as in the tenancy matrix, rows of one league)
EXPORTED: Dict[str, Tuple[str, Callable[[object], Q]]] = {
    "gamedays.SeasonLeagueTeam": ("league", _by("league")),
    "gamedays.Gameday": ("league", _by("league")),
    "league_table.LeagueGroup": ("league", _by("league")),
    "league_table.LeagueRuleset": ("league", _by("league")),
    "league_table.LeagueRulesetTieBreak": ("ruleset__league", _by("ruleset__league")),
    "league_table.LeagueSeasonConfig": ("league", _by("league")),
    "league_table.OverrideOfficialGamedaySetting": ("league", _CONFIG),
    "league_table.TeamPointAdjustments": ("league", _CONFIG),
    "officials.CrewPosition": ("league", _by("league")),
    "passcheck.TeamRelationship": ("league", _by("league")),
    "passcheck.EligibilityRule": ("league", _by("league")),
    "gameday_designer.TemplateApplication": ("gameday__league", _GAMEDAY),
    "gamedays.GamedayDesignerState": ("gameday__league", _GAMEDAY),
    "gamedays.Gameinfo": ("gameday__league", _GAMEDAY),
    "gamedays.Gameresult": ("gameday__league", _GAME),
    "gamedays.GameOfficial": ("gameday__league", _GAME),
    "gamedays.GameSetup": ("gameday__league", _GAME),
    "gamedays.GameLogSubmission": ("gameday__league", _GAME),
    "gamedays.TeamLog": ("gameday__league", _GAME),
    "gamedays.ResourceUrl": ("gameday__league", _GAMEDAY),
    "gamedays.TournamentColumnGame": ("gameday__league", _GAME),
    "gamedays.TeamApplication": ("gameday__league", _GAMEDAY),
    "gameevents.GameEvent": ("gameday__league", _EVENT_GAME),
    "gameevents.GameState": ("gameday__league", _EVENT_GAME),
    "officials.OfficialGamedaySignup": ("gameday__league", _GAMEDAY),
    "roster.PlayerlistGameday": ("gameday__league", _GAMEDAY),
    "roster.SidelinePresence": ("gameday__league", _GAMEDAY),
    "passcheck.PasscheckVerification": ("gameday__league", _GAMEDAY),
    "gamedays.Team": ("derived:slt", _by_team("pk")),
    "gamedays.TeamNameHistory": ("derived:slt", _by_team("team")),
    "access.RoleAudit": ("subject_label",),  # user:<id>, kept after the user goes
    "gamedays.UserProfile": ("derived:slt", _by_team("team")),
    "gamedays.UserPermissions": ("derived:slt", _by_team("user__team")),
    "gamedays.PlayerAchievement": ("derived:slt", _by_team("player__team")),
    "roster.Player": ("derived:slt", _players),
    "roster.Playerlist": ("derived:slt", _by_team("team")),
    # a transfer between two leagues belongs to both
    "roster.PlayerlistTransfer": (
        "derived:slt",
        lambda league: _by_team("current_team__team")(league)
        | _by_team("new_team")(league),
    ),
    "roster.PlayerBan": (
        "derived:slt",
        lambda league: Q(player_id__in=_player_ids(league)),
    ),
    "officials.Official": ("assignment", _officials),
    "officials.OfficialLicenseHistory": ("assignment", _by_official("official")),
    "officials.OfficialExternalGames": ("assignment", _by_official("official")),
    "access.Grant": (
        "league",
        lambda league: Q(league=league)
        | _by_team("team")(league)
        | Q(club__teams__seasonleagueteam__league=league),
    ),
    "access.LeagueRollout": ("league", _by("league")),
    # no FK: the league is in scope_key; `sys` rows are the platform's
    "access.RoleAudit": ("league", _by_scope(teams=True)),
    "access.RolloutAudit": ("league", _by_scope(teams=False)),
    "access.AuditEvent": ("league", _by_scope(teams=False)),  # D5 rows (R3-2)
    "access.Invitation": (  # R4-2: a league, club or team invitation
        "league",
        lambda league: Q(league=league)
        | _by_team("team")(league)
        | Q(club__teams__seasonleagueteam__league=league),
    ),
    "access.AccessRequest": (  # R4-7: a league, club or team request
        "league",
        lambda league: Q(league=league)
        | _by_team("team")(league)
        | Q(club__teams__seasonleagueteam__league=league),
    ),
    "access.JoinLink": ("derived:slt", _by_team("team")),  # R4-8
    "access.DenialAudit": ("league", _by_scope(teams=True)),  # R4-5
}

# label -> why it is not in a league export. Every project model is either here
# or in EXPORTED; the tests fail on a model in neither.
_SHARED = "global: shared across leagues"
_PLATFORM = "global: platform data, no league"
_OWNER = "global: per-user data, no league"

NOT_EXPORTED: Dict[str, str] = {
    "access.ImpersonationAudit": "global: platform audit trail of 'view as user'"
    " sessions (admin and target), no league FK",
    "dbaccess.AccessEvent": _PLATFORM,
    "dbaccess.AccessRequest": _PLATFORM,
    "dbaccess.GrantableTable": _PLATFORM,
    # a nullable league since R3-8, but a template stays a shared read (D39)
    # whose slots have no league: not exported with the league
    "gameday_designer.ScheduleTemplate": "shared: a league's template is shared"
    " across leagues by its sharing level; its league picks the switch and, for"
    " a private template, the league admin who may edit it (R3-8)",
    "gameday_designer.TemplateSlot": _SHARED,
    "gameday_designer.TemplateUpdateRule": _SHARED,
    "gameday_designer.TemplateUpdateRuleTeam": _SHARED,
    "gamedays.Achievement": _SHARED,
    "gamedays.Association": _SHARED,
    "gamedays.AssociationHistoryEntry": "global: audit trail of association"
    " edits (actor identity, field diffs); no league FK",
    "gamedays.Club": _SHARED,
    "gamedays.ClubHistoryEntry": "global: audit trail of club edits (actor"
    " identity, field diffs); no league FK",
    "gamedays.FlagFunEvent": "global: Flag & Fun usage telemetry (aggregate"
    " only, no names/comments), no league FK",
    "gamedays.FlagFunRegistration": "global: association/team-scoped Flag & Fun"
    " tournament registration (contact, comment), no league FK",
    "gamedays.FlagFunRegistrationReferee": "global: additional referee of a"
    " FlagFunRegistration, follows its registration; no league FK",
    "gamedays.FlagFunRegistrationTeam": "global: additional team of a"
    " FlagFunRegistration, follows its registration; no league FK",
    "gamedays.GamedayApplicationLink": "gameday__league: operational link"
    " state of a gameday (token hash, expiry, revocation), not archival league"
    " data",
    "gamedays.GamedayNotice": "gameday__league: an operational notice of a"
    " gameday (public banner, staff-written), not archival league data",
    "gamedays.TeamLeaveRenameRequest": (
        "derived:slt: workflow log of a team leaving a club or renaming; the"
        " approved state lives on Team and TeamNameHistory, and the request"
        " has no league FK"
    ),
    "gamedays.League": _SHARED,
    "gamedays.Permissions": _SHARED,
    "gamedays.Person": _SHARED + "; the rows its players reference are copied"
    " under referenced_global",
    "gamedays.Season": _SHARED,
    "gamedays.Tournament": _SHARED,
    "gamedays.TournamentColumn": _SHARED,
    "gamedays.TournamentRow": _SHARED,
    "journey.Journey": _OWNER,
    "journey.JourneyEvent": _OWNER,
    "league_manager.ChatConversation": _OWNER,
    "league_manager.ChatJob": _OWNER,
    "league_manager.ChatMessage": _OWNER,
    "league_manager.ChatRun": _OWNER,
    "league_manager.SiteConfiguration": _PLATFORM,
    "roster.PlayerHistoryEntry": (
        "an edit log of the roster; the exported roster rows carry the resulting"
        " state, and the log is dropped with the feature's own tables in Phase C"
        " if a league ever needs it, export it explicitly"
    ),
    # recorded notification text, no tenant FK (the recipient is an address
    # snapshot), so it belongs to no league
    "roster.NotificationRecord": _PLATFORM,
    # the pass-number change log has no league FK (like PlayerHistoryEntry);
    # the exported Player carries the approved number
    "roster.PassNumberChangeRequest": (
        "a workflow log of pass-number requests; the exported Player carries the"
        " number, and the request has no league FK"
    ),
    "roster.SidelineRole": _SHARED,
    "liveticker.PushOutbox": "gameday__league: the fan push send queue of a"
    " game, delivery state only, no league data to export",
    "liveticker.PushSubscription": "global: anonymous device subscription"
    " (endpoint/keys + switches), no league",
    "liveticker.PushSubscriptionTeam": "derived:slt: a followed team of an"
    " anonymous subscription; the team is the only link and its league comes"
    " through SeasonLeagueTeam, not owned by the subscription",
    "league_table.TieBreakStep": _SHARED,
    "officials.MoodleCourseSignup": "global: Moodle course sign-ups by Moodle user id, no league",
    "officials.MoodleRememberToken": "credential: login tokens are never exported (R52)",
    "officials.OfficialLicense": _SHARED,
    "officials.OfficialSelfServiceEvent": _PLATFORM,
    "notifications.Notification": _OWNER,
    "notifications.EmailDelivery": _OWNER,
    "notifications.EmailPreference": _OWNER,
}


# Global rows that exported rows point at, copied into the export so a league
# leaving the platform keeps them: label -> (exported label, its foreign key).
# A copy only: the row stays shared and the league does not own it.
REFERENCED: Dict[str, Tuple[str, str]] = {
    "gamedays.Person": ("roster.Player", "person"),
    "roster.SidelineRole": ("roster.Playerlist", "sideline_role"),
}


def personal_fields(model) -> List[str]:
    """The fields of ``model`` that hold personal data, in field order."""
    named = PERSONAL_FIELDS.get(model._meta.label, ())
    found = []
    for field in model._meta.concrete_fields + model._meta.many_to_many:
        related = field.related_model._meta.label if field.is_relation else None
        if field.name in named or related in PERSON_MODELS:
            found.append(field.name)
    return found


def rows_of(label: str, league):
    """The rows of ``label`` that belong to ``league``, by primary key, M2M prefetched."""
    model = apps.get_model(label)
    manager = model._base_manager
    # links through an explicit model are rows of that model; the serializer skips them
    m2m = [
        field.name
        for field in model._meta.many_to_many
        if field.remote_field.through._meta.auto_created
    ]
    query = manager.filter(
        pk__in=manager.filter(EXPORTED[label][1](league)).values("pk")
    )
    return query.order_by("pk").prefetch_related(*m2m)


def _links(model) -> list:
    """Foreign keys and plain M2M fields of ``model`` that point at exported models."""
    fields = list(model._meta.concrete_fields) + [
        field
        for field in model._meta.many_to_many
        if field.remote_field.through._meta.auto_created
    ]
    return [
        field
        for field in fields
        if field.is_relation and field.related_model._meta.label in EXPORTED
    ]


class _Counter:
    """Streams rows, counting them and noting their pks and their links."""

    def __init__(self, rows: Iterable, model) -> None:
        self.rows = rows
        self.label = model._meta.label
        self.links = _links(model)
        self.count = 0
        self.pks: set = set()
        # (target label, "label.field") -> ids the rows point at
        self.refs: Dict[Tuple[str, str], set] = {}

    def __iter__(self) -> Iterator:
        for row in self.rows:
            self.count += 1
            self.pks.add(row.pk)
            for field in self.links:
                self._note(row, field)
            yield row

    def _note(self, row, field) -> None:
        if field.many_to_many:
            ids = [other.pk for other in getattr(row, field.name).all()]
        else:
            ids = [getattr(row, field.attname)]
        key = (field.related_model._meta.label, f"{self.label}.{field.name}")
        self.refs.setdefault(key, set()).update(i for i in ids if i is not None)


def referenced_rows(label: str, league):
    """The global rows of ``label`` that ``league``'s exported rows point at."""
    source, field = REFERENCED[label]
    ids = rows_of(source, league).values(f"{field}_id")
    return apps.get_model(label)._base_manager.filter(pk__in=ids).order_by("pk")


def _private(path: Path):
    """A new file only its owner can read: the export holds personal data."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    return open(os.open(path, flags, 0o600), "w", encoding="utf-8")


def _sha256(path: Path) -> str:
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def _kept_fields(model) -> Optional[List[str]]:
    """Every field but the secrets (``SECRET_FIELDS``), or ``None`` for all."""
    secret = SECRET_FIELDS.get(model._meta.label, ())
    if not secret:
        return None
    return [
        f.name
        for f in model._meta.concrete_fields + model._meta.many_to_many
        if f.name not in secret and not f.primary_key
    ]


def _dump(rows, path: Path) -> Tuple[Dict[str, object], _Counter]:
    counted = _Counter(rows.iterator(chunk_size=CHUNK), rows.model)
    with _private(path) as out:
        serializers.serialize(
            "json", counted, stream=out, indent=1, fields=_kept_fields(rows.model)
        )
    entry = {
        "rows": counted.count,
        "file": path.name,
        "sha256": _sha256(path),
        "personal_data": personal_fields(rows.model),
    }
    return entry, counted


def _external(counters: Dict[str, _Counter]) -> Dict[str, Dict[str, list]]:
    """Ids exported rows point at that the export does not hold, per target model."""
    found: Dict[str, Dict[str, set]] = {}
    for counter in counters.values():
        for (target, source), ids in counter.refs.items():
            missing = ids - counters[target].pks
            if missing:
                entry = found.setdefault(target, {"ids": set(), "from": set()})
                entry["ids"] |= missing
                entry["from"].add(source)
    return {
        target: {"ids": sorted(entry["ids"]), "from": sorted(entry["from"])}
        for target, entry in sorted(found.items())
    }


def export_league(league, output: Path) -> Dict[str, object]:
    """Write ``league``'s rows into ``output`` (created, must be new or empty).

    Returns the manifest, which is also written as ``manifest.json``.
    """
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise FileExistsError(f"{output} is not empty")
    output.chmod(0o700)
    try:
        manifest = _export(league, output)
        with _private(output / "manifest.json") as out:
            json.dump(manifest, out, indent=1, sort_keys=True)
    except BaseException:  # Ctrl-C too: no partial personal data left behind
        for path in output.iterdir():
            path.unlink()
        raise
    return manifest


def _export(league, output: Path) -> Dict[str, object]:
    """Write the data files and return the manifest."""
    models, referenced, counters = {}, {}, {}
    with transaction.atomic():
        for label in sorted(EXPORTED):
            path = output / f"{label}.json"
            entry, counters[label] = _dump(rows_of(label, league), path)
            models[label] = {"tenant_path": EXPORTED[label][0], **entry}
        for label in sorted(REFERENCED):
            path = output / f"referenced.{label}.json"
            entry, _ = _dump(referenced_rows(label, league), path)
            referenced[label] = {
                "referenced_by": ".".join(REFERENCED[label]),
                **entry,
            }
    return {
        "format": FORMAT,
        "version": VERSION,
        "league": {"id": league.pk, "slug": league.slug, "name": league.name},
        "created_at": timezone.now().isoformat(),
        "total_rows": sum(entry["rows"] for entry in models.values()),
        "personal_data_models": sorted(
            label
            for label, entry in {**models, **referenced}.items()
            if entry["personal_data"]
        ),
        "models": models,
        "referenced_global": referenced,
        "external_references": _external(counters),
        "not_exported": dict(sorted(NOT_EXPORTED.items())),
        "notes": [
            "Foreign keys to global models (season, league, person, user, ...) are ids.",
            "Uploaded files (team logos, avatars) are paths; the files are not copied.",
            "referenced_global holds copies of shared rows the league's rows point"
            " at (players' persons); the league does not own them.",
            "A team that played in this league in any season is exported with its"
            " roster and profiles, including what it did in other leagues.",
            "external_references lists the ids of league rows outside this export"
            " (another league's team, the far end of a cross-league transfer) that"
            " exported rows point at; those rows are not copied.",
        ],
    }
