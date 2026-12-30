from django.conf import settings
from django.urls import reverse


class UrlService:
    @classmethod
    def absolute(cls, path: str) -> str:
        """Make an absolute site URL for a relative path (no scheme allowed)."""
        if not path:
            return ""
        if not path.startswith("/"):
            path = "/" + path
        domain = settings.SITEMAP_DOMAIN
        protocol = "https"
        if "localhost" in domain:
            protocol = "http"
        return f"{protocol}://{domain}{path}"

    @classmethod
    def build_absolute_url(cls, viewname: str, kwargs: dict = None) -> str:
        path = reverse(viewname, kwargs=kwargs or {})
        return cls.absolute(path)
