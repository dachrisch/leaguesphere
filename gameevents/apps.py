from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class GameeventsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "gameevents"
    verbose_name = _("gameevents.app.verbose_name")
