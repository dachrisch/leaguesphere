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
"""

import hashlib
import json
from pathlib import Path
from typing import Callable, Dict, Iterable, Iterator, List, Tuple

from django.apps import apps
from django.core import serializers
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

FORMAT = "leaguesphere-league-export"
VERSION = 1
CHUNK = 2000

# Models whose rows describe a person: a foreign key to one is personal data.
PERSON_MODELS = (
    "auth.User",
    "gamedays.Person",
    "gamedays.UserProfile",
    "officials.Official",
    "passcheck.Player",
)

# Personal data in the row itself (names, birth dates, licence results, free text
# that may name people). Foreign keys to PERSON_MODELS are flagged on top.
PERSONAL_FIELDS = {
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
    "gamedays.GameSetup": ("homeCaptain", "awayCaptain", "note"),
    # a jersey number in a game names the player; input and payload are free text
    "gamedays.TeamLog": ("player", "input"),
    "gameevents.GameEvent": ("player", "payload"),
    "officials.Official": ("first_name", "last_name", "external_id"),
    "officials.OfficialLicenseHistory": ("result",),
    "officials.OfficialExternalGames": ("reporter_name", "comment"),
    "passcheck.Player": ("pass_number",),
    "passcheck.Playerlist": ("jersey_number", "joined_on", "left_on"),
    "passcheck.PlayerlistGameday": ("gameday_jersey",),
    "passcheck.PlayerlistTransfer": ("note",),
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
    rosters = apps.get_model("passcheck", "Playerlist").objects
    return Q(pk__in=rosters.filter(team__in=_teams(league)).values("player_id"))


def _by(lookup: str) -> Callable[[object], Q]:
    return lambda league: Q(**{lookup: league})


def _by_team(lookup: str) -> Callable[[object], Q]:
    return lambda league: Q(**{f"{lookup}__in": _teams(league)})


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
    "gameevents.GameEvent": ("gameday__league", _EVENT_GAME),
    "gameevents.GameState": ("gameday__league", _EVENT_GAME),
    "officials.OfficialGamedaySignup": ("gameday__league", _GAMEDAY),
    "passcheck.PlayerlistGameday": ("gameday__league", _GAMEDAY),
    "passcheck.PasscheckVerification": ("gameday__league", _GAMEDAY),
    "gamedays.Team": ("derived:slt", _by_team("pk")),
    "gamedays.UserProfile": ("derived:slt", _by_team("team")),
    "gamedays.UserPermissions": ("derived:slt", _by_team("user__team")),
    "gamedays.PlayerAchievement": ("derived:slt", _by_team("player__team")),
    "passcheck.Player": ("derived:slt", _players),
    "passcheck.Playerlist": ("derived:slt", _by_team("team")),
    # a transfer between two leagues belongs to both
    "passcheck.PlayerlistTransfer": (
        "derived:slt",
        lambda league: _by_team("current_team__team")(league)
        | _by_team("new_team")(league),
    ),
    "officials.Official": ("assignment", _officials),
    "officials.OfficialLicenseHistory": ("assignment", _by_official("official")),
    "officials.OfficialExternalGames": ("assignment", _by_official("official")),
    # not in R0-4's matrix yet (the access app came with W1's kernel stack)
    "access.Grant": (
        "league",
        lambda league: Q(league=league) | _by_team("team")(league),
    ),
    "access.LeagueRollout": ("league", _by("league")),
}

# label -> why it is not in a league export. Every project model is either here
# or in EXPORTED; the tests fail on a model in neither.
_SHARED = "global: shared across leagues"
_PLATFORM = "global: platform data, no league"
_OWNER = "global: per-user data, no league"
NOT_EXPORTED: Dict[str, str] = {
    "access.RoleAudit": "global: platform audit trail",
    "access.RolloutAudit": "global: platform audit trail",
    "dbaccess.AccessEvent": _PLATFORM,
    "dbaccess.AccessRequest": _PLATFORM,
    "dbaccess.GrantableTable": _PLATFORM,
    "gameday_designer.ScheduleTemplate": _SHARED,
    "gameday_designer.TemplateSlot": _SHARED,
    "gameday_designer.TemplateUpdateRule": _SHARED,
    "gameday_designer.TemplateUpdateRuleTeam": _SHARED,
    "gamedays.Achievement": _SHARED,
    "gamedays.Association": _SHARED,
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
    "league_table.LeagueRuleset": _SHARED,
    "league_table.LeagueRulesetTieBreak": _SHARED,
    "league_table.TieBreakStep": _SHARED,
    "officials.MoodleRememberToken": "credential: login tokens are never exported (R52)",
    "officials.OfficialLicense": _SHARED,
}


# Global rows that exported rows point at, copied into the export so a league
# leaving the platform keeps them: label -> (exported label, its foreign key).
# A copy only: the row stays shared and the league does not own it.
REFERENCED: Dict[str, Tuple[str, str]] = {
    "gamedays.Person": ("passcheck.Player", "person"),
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


class _Counter:
    def __init__(self, rows: Iterable) -> None:
        self.rows = rows
        self.count = 0

    def __iter__(self) -> Iterator:
        for row in self.rows:
            self.count += 1
            yield row


def referenced_rows(label: str, league):
    """The global rows of ``label`` that ``league``'s exported rows point at."""
    source, field = REFERENCED[label]
    ids = rows_of(source, league).values(f"{field}_id")
    return apps.get_model(label)._base_manager.filter(pk__in=ids).order_by("pk")


def _dump(rows, path: Path) -> Dict[str, object]:
    counted = _Counter(rows.iterator(chunk_size=CHUNK))
    with path.open("w", encoding="utf-8") as out:
        serializers.serialize("json", counted, stream=out, indent=1)
    return {
        "rows": counted.count,
        "file": path.name,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "personal_data": personal_fields(rows.model),
    }


def _write(label: str, league, path: Path) -> Dict[str, object]:
    entry = _dump(rows_of(label, league), path)
    return {"tenant_path": EXPORTED[label][0], **entry}


def _write_referenced(label: str, league, path: Path) -> Dict[str, object]:
    entry = _dump(referenced_rows(label, league), path)
    return {"referenced_by": ".".join(REFERENCED[label]), **entry}


def export_league(league, output: Path) -> Dict[str, object]:
    """Write ``league``'s rows into ``output`` (created, must be new or empty).

    Returns the manifest, which is also written as ``manifest.json``.
    """
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise FileExistsError(f"{output} is not empty")
    models, referenced = {}, {}
    try:
        with transaction.atomic():
            for label in sorted(EXPORTED):
                models[label] = _write(label, league, output / f"{label}.json")
            for label in sorted(REFERENCED):
                path = output / f"referenced.{label}.json"
                referenced[label] = _write_referenced(label, league, path)
    except Exception:
        for path in output.iterdir():
            path.unlink()
        raise
    manifest = {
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
        "not_exported": dict(sorted(NOT_EXPORTED.items())),
        "notes": [
            "Foreign keys to global models (season, league, person, user, ...) are ids.",
            "Uploaded files (team logos, avatars) are paths; the files are not copied.",
            "referenced_global holds copies of shared rows the league's rows point"
            " at (players' persons); the league does not own them.",
            "A team that played in this league in any season is exported with its"
            " roster and profiles, including what it did in other leagues.",
        ],
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=1, sort_keys=True), encoding="utf-8"
    )
    return manifest
