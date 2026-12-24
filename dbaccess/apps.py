from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class DbaccessConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "dbaccess"
    verbose_name = _("dbaccess.app.verbose_name")

    def ready(self):
        from django.db.models.signals import post_migrate

        from dbaccess.sync import sync_tables_on_migrate

        post_migrate.connect(
            sync_tables_on_migrate,
            sender=self,
            dispatch_uid="dbaccess.sync_tables_on_migrate",
        )
