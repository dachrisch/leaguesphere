"""In-process registry for cross-app hook implementations (Phase 1, #2537).

`gamedays` defines the hook names; consumer apps register implementations from
their `AppConfig.ready()` (via `<app>/service/gamedays_hooks.py::register()`).
Registration is idempotent: running `ready()` twice never duplicates an entry.

An unregistered hook fails loudly: silently falling back would hide a consumer
whose `INSTALLED_APPS` entry or `ready()` registration was dropped. The only
exceptions are the two documented `is_registered()` fallbacks.
"""

from __future__ import annotations

from django.core.exceptions import ImproperlyConfigured

_IMPLEMENTATIONS: dict[str, tuple] = {}
_OWNERS: dict[str, str] = {}

# Single source of truth for the startup system check. A layer adds a hook
# here only when the consumer that implements it exists.
HOOK_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "gameday_designer": (
        "template_for_gameday",
        "slots_for_template",
        "update_rules_for_template",
        "update_rule_for_slot",
        # Required: the designer-template strategy's applies() predicate.
        # An installed designer without it fails phase1.E001 (no silent
        # fallback to canvas/legacy for a gameday with a TemplateApplication).
        "has_template_application",
        # Designer canvas (N3): gamedays no longer reads the canvas schema.
        "canvas_progression",
        "validate_canvas_progression",
        "publish_canvas",
        "auto_assign_officials",
        "sync_canvas_node_scores",
        "swiss_standings",
    ),
    "league_table": (
        "season_settings",
        "season_config",
        "rank_by_games",
        "compute_final_table",
        "gameday_statistic_settings",
        "season_statistic_settings",
        "show_player_names",
        "top_n_player",
        "league_season_configs_for_pairs",
        "season_config_gaps",
        "standing_state_parts",
        "build_standings",
        "group_options",
        "group_by_id",
    ),
    "liveticker": (
        "live_feed",
        "today_statuses",
        "gameday_ticker_url",
        "league_calendar_url",
        "team_calendar_url",
    ),
    "officials": (
        "detail_signups",
        "current_licenses",
        "sync_team_rename",
        "flagfun_official_options",
    ),
    "passcheck": (
        "staff_passcheck_details",
        "annotate_passcheck",
        "verified_team_ids",
        "eligibility_rule_gaps",
    ),
    "roster": (
        "player_jersey_names",
        "jersey_players",
        "roster_rows",
    ),
}


def owner_for_hook(name):
    """The app that owns a hook, from the system-check requirements."""
    for app, required in HOOK_REQUIREMENTS.items():
        if name in required:
            return app
    return "a consumer app"


def register(name, impl, owner):
    """Register (or replace) the implementation for a hook.

    Only the owning app may replace an implementation; a different owner
    signals a misconfigured or conflicting AppConfig and fails loudly.
    """
    if name in _OWNERS and _OWNERS[name] != owner:
        raise ImproperlyConfigured(
            f"Hook '{name}' is owned by '{_OWNERS[name]}'; "
            f"'{owner}' cannot replace it."
        )
    _IMPLEMENTATIONS[name] = (impl, owner)
    _OWNERS[name] = owner


def is_registered(name):
    return name in _IMPLEMENTATIONS


def get(name):
    """Return the implementation or fail with an actionable message."""
    if name not in _IMPLEMENTATIONS:
        raise ImproperlyConfigured(
            f"Hook '{name}' (owner: {owner_for_hook(name)}) "
            "is not registered. "
            "Check that the owning app is in INSTALLED_APPS and that its "
            "AppConfig.ready() calls register()."
        )
    return _IMPLEMENTATIONS[name][0]


def names():
    return tuple(sorted(_IMPLEMENTATIONS))


def reset():
    """Clear the registry (tests only), including owner metadata."""
    _IMPLEMENTATIONS.clear()
    _OWNERS.clear()
