from django.apps import AppConfig
from django.db.models.signals import post_save


class AccessConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "access"

    def ready(self):
        from access import audit, policy, shadow
        from access.service import rollout
        from access.authentication import OfficialSessionAuthentication
        from core.authz import register_holders, register_policy, register_rollout
        from core.authz.drf import register_official_authentication
        from gamedays.models import League

        from access.service.holders import holders_of

        register_policy(policy.can, policy.scopes_for)
        register_holders(holders_of)
        register_rollout(rollout.rollout_mode_for)
        register_official_authentication(OfficialSessionAuthentication)
        shadow.install()
        audit.install()
        post_save.connect(
            seed_new_league, sender=League, dispatch_uid="access.seed_new_league"
        )


def seed_new_league(sender, instance, created, raw=False, **kwargs):
    """A new league starts *off* in its eight league areas (D33)."""
    if created and not raw:
        from access.service.rollout import seed_rows

        seed_rows(instance)
