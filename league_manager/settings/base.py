import os
import tempfile
from pathlib import Path

from django.contrib import messages

# Build paths inside the project like this: os.path.join(BASE_DIR, ...)
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parents[2]

SECRET_KEY = os.environ.get("SECRET_KEY")

# Commit SHA baked into the image at build time (container/app.Dockerfile).
# /health/version/ reports it so the Phase 0c equivalence harness can prove
# which candidate is actually live. "unknown" outside a Docker build.
BUILD_SHA = os.environ.get("LEAGUESPHERE_GIT_SHA", "unknown")

# Every React app is served (or dev-proxied) same-origin. Third-party pages may
# read exactly two things, both anonymous, read-only and never credentialed:
#   - /api/snapshot/            the public API
#   - /dal/team/                the team autocomplete the OFFD/Moodle signup form
#                               (offd.de) renders in its footer
# Every other route (admin, auth, the internal /api/ endpoints, HTML pages) gets
# no CORS headers at all.
# NOTE: the trailing slash is significant for /api/snapshot/ — CorsMiddleware
# runs before CommonMiddleware's APPEND_SLASH redirect, so /api/snapshot (no
# slash) gets no CORS headers by design. The share widget must use the exact
# trailing-slash URL. For /dal/team the pattern accepts both spellings: the
# Moodle footer was written against the slashless URI, and the 301 it produces
# then carries the headers through to the redirect target.
# /openapi.json is the snapshot's static description: browser-based API tools
# load it cross-origin.
CORS_URLS_REGEX = r"^(/api/snapshot/|/openapi\.json|/dal/team/?)$"
CORS_ALLOW_ALL_ORIGINS = True  # only on CORS_URLS_REGEX
# Vestigial deny-by-default: ALLOW_ALL takes precedence on matched paths;
# unmatched paths get nothing either way. Kept empty so a future
# ALLOW_ALL=False flip stays deny-by-default.
CORS_ALLOWED_ORIGINS = []
CORS_ALLOW_CREDENTIALS = False
CORS_ALLOW_METHODS = ("GET", "HEAD", "OPTIONS")
CORS_ALLOW_HEADERS = ("accept", "accept-language", "content-language", "if-none-match")
CORS_EXPOSE_HEADERS = ("ETag", "Retry-After")

# Application definition

INSTALLED_APPS = [
    "gamedays.apps.GamedaysConfig",
    "gameevents.apps.GameeventsConfig",
    "access.apps.AccessConfig",
    "core",
    "crispy_forms",
    "crispy_bootstrap5",
    "dal",
    "dal_select2",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",
    "django.contrib.sitemaps",
    "league_manager.apps.LeagueManagerConfig",
    "rest_framework",
    "drf_spectacular",
    "scorecard",
    "scorecard_v2",
    "liveticker",
    "league_table",
    "corsheaders",
    "teammanager",
    "officials",
    "accounts",
    "knox",
    "passcheck",
    "roster",
    "gameday_designer",
    "matchreport",
    "journey",
    "share",
    "home",
    "dbaccess",
    "notifications.apps.NotificationsConfig",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "league_manager.middleware.db_guard.DatabaseGuardMiddleware",
    "league_manager.middleware.maintenance.MaintenanceModeMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "access.impersonation.ImpersonationMiddleware",
    "access.middleware.AuthzContextMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
# RBAC request context (R1-7): the middleware above sets the core.authz actor and
# active league only when this is on. Off = today's behaviour; removed in R7-2.
AUTHENTICATION_BACKENDS = ["notifications.auth_backends.NotificationsBackend"]

AUTHZ_CONTEXT = os.environ.get("AUTHZ_CONTEXT", "false") == "true"

# RBAC R2-2: link a Django account to its official on Moodle sign-in and act as
# that official without a Moodle session. Off by default; removed in R7-2.
AUTHZ_OFFICIAL_LINK = os.environ.get("AUTHZ_OFFICIAL_LINK", "false") == "true"

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "league-manager-cache",
    },
    # Snapshot payload cache: file-based so the TTL dump is shared across
    # gunicorn worker processes (LocMemCache would rebuild it per worker).
    # Ephemeral by design -- a cold cache only costs one rebuild.
    "snapshot": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": os.environ.get(
            "SNAPSHOT_CACHE_DIR",
            os.path.join(tempfile.gettempdir(), "leaguesphere-snapshot-cache"),
        ),
    },
}

