from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class DbaccessConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "dbaccess"
    verbose_name = _("dbaccess.app.verbose_name")
