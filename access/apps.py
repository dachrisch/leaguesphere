from django.apps import AppConfig


class AccessConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "access"

    def ready(self):
        from access import policy
        from core.authz import register_policy

        register_policy(policy.can, policy.scopes_for)