PAGES_LINKS = {
    "GENERIC_GAME_SCHEDULE_GOOGLE_SHEETS": "https://docs.google.com/spreadsheets/d/1YRZk1Gt4OzBVzUamRIktJOFrMhmvGMk0ziGxmeih-ZY/edit?usp=sharing",
}

ROOT_URLCONF = "league_manager.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "league_manager.context_processors.global_menu",
                "league_manager.context_processors.nav_catalogue",
                "league_manager.context_processors.version_number",
                "league_manager.context_processors.pages_links",
                "league_manager.context_processors.demo_mode",
                "league_manager.context_processors.chat_enabled",
                "league_manager.context_processors.chat_ticket_enabled",
                "liveticker.context_processors.live_nav",
                "access.context_processors.impersonation",
            ],
        },
    },
]

MESSAGE_TAGS = {
    messages.ERROR: "danger",
}

WSGI_APPLICATION = "league_manager.wsgi.application"

# Database
# https://docs.djangoproject.com/en/3.0/ref/settings/#databases


# Password validation
# https://docs.djangoproject.com/en/3.0/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Sites framework
SITE_ID = 1

# Sitemap domain configuration
# Override in environment-specific settings (dev.py, prod.py)
SITEMAP_DOMAIN = "example.com"  # Default for tests

# Internationalization
# https://docs.djangoproject.com/en/3.0/topics/i18n/

LANGUAGE_CODE = "de"
LANGUAGES = [("de", "Deutsch"), ("en", "English")]
LOCALE_PATHS = [BASE_DIR / "locale"]

USE_I18N = True
TIME_ZONE = "Europe/Berlin"

# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/3.0/howto/static-files/
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "league_manager/league_manager/static"
STATICFILES_DIRS = [
    BASE_DIR / "journey_dashboard/static",
    BASE_DIR / "gamedays/static",
    BASE_DIR / "officials/static",
    BASE_DIR / "share/static",
]

MEDIA_ROOT = BASE_DIR / "league_manager/media"
MEDIA_URL = "/media/"

# Crispy
CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap5"
CRISPY_TEMPLATE_PACK = "bootstrap5"

LOGIN_REDIRECT_URL = "home"
LOGIN_URL = "login"

GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID")

REST_FRAMEWORK = {
    # drf-spectacular's AutoSchema (Phase 8, C1): the schema is generated from
    # the same views and serializers the API serves.
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticatedOrReadOnly",
    ),
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "knox.auth.TokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ),
    # Public read surface (liveticker, gamedays, league table) is anonymous;
    # throttle unauthenticated traffic to protect the dynamic endpoints.
    "DEFAULT_THROTTLE_CLASSES": ("rest_framework.throttling.AnonRateThrottle",),
    # Reverse proxies in front of the app (Caddy is one). DRF's throttles read
    # the client from X-Forwarded-For using this count; with None it trusts the
    # whole chain, which a client can forge to dodge a per-IP rate.
    "NUM_PROXIES": int(os.environ.get("NUM_PROXIES", "1")),
    "DEFAULT_THROTTLE_RATES": {
        "anon": "120/min",
        # The snapshot dump is expensive by design (whole scopes in one
        # response); throttle it strictly so it cannot be used for DoS.
        "snapshot": "60/hour",
        # Rebuilds of narrow (team/league/season/date) snapshot scopes; each
        # scope rebuilds at most every 30 s, this bounds one IP across scopes.
        "snapshot_rebuild": "600/hour",
        # The anonymous fan-push endpoints (config, subscribe, unsubscribe):
        # one device subscribes a handful of times, so this is generous for a
        # fan and tight for a script. Per client IP, and a stadium/carrier NAT
        # puts many fans in one bucket, so the limit is sized for a venue
        # (hundreds of devices subscribing in an hour), not for one person.
        "liveticker_push": "600/hour",
        # Omnisearch (`/api/nav/search/`): the header searches on every page,
        # so the endpoint has its own per-client scope and rate.
        "nav_search": "60/min",
    },
}


