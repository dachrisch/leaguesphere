from django.apps import AppConfig
from django.db.models import Q
from django.utils.translation import gettext_lazy as _


def _current_season_override(league_id):
    """D10: the season ``LeagueSeasonConfig.current_for_league`` names, if any.

    Injected into ``gamedays.service.season.current_season`` from here: this app
    may import ``gamedays``, the other direction may not (layer contract).
    """
    from league_table.models import LeagueSeasonConfig

    return Q(
        pk__in=LeagueSeasonConfig.objects.filter(current_for_league=league_id).values(
            "season_id"
        )
    )


class LeagueTableConfig(AppConfig):
    name = "league_table"
    verbose_name = _("Liga-Tabelle")

    def ready(self):
        from gamedays.service.season import register_season_override
        from league_table.service.gamedays_hooks import register

        register()
        register_season_override(_current_season_override)
