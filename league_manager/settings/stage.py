# noinspection PyUnresolvedReferences
from .base import *
from ._env_guard import require_env_vars

# Refuse to start without the DB/SECRET_KEY env vars (see _env_guard.py).
require_env_vars(__name__, "stage")

DEBUG = False
MOCK_TEAMS = False
ALLOWED_HOSTS = [
    "127.0.0.1",
    "stage.leaguesphere.app",
    "localhost",
    "django",
    "leaguesphere-stage.lehel.xyz",
    "leaguesphere-stage.lehel",
    "stage.leaguesphere.servyy-test.lxd",
]
CSRF_TRUSTED_ORIGINS = [
    "https://stage.leaguesphere.app",
    "https://leaguesphere-stage.lehel.xyz",
    "http://leaguesphere-stage.lehel",
    "https://stage.leaguesphere.servyy-test.lxd",
    "https://leaguesphere.app",
    # Long-lived ref/cand agent-stage opentunnel routes used by
    # scripts/equivalence: the browser POSTs through them, so Django's Origin
    # check needs them trusted (hostnames are public in CT logs).
    "https://4c674588450f112f.tqmkqsd5pajm.opentunnel.xyz",
    "https://12b40f208cf3024f.tqmkqsd5pajm.opentunnel.xyz",
]  # Workaround: Traefik rewrites Origin

# Sitemap domain for staging
SITEMAP_DOMAIN = "stage.leaguesphere.app"

# Trust X-Forwarded-Proto header from nginx proxy
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Trust X-Forwarded-Host header from reverse proxy chain (Traefik -> nginx)
USE_X_FORWARDED_HOST = True

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30  # start at 30 days, raise to a year once stable
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
# The *backend* container healthcheck hits /health/ over plain HTTP (no
# X-Forwarded-Proto), so keep it reachable instead of 301-redirecting it. The
# frontend (nginx) container probes /login/ instead and advertises
# X-Forwarded-Proto: https itself -- see container/healthcheck.sh.
SECURE_REDIRECT_EXEMPT = [r"^health/"]