# MYSQL_DB_NAME / MYSQL_PWD are legacy aliases; the canonical names are the
# MariaDB image-standard MYSQL_DATABASE / MYSQL_PASSWORD. Keep the fallbacks
# until every deployment supplies the canonical pair. Presence (not truthiness)
# decides which name wins, so an intentionally empty password stays empty.
def _db_setting(canonical, legacy, default):
    if canonical in os.environ:
        return os.environ[canonical]
    if legacy in os.environ:
        return os.environ[legacy]
    return default


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": _db_setting("MYSQL_DATABASE", "MYSQL_DB_NAME", "test_db"),
        # 'NAME': 'test_5erdffl$league_manager2',
        # 'NAME': 'test_demodffl$default',
        "USER": os.environ.get("MYSQL_USER", "user"),
        "PASSWORD": _db_setting("MYSQL_PASSWORD", "MYSQL_PWD", "user"),
        "HOST": os.environ.get("MYSQL_HOST", "127.0.0.1"),
        "PORT": os.environ.get("MYSQL_PORT", "3306"),
        "CONN_MAX_AGE": 300,
        "OPTIONS": {
            "init_command": "SET default_storage_engine=InnoDB;",  # SET foreign_key_checks = 0;',
            # Fail fast when the DB host is unreachable/degraded so the
            # DatabaseGuardMiddleware probe can render the offline banner instead
            # of hanging until nginx returns a 504.
            "connect_timeout": 3,
        },
    },
}

MOODLE_URL = os.environ.get("MOODLE_URL")
MOODLE_WSTOKEN = os.environ.get("MOODLE_WSTOKEN")
# Write referee team assignments back to Moodle profiles (#3242): off by
# default for the production rollout; a write-capable token is required.
MOODLE_TEAM_WRITEBACK_ENABLED = (
    os.environ.get("MOODLE_TEAM_WRITEBACK_ENABLED", "false").strip().lower() == "true"
)
EQUIPMENT_APPROVAL_ENDPOINT = os.environ.get("EQUIPMENT_APPROVAL_ENDPOINT")
EQUIPMENT_APPROVAL_TOKEN = os.environ.get("EQUIPMENT_APPROVAL_TOKEN")

# Venue geocoding (#3245): Nominatim policy <=1 req/s, identifying UA, no bulk
# geocoding. Tests disable this in the root conftest.
VENUE_GEOCODING_ENABLED = (
    os.environ.get("VENUE_GEOCODING_ENABLED", "true").strip().lower() == "true"
)
VENUE_GEOCODING_URL = "https://nominatim.openstreetmap.org/search"
VENUE_GEOCODING_USER_AGENT = os.environ.get(
    "VENUE_GEOCODING_USER_AGENT",
    "LeagueSphere venue geocoder (+https://leaguesphere.app)",
)
VENUE_GEOCODING_TIMEOUT_SECONDS = float(
    os.environ.get("VENUE_GEOCODING_TIMEOUT_SECONDS", "5")
)
VENUE_GEOCODING_MIN_INTERVAL_SECONDS = float(
    os.environ.get("VENUE_GEOCODING_MIN_INTERVAL_SECONDS", "1.0")
)

JOURNEY_INACTIVITY_MINUTES = int(os.environ.get("JOURNEY_INACTIVITY_MINUTES", 30))

# --- liveticker -------------------------------------------------------------
# The feed is polled by every open ticker. Keep the page cache at 60 s until a
# measured k6 run on stage justifies a lower TTL; the setting lets that change
# ship without touching the view.
LIVETICKER_CACHE_SECONDS = int(os.environ.get("LIVETICKER_CACHE_SECONDS", "60"))
# Version 2 of the public ticker (TypeScript app under /liveticker/v2/). It
# is the default: /liveticker/, the gameday page link and the header ticker lead
# to it. "false" is the rollback and brings the legacy app back to those; the
# v2 routes stay reachable either way so a shared link never 404s.
LIVETICKER_V2_ENABLED = os.environ.get("LIVETICKER_V2_ENABLED", "true") == "true"

