from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class PasscheckConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "passcheck"
    verbose_name = _("Passkontrolle")

    def ready(self):
        from core.roster_port import register_club_reader
        from passcheck.service.club_reader import PasscheckClubReader
        from passcheck.service.gamedays_hooks import register

        register()
        # The club/eligibility half of the roster port: roster reads it without
        # importing passcheck (siblings in .importlinter).
        register_club_reader(PasscheckClubReader())
