"""The action catalogue and the presets (R67, D17).

One code module: every action has a stable key, German/English labels and the
scope types it can be held in. Presets are bundles of actions with a fixed scope
shape. Changing a preset needs an update of the requirements' section 3.4
matrix and the ADR (D11/D17).

Scope types: ``platform`` (a ``sys`` grant), ``league`` (``league:<id>``),
``club`` (``club:<id>``), ``team`` (``team:<id>``), ``association``
(``association:<id>``). An action lists every type it may be granted in.
``public_read`` actions are answered without a grant and are not grantable.
"""

from dataclasses import dataclass
from typing import Dict, FrozenSet, Optional, Tuple

PLATFORM = "platform"
LEAGUE = "league"
CLUB = "club"
TEAM = "team"
ASSOCIATION = "association"
SCOPE_TYPES = (PLATFORM, LEAGUE, CLUB, TEAM, ASSOCIATION)


@dataclass(frozen=True)
class ActionDef:
    key: str
    label_de: str
    label_en: str
    scopes: Tuple[str, ...]
    public_read: bool = False

    @property
    def platform(self) -> bool:
        """Platform-only action: no league or team scope exists for it."""
        return self.scopes == (PLATFORM,)


def _a(key, de, en, *scopes, public_read=False):
    return ActionDef(key, de, en, tuple(scopes), public_read)


_ACTIONS = (
    # public reads: answered without a grant, never grantable
    _a("gameday.read", "Spieltage ansehen", "View gamedays", public_read=True),
    _a("standings.read", "Tabellen ansehen", "View standings", public_read=True),
    # gamedays
    _a("gameday.read_draft", "Entwürfe ansehen", "View draft gamedays", LEAGUE),
    _a("gameday.create", "Spieltag anlegen", "Create gameday", LEAGUE),
    _a(
        "gameday.edit",
        "Spieltag bearbeiten und veröffentlichen",
        "Edit and publish gameday",
        LEAGUE,
    ),
    _a("team.manage", "Teams verwalten", "Manage teams", LEAGUE),
    _a("club.manage", "Verein verwalten", "Manage club", LEAGUE, CLUB),
    _a("template.share", "Vorlage teilen", "Share template", LEAGUE),
    _a(
        "template.share_global",
        "Vorlage global teilen",
        "Share template globally",
        PLATFORM,
    ),
    _a(
        "team.create_mock",
        "Platzhalter-Teams anlegen",
        "Create placeholder teams",
        PLATFORM,
    ),
    # the field
    _a("game.score", "Scorecard benutzen", "Use scorecard", LEAGUE, CLUB, TEAM),
    _a(
        "game.assign_officials",
        "Schiedsrichter eines Spiels setzen",
        "Set a game's officials",
        LEAGUE,
        CLUB,
        TEAM,
    ),
    _a("game.release_lock", "Gerätesperre lösen", "Release device lock", LEAGUE),
    # rosters and pass check
    _a("roster.read", "Kader ansehen", "View roster", LEAGUE, CLUB, TEAM),
    _a("roster.edit", "Kader bearbeiten", "Edit roster", LEAGUE, CLUB, TEAM),
    _a(
        "transfer.approve",
        "Transfer bestätigen",
        "Approve transfer",
        LEAGUE,
        CLUB,
        TEAM,
    ),
    _a(
        "passcheck.read", "Passkontrolle ansehen", "View pass check", LEAGUE, CLUB, TEAM
    ),
    _a(
        "passcheck.run",
        "Passkontrolle durchführen",
        "Run pass check",
        LEAGUE,
        CLUB,
        TEAM,
    ),
    # officials
    _a("officials.assign", "Schiedsrichter einteilen", "Assign officials", LEAGUE),
    _a(
        "officials.read_unmasked",
        "Schiedsrichternamen unmaskiert sehen",
        "View official names unmasked",
        PLATFORM,
        LEAGUE,
        CLUB,
        TEAM,
        ASSOCIATION,
    ),
    _a(
        "officials.manage",
        "Schiedsrichterabteilung",
        "Officials department",
        PLATFORM,
        LEAGUE,
        ASSOCIATION,
    ),
    # reports, analytics and tools (R3-9, platform area `misc`)
    _a("matchreport.read", "Spielberichte ansehen", "View match reports", LEAGUE),
    _a("league.overview", "Liga-Übersicht", "League overview", LEAGUE),
    _a("analytics.read", "Nutzungsanalyse ansehen", "View usage analytics", PLATFORM),
    _a(
        "dbaccess.request",
        "Datenbankzugang beantragen",
        "Request database access",
        PLATFORM,
    ),
    # league and platform
    _a("league.configure", "Liga konfigurieren", "Configure league", LEAGUE),
    _a("league.create", "Liga anlegen", "Create league", PLATFORM),
    _a("platform.configure", "Plattform konfigurieren", "Configure platform", PLATFORM),
    _a(
        "people.manage",
        "Rollen verwalten",
        "Manage roles",
        LEAGUE,
        CLUB,
        TEAM,
        ASSOCIATION,
    ),
    _a(
        "association.manage",
        "Verband verwalten",
        "Manage association",
        ASSOCIATION,
    ),
    # Flag & Fun tournament registration
    _a(
        "flagfun.register",
        "Team für Flag & Fun anmelden",
        "Register team for Flag & Fun",
        TEAM,
    ),
    _a(
        "flagfun.manage",
        "Flag & Fun Meldungen verwalten",
        "Manage Flag & Fun registrations",
        ASSOCIATION,
    ),
)

