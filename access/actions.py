"""The action catalogue and the presets (R67, D17).

One code module: every action has a stable key, German/English labels and the
scope types it can be held in. Presets are bundles of actions with a fixed scope
shape. Changing a preset needs an update of the requirements' section 3.4
matrix and the ADR (D11/D17).

Scope types: ``platform`` (a ``sys`` grant), ``league`` (``league:<id>``),
``club`` (``club:<id>``), ``team`` (``team:<id>``). An action lists every
type it may be granted in.
``public_read`` actions are answered without a grant and are not grantable.
"""

from dataclasses import dataclass
from typing import Dict, FrozenSet, Optional, Tuple

from django.utils.translation import gettext_lazy as _

PLATFORM = "platform"
LEAGUE = "league"
CLUB = "club"
TEAM = "team"
SCOPE_TYPES = (PLATFORM, LEAGUE, CLUB, TEAM)


@dataclass(frozen=True)
class ActionDef:
    key: str
    label: object
    scopes: Tuple[str, ...]
    public_read: bool = False

    @property
    def platform(self) -> bool:
        """Platform-only action: no league or team scope exists for it."""
        return self.scopes == (PLATFORM,)


def _a(key, *scopes, public_read=False):
    return ActionDef(key, _ACTION_LABELS[key], tuple(scopes), public_read)


_ACTION_LABELS = {
    "gameday.read": _("access.action.gameday.read.label"),
    "standings.read": _("access.action.standings.read.label"),
    "gameday.read_draft": _("access.action.gameday.read_draft.label"),
    "gameday.create": _("access.action.gameday.create.label"),
    "gameday.edit": _("access.action.gameday.edit.label"),
    "team.manage": _("access.action.team.manage.label"),
    "club.manage": _("access.action.club.manage.label"),
    "template.share": _("access.action.template.share.label"),
    "template.share_global": _("access.action.template.share_global.label"),
    "team.create_mock": _("access.action.team.create_mock.label"),
    "game.score": _("access.action.game.score.label"),
    "game.assign_officials": _("access.action.game.assign_officials.label"),
    "game.release_lock": _("access.action.game.release_lock.label"),
    "roster.read": _("access.action.roster.read.label"),
    "roster.edit": _("access.action.roster.edit.label"),
    "transfer.approve": _("access.action.transfer.approve.label"),
    "passcheck.read": _("access.action.passcheck.read.label"),
    "passcheck.run": _("access.action.passcheck.run.label"),
    "officials.assign": _("access.action.officials.assign.label"),
    "officials.read_unmasked": _("access.action.officials.read_unmasked.label"),
    "officials.manage": _("access.action.officials.manage.label"),
    "matchreport.read": _("access.action.matchreport.read.label"),
    "league.overview": _("access.action.league.overview.label"),
    "analytics.read": _("access.action.analytics.read.label"),
    "dbaccess.request": _("access.action.dbaccess.request.label"),
    "league.configure": _("access.action.league.configure.label"),
    "league.create": _("access.action.league.create.label"),
    "platform.configure": _("access.action.platform.configure.label"),
    "people.manage": _("access.action.people.manage.label"),
}


_ACTIONS = (
    # public reads: answered without a grant, never grantable
    _a("gameday.read", public_read=True),
    _a("standings.read", public_read=True),
    # gamedays
    _a("gameday.read_draft", LEAGUE),
    _a("gameday.create", LEAGUE),
    _a(
        "gameday.edit",
        LEAGUE,
    ),
    _a("team.manage", LEAGUE),
    _a("club.manage", LEAGUE, CLUB),
    _a("template.share", LEAGUE),
    _a(
        "template.share_global",
        PLATFORM,
    ),
    _a(
        "team.create_mock",
        PLATFORM,
    ),
    # the field
    _a("game.score", "Scorecard benutzen", "Use scorecard", LEAGUE, CLUB, TEAM),
    _a(
        "game.assign_officials",
        LEAGUE,
        CLUB,
        TEAM,
    ),
    _a("game.release_lock", LEAGUE),
    # rosters and pass check
    _a("roster.read", LEAGUE, CLUB, TEAM),
    _a("roster.edit", LEAGUE, CLUB, TEAM),
    _a(
        "transfer.approve",
        LEAGUE,
        CLUB,
        TEAM,
    ),
    _a("passcheck.read", LEAGUE, CLUB, TEAM),
    _a(
        "passcheck.run",
        LEAGUE,
        CLUB,
        TEAM,
    ),
    # officials
    _a("officials.assign", LEAGUE),
    _a(
        "officials.read_unmasked",
        PLATFORM,
        LEAGUE,
        CLUB,
        TEAM,
    ),
    _a(
        "officials.manage",
        PLATFORM,
        LEAGUE,
    ),
    # reports, analytics and tools (R3-9, platform area `misc`)
    _a("matchreport.read", LEAGUE),
    _a("league.overview", LEAGUE),
    _a("analytics.read", PLATFORM),
    _a(
        "dbaccess.request",
        PLATFORM,
    ),
    # league and platform
    _a("league.configure", LEAGUE),
    _a("league.create", PLATFORM),
    _a("platform.configure", PLATFORM),
    _a("people.manage", LEAGUE, CLUB, TEAM),
)

