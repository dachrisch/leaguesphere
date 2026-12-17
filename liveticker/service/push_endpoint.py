"""Where a Web Push endpoint may point: the browser vendors' push services.

The anonymous subscriber hands us an endpoint, and the worker later POSTs the
encrypted alert (signed with our VAPID key) there. Without an allowlist any
https host could collect those requests; an IP literal or an explicit port
would let one host masquerade as another. The same check runs at subscribe
time and in the sender, because a stored row may predate the list or come from
a direct database write.
"""

import ipaddress
from urllib.parse import urlparse

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.translation import gettext


def validate_push_endpoint(endpoint: str) -> str:
    """Return ``endpoint`` unchanged, or raise ``ValidationError``."""
    try:
        parsed = urlparse(endpoint)
        host = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError as error:
        raise ValidationError(gettext("endpoint must be an https URL.")) from error
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValidationError(gettext("endpoint must be an https URL."))
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValidationError(gettext("endpoint must not be an IP address."))
    if port is not None:
        raise ValidationError(gettext("endpoint must not use an explicit port."))
    if not any(
        host == allowed or host.endswith("." + allowed)
        for allowed in settings.LIVETICKER_PUSH_ALLOWED_HOSTS
    ):
        raise ValidationError(gettext("endpoint is not a known push service."))
    return endpoint
