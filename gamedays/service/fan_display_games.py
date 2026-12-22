"""DB-backed game-row annotations for fan display names (#3267)."""

from gamedays.models import Gameresult
from gamedays.service.fan_display import resolve_fan_displays


def annotate_games_fan_display(games_to_whistle):
    """Add the additive fan-facing ``home_display``/``away_display``.

    The existing ``home``/``away`` columns stay the full ``Team.description``
    (the field app's logic and management rely on them); the display pair is
    the shared hierarchy, resolved across the whole list so duplicate club
    brands disambiguate.
    """
    if not games_to_whistle:
        return
    game_ids = [row["id"] for row in games_to_whistle]
    teams_by_game = {}
    all_teams = {}
    results = Gameresult.objects.filter(gameinfo_id__in=game_ids).select_related(
        "team", "team__club"
    )
    for result in results:
        teams_by_game.setdefault(result.gameinfo_id, {})[
            bool(result.isHome)
        ] = result.team
        if result.team is not None:
            all_teams.setdefault(result.team.pk, result.team)
    displays = resolve_fan_displays(all_teams.values())
    for row in games_to_whistle:
        teams = teams_by_game.get(row["id"], {})
        home = teams.get(True)
        away = teams.get(False)
        row["home_display"] = (
            displays[home.pk].full_name
            if home is not None and home.pk in displays
            else row.get("home")
        )
        row["away_display"] = (
            displays[away.pk].full_name
            if away is not None and away.pk in displays
            else row.get("away")
        )
