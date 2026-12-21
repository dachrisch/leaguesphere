"""Model validators shared by the domain models and their forms."""

from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.utils.translation import gettext_lazy as _

_HTTP_SCHEMES = ("http", "https")
_url_validator = URLValidator(schemes=list(_HTTP_SCHEMES))


def validate_club_homepage(value):
    """Only absolute http/https URLs may be saved as a club homepage."""
    if not value:
        return
    if urlsplit(value).scheme.lower() not in _HTTP_SCHEMES:
        raise ValidationError(_("gamedays.models.club_homepage_http_only"))
    _url_validator(value)