ACTIONS: Dict[str, ActionDef] = {a.key: a for a in _ACTIONS}
GRANTABLE_ACTIONS = tuple(a.key for a in _ACTIONS if not a.public_read)


@dataclass(frozen=True)
class PresetDef:
    key: str
    label_de: str
    label_en: str
    scope: str  # one scope type: the preset's fixed shape
    actions: FrozenSet[str]


_ALL = frozenset(GRANTABLE_ACTIONS)

_LEAGUE_ADMIN = frozenset(
    {
        "gameday.read_draft",
        "gameday.create",
        "gameday.edit",
        "team.manage",
        "club.manage",
        "template.share",
        "game.score",
        "game.assign_officials",
        "game.release_lock",
        "roster.read",
        "roster.edit",
        "transfer.approve",
        "passcheck.read",
        "passcheck.run",
        "officials.assign",
        "officials.read_unmasked",
        "officials.manage",
        "league.configure",
        "people.manage",
        "matchreport.read",
        "league.overview",
    }
)
_TEAM_MANAGER = frozenset(
    {
        "roster.read",
        "roster.edit",
        "transfer.approve",
        "passcheck.read",
        "passcheck.run",
        "game.score",
        "game.assign_officials",
        "officials.read_unmasked",
        "people.manage",
        "flagfun.register",
    }
)
# D42: a shared team account (username == the team's name) holds what a team
# manager holds except handing out grants: anyone with the password could.
_TEAM_ACCOUNT = _TEAM_MANAGER - {"people.manage"}
# flagfun.register is team-only: a club manager reaches it through the club's
# teams in the kernel, but the club-scoped preset cannot list a team-only action.
_CLUB_MANAGER = (_TEAM_MANAGER - {"flagfun.register"}) | frozenset({"club.manage"})
_SCOREKEEPER = frozenset(
    {"game.score", "game.assign_officials", "passcheck.read", "passcheck.run"}
)
_OFFICIALS_COORDINATOR = frozenset({"officials.manage", "officials.read_unmasked"})
_ASSOCIATION_MANAGER = frozenset({"flagfun.manage"})
_ASSOCIATION_ADMIN = frozenset(
    {"association.manage", "people.manage", "officials.read_unmasked"}
)
_ASSOCIATION_OFFICIALS = frozenset({"officials.manage", "officials.read_unmasked"})

_PRESETS = (
    PresetDef("SYSTEM_ADMIN", "Systemadmin", "System admin", PLATFORM, _ALL),
    PresetDef("LEAGUE_ADMIN", "Liga-Admin", "League admin", LEAGUE, _LEAGUE_ADMIN),
    PresetDef("TEAM_MANAGER", "Teammanager", "Team manager", TEAM, _TEAM_MANAGER),
    PresetDef("CLUB_MANAGER", "Vereinsmanager", "Club manager", CLUB, _CLUB_MANAGER),
    PresetDef(
        "SCOREKEEPER", "Scorecard Bediener", "Scorecard operator", TEAM, _SCOREKEEPER
    ),
    PresetDef("TEAM_ACCOUNT", "Teamkonto", "Team account", TEAM, _TEAM_ACCOUNT),
    PresetDef(
        "OFFICIALS_COORDINATOR",
        "Schiedsrichter-Koordination",
        "Officials coordinator",
        PLATFORM,
        _OFFICIALS_COORDINATOR,
    ),
    PresetDef(
        "ASSOCIATION_MANAGER",
        "Landesverband Flag & Fun",
        "State association Flag & Fun",
        ASSOCIATION,
        _ASSOCIATION_MANAGER,
    ),
    PresetDef(
        "ASSOCIATION_ADMIN",
        "Verbandsadmin",
        "Association admin",
        ASSOCIATION,
        _ASSOCIATION_ADMIN,
    ),
    PresetDef(
        "ASSOCIATION_OFFICIALS",
        "Verbands-Schiedsrichterkoordination",
        "Association officials coordinator",
        ASSOCIATION,
        _ASSOCIATION_OFFICIALS,
    ),
)
PRESETS: Dict[str, PresetDef] = {p.key: p for p in _PRESETS}
PRESET_KEYS = tuple(PRESETS)
PLATFORM_PRESETS = tuple(p.key for p in _PRESETS if p.scope == PLATFORM)
LEAGUE_PRESETS = tuple(p.key for p in _PRESETS if p.scope == LEAGUE)
CLUB_PRESETS = tuple(p.key for p in _PRESETS if p.scope == CLUB)
TEAM_PRESETS = tuple(p.key for p in _PRESETS if p.scope == TEAM)
ASSOCIATION_PRESETS = tuple(p.key for p in _PRESETS if p.scope == ASSOCIATION)
PRESETS_WITH_PEOPLE = tuple(p.key for p in _PRESETS if "people.manage" in p.actions)


