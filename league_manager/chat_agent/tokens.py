from django.conf import settings
from django.core import signing

OWNER_COOKIE = "chat_owner"
COOKIE_MAX_AGE = 15 * 60
SALT = "league_manager.chat.owner"


def signed_owner(request):
    try:
        return signing.loads(
            request.COOKIES.get(OWNER_COOKIE, ""), salt=SALT, max_age=COOKIE_MAX_AGE
        )
    except signing.BadSignature:
        return None


def cookie_settings():
    return {
        "max_age": COOKIE_MAX_AGE,
        "httponly": True,
        "secure": not settings.DEBUG,
        "samesite": "Lax",
        "path": "/",
    }
