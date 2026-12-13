import logging
from django.db import connection
from django.core.cache import cache
from django.shortcuts import redirect
from django.urls import reverse
from django.http import HttpResponse
from django.utils.translation import get_language, gettext

from league_manager.constants import (
    SERVICE_WORKER_PATHS,
    STATIC_INFO_PATHS,
    STATIC_INFO_PREFIXES,
)

logger = logging.getLogger(__name__)

ERROR_HTML = """<!DOCTYPE html>
<html lang="%(lang)s">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="refresh" content="10">
    <title>%(title)s - LeagueSphere</title>
    <link crossorigin="anonymous" href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
    <style>
        body { background-color: #f8f9fa; display: flex; align-items: center; justify-content: center; height: 100vh; margin: 0; }
        .error-container { max-width: 600px; padding: 2rem; background: white; border-radius: 8px; box-shadow: 0 4px 6px rgba(0,0,0,0.1); text-align: center; }
        h1 { color: #dc3545; }
    </style>
</head>
<body>
    <div class="error-container">
        <h1>%(title)s</h1>
        <p class="lead mt-4">
            %(lead)s
        </p>
        <div class="alert alert-warning mt-4" role="alert">
            %(working)s
        </div>
        <p class="text-muted small mt-4">
            %(thanks)s
        </p>
    </div>
</body>
</html>"""


def _error_html():
    return ERROR_HTML % {
        "lang": get_language(),
        "title": gettext("Datenbank nicht erreichbar"),
        "lead": gettext(
            "LeagueSphere kann momentan keine Verbindung zur Datenbank herstellen."
        ),
        "working": gettext(
            "Wir arbeiten bereits an einer Lösung. "
            "Bitte versuche es in ein paar Minuten erneut."
        ),
        "thanks": gettext("Vielen Dank für dein Verständnis."),
    }


class DatabaseGuardMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.db_status_cache_key = "db_connection_status"

    def __call__(self, request):
        # The worker must stay reachable during an outage: a redirect here
        # would leave installed devices on their first cached build forever.
        if request.path in SERVICE_WORKER_PATHS:
            return self.get_response(request)

        # Determine error URL
        try:
            error_url = reverse("database-error")
        except:
            error_url = "/database-error/"

        # Skip check for static assets and static info files (robots.txt,
        # sitemap.xml, llms*.txt, .well-known) that must remain reachable
        # during a database outage
        if (
            request.path.startswith(STATIC_INFO_PREFIXES)
            or request.path in STATIC_INFO_PATHS.values()
        ):
            return self.get_response(request)

        # Check DB status
        db_online = cache.get(self.db_status_cache_key)

        if db_online is None:
            # Skip check for the error page itself during the active probe to avoid recursion if something goes wrong
            # but usually we want to know the status.
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
                db_online = True
                cache.set(self.db_status_cache_key, True, 10)  # Cache success for 10s
            except Exception as e:
                logger.error(f"Database connection guard detected failure: {e}")
                db_online = False
                cache.set(self.db_status_cache_key, False, 5)  # Cache failure for 5s

        # Store status on request for other middlewares
        request.db_online = db_online

        if not db_online:
            # If we are on the error page, return the response directly to bypass the rest of the stack
            # (bypasses SessionMiddleware, AuthenticationMiddleware, and DebugToolbarMiddleware)
            if request.path.startswith(error_url):
                return HttpResponse(_error_html(), content_type="text/html", status=503)

            # Allow health check to proceed but with the db_online=False flag set
            if request.path.startswith("/health/"):
                return self.get_response(request)

            # For all other pages, redirect to the error page
            return redirect(error_url)

        # DB is online. If the user is still parked on the error page (e.g. it
        # auto-refreshed after the database recovered), send them back to the app.
        if request.path.startswith(error_url):
            return redirect("/")

        return self.get_response(request)
