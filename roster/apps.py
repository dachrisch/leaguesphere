from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class RosterConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "roster"
    verbose_name = _("Kader")

    def ready(self):
        from core.roster_port import register_roster_reader
        from roster.reader import RosterReader
        from roster.service import gamedays_hooks

        # The boundary: passcheck (and anything else below) asks the port.
        register_roster_reader(RosterReader())
        # The gameday-data hooks that read roster rows.
        gamedays_hooks.register()