# --- liveticker live stream (SSE) ------------------------------------------
# Off by default: production keeps the 60 s polling until stage has proven the
# stream. The same flag gates the endpoint and the client (the template hands
# it to the app as a data attribute), so they cannot disagree.
LIVETICKER_STREAM_ENABLED = (
    os.environ.get("LIVETICKER_STREAM_ENABLED", "false") == "true"
)
# One aggregate pass per process per tick, independent of connected clients.
LIVETICKER_STREAM_POLL_SECONDS = float(
    os.environ.get("LIVETICKER_STREAM_POLL_SECONDS", "1.0")
)
# Comment-frame interval; also what keeps an idle connection open through
# proxies.
LIVETICKER_STREAM_HEARTBEAT_SECONDS = float(
    os.environ.get("LIVETICKER_STREAM_HEARTBEAT_SECONDS", "15")
)
# Per ASGI process. One worker, so this is the whole deployment's budget;
# beyond it the endpoint answers 503 + Retry-After and the client polls.
LIVETICKER_STREAM_MAX_CLIENTS = int(
    os.environ.get("LIVETICKER_STREAM_MAX_CLIENTS", "2000")
)
LIVETICKER_STREAM_RETRY_AFTER_SECONDS = int(
    os.environ.get("LIVETICKER_STREAM_RETRY_AFTER_SECONDS", "5")
)
# Consecutive failed poll cycles that mark the stream worker unhealthy. At the
# default 1 s poll this is ~10 s, long enough to ride out one blip and short
# enough that a dead DB connection cannot serve stale data for a night.
LIVETICKER_STREAM_MAX_TICK_FAILURES = int(
    os.environ.get("LIVETICKER_STREAM_MAX_TICK_FAILURES", "10")
)
# Docker restarts a container when it EXITS, not when its healthcheck is
# unhealthy, and there is no autoheal service. A poller that keeps failing is
# therefore not fixed by /health/stream/ alone: the worker exits itself after
# the failure limit above and gunicorn respawns it (fresh DB connections).
LIVETICKER_STREAM_EXIT_ON_FAILURE = (
    os.environ.get("LIVETICKER_STREAM_EXIT_ON_FAILURE", "true") == "true"
)

# --- liveticker fan push (F2) ----------------------------------------------
# Off and keyless by default: the VAPID key pair is deployment secret and is
# never committed, and the sender only runs where an environment enables it.
# liveticker/checks.py makes `manage.py check` fail if it is enabled without
# keys, so a misconfigured deploy stops before the worker starts.
LIVETICKER_PUSH_ENABLED = os.environ.get("LIVETICKER_PUSH_ENABLED", "false") == "true"
LIVETICKER_VAPID_PUBLIC_KEY = os.environ.get("LIVETICKER_VAPID_PUBLIC_KEY", "")
LIVETICKER_VAPID_PRIVATE_KEY = os.environ.get("LIVETICKER_VAPID_PRIVATE_KEY", "")
# Contact the push services can reach the operator at (RFC 8292 subject).
LIVETICKER_VAPID_SUBJECT = os.environ.get(
    "LIVETICKER_VAPID_SUBJECT", "mailto:info@leaguesphere.app"
)
LIVETICKER_PUSH_POLL_SECONDS = int(os.environ.get("LIVETICKER_PUSH_POLL_SECONDS", "30"))
LIVETICKER_PUSH_BATCH_SIZE = int(os.environ.get("LIVETICKER_PUSH_BATCH_SIZE", "100"))
# Hosts a Web Push endpoint may live on: the browser vendors' push services
# only. An entry matches itself and any subdomain (WNS uses one host per
# region). Subscribe rejects anything else, and the sender checks again so a
# stored row can never redirect a device's key. Comma-separated env override.
LIVETICKER_PUSH_ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get(
        "LIVETICKER_PUSH_ALLOWED_HOSTS",
        "fcm.googleapis.com,android.googleapis.com,"
        "push.services.mozilla.com,web.push.apple.com,notify.windows.com",
    ).split(",")
    if host.strip()
]

# --- temporary database access (dbaccess) ----------------------------------
# Feature switch for the request/approval surface. Off unless the deployment
# says otherwise, so a stack without a provisioner sidecar cannot accept
# requests it could never fulfil.
DBACCESS_ENABLED = os.environ.get("DBACCESS_ENABLED", "false") == "true"
# Fernet key for the credential reveal. Deliberately NOT in the database: the
# ciphertext it protects sits in dbaccess_request.secret_ct, which lands in the
# hourly backup, so this key is what makes a restored backup useless for
# reading credentials.
DBACCESS_SECRET_KEY = os.environ.get("DBACCESS_SECRET_KEY")
# Mirrors the constant the host reaper enforces. The database constraint in
# dbaccess.models pins the application side.
DBACCESS_TTL_CAP_HOURS = int(os.environ.get("DBACCESS_TTL_CAP_HOURS", 8))
# What the reveal page tells a person to connect to. These are properties of the
# host and stack, not of the request: stage's tunnel lands on a different
# account and port than prod's (its socat listener), so a hardcoded prod value
# would send a stage reader to a port that answers 1045.
DBACCESS_TUNNEL_HOST = os.environ.get("DBACCESS_TUNNEL_HOST", "servy.lehel.xyz")
DBACCESS_TUNNEL_USER = os.environ.get("DBACCESS_TUNNEL_USER", "dbeaver_tunnel")
DBACCESS_TUNNEL_PORT = os.environ.get("DBACCESS_TUNNEL_PORT", "33063")
DBACCESS_TUNNEL_KEY_ITEM = os.environ.get(
    "DBACCESS_TUNNEL_KEY_ITEM", "dbeaver prod tunnel key (servy)"
)
# The SSH side of the tunnel, which the reveal page prints next to the key item
# so a person can fill in both DBeaver tabs without opening the help page.
DBACCESS_TUNNEL_SSH_PORT = os.environ.get("DBACCESS_TUNNEL_SSH_PORT", "22")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
        },
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": True,
        },
        # the shadow comparator's counts (INFO) and disagreements (R2-5, R43)
        "authz": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}

