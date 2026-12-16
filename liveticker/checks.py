"""Deploy-time checks for the fan push (F2).

The VAPID keys are deployment secrets, so a half-configured environment --
push enabled but keyless -- must fail ``manage.py check`` (and with it the
deploy) instead of starting a sender that can only fail at the first send.
"""

from django.conf import settings
from django.core.checks import Error, register


@register()
def push_settings(app_configs, **kwargs):
    if not getattr(settings, "LIVETICKER_PUSH_ENABLED", False):
        return []
    missing = [
        name
        for name in ("LIVETICKER_VAPID_PUBLIC_KEY", "LIVETICKER_VAPID_PRIVATE_KEY")
        if not getattr(settings, name, "")
    ]
    if not missing:
        return []
    return [
        Error(
            "Fan push is enabled but its VAPID keys are missing.",
            hint="Set " + ", ".join(missing) + " or disable LIVETICKER_PUSH_ENABLED.",
            id="liveticker.E001",
        )
    ]
