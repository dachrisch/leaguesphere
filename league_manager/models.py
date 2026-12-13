from django.db import models
from django.utils.translation import gettext_lazy as _

# The copilot models live in ``chat_agent`` (a plain package inside this
# app, not an installed app of its own). Importing the module here keeps
# them in the app registry even when no chat test is collected, so
# ``--nomigrations`` test databases still get their tables.
from league_manager.chat_agent import models as _chat_agent_models  # noqa: F401


class SiteConfiguration(models.Model):
    maintenance_mode = models.BooleanField(default=False)
    maintenance_scope = models.CharField(
        max_length=20,
        choices=[
            ("off", _("Off")),
            ("full", _("Full App (replace with maintenance screen)")),
            ("writes_only", _("Writes Only (block POST/PUT/PATCH/DELETE)")),
            ("custom", _("Custom (use page patterns below)")),
        ],
        default="off",
    )
    maintenance_pages = models.JSONField(
        default=list,
        help_text=_(
            'List of regex strings (only used when scope is "Custom"), '
            'e.g., ["^/api/.*", "^/dashboard/.*"]'
        ),
    )

    def save(self, *args, **kwargs):
        if self.__class__.objects.count():
            self.pk = self.__class__.objects.first().pk
        super().save(*args, **kwargs)

    def __str__(self):
        scope_labels = {
            "off": "OFF",
            "full": "FULL",
            "writes_only": "WRITES",
            "custom": "CUSTOM",
        }
        scope = scope_labels.get(self.maintenance_scope, self.maintenance_scope)
        return f"Maintenance: {scope}"