# OpenAPI schema (Phase 8, C1). The committed schema/openapi.yaml is generated
# from these settings; scripts/check_openapi_schema.py regenerates it in CI and
# fails on any diff, so a serializer change must ship its schema update.
SPECTACULAR_SETTINGS = {
    "TITLE": "LeagueSphere API",
    "DESCRIPTION": (
        "The Django/DRF endpoints the LeagueSphere frontends consume. "
        "Internal endpoints; the only public, versioned contract is "
        "/api/snapshot/ (docs/topics/features/public-api/snapshot-v1.md)."
    ),
    "VERSION": "1.0.0",
    # The schema endpoint itself must not appear in the schema.
    "SERVE_INCLUDE_SCHEMA": False,
    "SCHEMA_PATH_PREFIX": "/api",
    "COMPONENT_SPLIT_REQUEST": True,
    # Third-party auth views cannot describe themselves; the hook drops them
    # instead of emitting warnings the repository cannot fix.
    "PREPROCESSING_HOOKS": [
        "league_manager.openapi.exclude_third_party_endpoints",
    ],
    "POSTPROCESSING_HOOKS": [
        "league_manager.openapi.dedupe_operation_ids",
    ],
}
# --- notifications and email ------------------------------------------------
# One switch: with email off, delivery rows are only recorded (D4, rollout).
NOTIFICATIONS_EMAIL_ENABLED = (
    os.environ.get("NOTIFICATIONS_EMAIL_ENABLED", "false").strip().lower() == "true"
)
NOTIFICATIONS_EMAIL_BATCH_SIZE = int(
    os.environ.get("NOTIFICATIONS_EMAIL_BATCH_SIZE", "100")
)
NOTIFICATIONS_EMAIL_POLL_SECONDS = int(
    os.environ.get("NOTIFICATIONS_EMAIL_POLL_SECONDS", "30")
)
# Django's own email backends (D5); production uses SMTP to Resend.
EMAIL_BACKEND = os.environ.get(
    "EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend"
)
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "true").strip().lower() == "true"
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "10"))
DEFAULT_FROM_EMAIL = os.environ.get(
    "DEFAULT_FROM_EMAIL", "LeagueSphere <noreply@leaguesphere.app>"
)
NOTIFICATIONS_REPLY_TO = os.environ.get(
    "NOTIFICATIONS_REPLY_TO", "info@leaguesphere.app"
)

# --- in-app chat copilot --------------------------------------------------
CHAT_AGENT_ENABLED = os.environ.get("CHAT_AGENT_ENABLED", "false") == "true"
OPENCODE_BASE_URL = os.environ.get("OPENCODE_BASE_URL", "")
OPENCODE_API_KEY = os.environ.get("OPENCODE_API_KEY", "")
OPENCODE_ALLOW_INSECURE_TLS = (
    os.environ.get("OPENCODE_ALLOW_INSECURE_TLS", "false") == "true"
)
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
CHAT_TICKET_DRAFT_DAILY_LIMIT = int(
    os.environ.get("CHAT_TICKET_DRAFT_DAILY_LIMIT", "5")
)
CHAT_TICKET_CONFIRM_DAILY_LIMIT = int(
    os.environ.get("CHAT_TICKET_CONFIRM_DAILY_LIMIT", "3")
)
CHAT_TICKET_UNDO_WINDOW_SECONDS = int(
    os.environ.get("CHAT_TICKET_UNDO_WINDOW_SECONDS", "600")
)