ACTIONS: Dict[str, ActionDef] = {a.key: a for a in _ACTIONS}
GRANTABLE_ACTIONS = tuple(a.key for a in _ACTIONS if not a.public_read)


@dataclass(frozen=True)
class PresetDef:
    key: str
    label: object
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
    }
)
# D42: a shared team account (username == the team's name) holds what a team
# manager holds except handing out grants: anyone with the password could.
_TEAM_ACCOUNT = _TEAM_MANAGER - {"people.manage"}
_CLUB_MANAGER = _TEAM_MANAGER | frozenset({"club.manage"})
_SCOREKEEPER = frozenset(
    {"game.score", "game.assign_officials", "passcheck.read", "passcheck.run"}
)
_OFFICIALS_COORDINATOR = frozenset({"officials.manage", "officials.read_unmasked"})

_PRESET_LABELS = {
    "SYSTEM_ADMIN": _("access.preset.SYSTEM_ADMIN.label"),
    "LEAGUE_ADMIN": _("access.preset.LEAGUE_ADMIN.label"),
    "TEAM_MANAGER": _("access.preset.TEAM_MANAGER.label"),
    "CLUB_MANAGER": _("access.preset.CLUB_MANAGER.label"),
    "SCOREKEEPER": _("access.preset.SCOREKEEPER.label"),
    "TEAM_ACCOUNT": _("access.preset.TEAM_ACCOUNT.label"),
    "OFFICIALS_COORDINATOR": _("access.preset.OFFICIALS_COORDINATOR.label"),
}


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
        _PRESET_LABELS["OFFICIALS_COORDINATOR"],
        PLATFORM,
        _OFFICIALS_COORDINATOR,
    ),
)
PRESETS: Dict[str, PresetDef] = {p.key: p for p in _PRESETS}
PRESET_KEYS = tuple(PRESETS)
PLATFORM_PRESETS = tuple(p.key for p in _PRESETS if p.scope == PLATFORM)
LEAGUE_PRESETS = tuple(p.key for p in _PRESETS if p.scope == LEAGUE)
CLUB_PRESETS = tuple(p.key for p in _PRESETS if p.scope == CLUB)
TEAM_PRESETS = tuple(p.key for p in _PRESETS if p.scope == TEAM)
PRESETS_WITH_PEOPLE = tuple(p.key for p in _PRESETS if "people.manage" in p.actions)


def scope_type_of(
    league_id: Optional[int], team_id: Optional[int], club_id: Optional[int] = None
) -> str:
    """The scope type a (league, team, club) triple describes."""
    if club_id is not None:
        return CLUB
    if team_id is not None:
        return TEAM
    if league_id is not None:
        return LEAGUE
    return PLATFORM


def scope_key_of(
    league_id: Optional[int], team_id: Optional[int], club_id: Optional[int] = None
) -> str:
    """``sys``, ``league:<id>``, ``club:<id>`` or ``team:<id>``."""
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
PLATFORM_AREAS = ("admin", "officials-dept", "misc")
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
}


def label_for(definition) -> str:
    """The action/preset label in the active language (German default, English
    while an English language is active)."""
    from django.utils.translation import get_language

    language = (get_language() or "de").lower()
    if language.startswith("en"):
        return definition.label_en
    return definition.label_de
