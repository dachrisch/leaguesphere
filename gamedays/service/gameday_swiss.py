"""Swiss standings context for the public gameday page."""

from gamedays.service import designer_hooks


def swiss_standings_context(gameday, gs):
    """Standings payload when the gameday is a Swiss tournament."""
    if not (gs.has_swiss_games() or gameday.format == "swiss"):
        return None
    state = getattr(gameday, "designer_state", None)
    state_data = state.state_data if state is not None else None
    if not isinstance(state_data, dict) or not state_data.get("swiss"):
        return None
    return designer_hooks.swiss_standings(gameday)