def scope_type_of(
    league_id: Optional[int],
    team_id: Optional[int],
    club_id: Optional[int] = None,
    association_id: Optional[int] = None,
) -> str:
    """The scope type a (league, team, club, association) tuple describes."""
    if association_id is not None:
        return ASSOCIATION
    if club_id is not None:
        return CLUB
    if team_id is not None:
        return TEAM
    if league_id is not None:
        return LEAGUE
    return PLATFORM


def scope_key_of(
    league_id: Optional[int],
    team_id: Optional[int],
    club_id: Optional[int] = None,
    association_id: Optional[int] = None,
) -> str:
    """``sys``, ``league:<id>``, ``club:<id>``, ``team:<id>`` or ``association:<id>``."""
    if association_id is not None:
        return f"association:{association_id}"
    if club_id is not None:
        return f"club:{club_id}"
    if team_id is not None:
        return f"team:{team_id}"
    if league_id is not None:
        return f"league:{league_id}"
    return "sys"


def actions_of(preset: Optional[str], action: Optional[str]) -> FrozenSet[str]:
    """Every action a grant of this preset or single action holds."""
    return PRESETS[preset].actions if preset else frozenset({action})


# --- rollout areas (D33, plan 2.1) ------------------------------------------

LEAGUE_AREAS = (
    "gamedays",
    "people",
    "scoring",
    "rosters",
    "officials",
    "templates",
    "visibility",
    "team-accounts",
)
PLATFORM_AREAS = ("admin", "officials-dept", "misc", "associations")
AREAS = LEAGUE_AREAS + PLATFORM_AREAS

# The area whose switch decides each action. Public reads have none: they never
# depend on the switch. Judgement calls: `roster.*`/`passcheck.*` sit in `rosters`
# (the writes and the pass check), while draft reads are `visibility`; the
# `visibility` area's roster and pass-check reads of non-public data (R5-2) are
# separate `visible_to` checks, not these actions. `template.share_global` is
# platform-wide with no league, so it uses `misc`.
ACTION_AREA = {
    "gameday.read": None,
    "standings.read": None,
    "gameday.read_draft": "visibility",
    "gameday.create": "gamedays",
    "gameday.edit": "gamedays",
    "team.manage": "gamedays",
    "club.manage": "gamedays",
    "league.configure": "gamedays",
    "template.share": "templates",
    "template.share_global": "misc",
    "team.create_mock": "misc",
    "matchreport.read": "misc",
    "league.overview": "misc",
    "analytics.read": "misc",
    "dbaccess.request": "misc",
    "game.score": "scoring",
    "game.assign_officials": "scoring",
    "game.release_lock": "scoring",
    "roster.read": "rosters",
    "roster.edit": "rosters",
    "transfer.approve": "rosters",
    "passcheck.read": "rosters",
    "passcheck.run": "rosters",
    "officials.assign": "officials",
    "officials.read_unmasked": "officials",
    "officials.manage": "officials-dept",
    "league.create": "admin",
    "platform.configure": "admin",
    "people.manage": "people",
    "association.manage": "associations",
    "flagfun.register": "gamedays",
    "flagfun.manage": "misc",
}


def label_for(definition) -> str:
    """The action/preset label in the active language (German default, English
    while an English language is active)."""
    from django.utils.translation import get_language

    language = (get_language() or "de").lower()
    if language.startswith("en"):
        return definition.label_en
    return definition.label_de
