from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class GamedaysConfig(AppConfig):
    name = "gamedays"
    verbose_name = _("Spieltage")

    def ready(self):
        # noinspection PyUnresolvedReferences
        import gamedays.service.signals
        from gamedays import checks  # noqa: F401  (register startup checks)
