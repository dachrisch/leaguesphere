ADMIN_ALL_URLS = "admin-all-urls"
LEAGUE_MANAGER_MAINTENANCE = "maintenance"
MAINTENANCE_CONFIG_CACHE_KEY = "site_maintenance_config"
MAINTENANCE_CONFIG_CACHE_TTL = 30
MAINTENANCE_SCOPE_OFF = "off"
MAINTENANCE_SCOPE_FULL = "full"
MAINTENANCE_SCOPE_WRITES_ONLY = "writes_only"
MAINTENANCE_SCOPE_CUSTOM = "custom"

# Static info files for crawlers and AI agents, served without a database
# connection. Single source of truth:
# - league_manager/urls.py routes them (strip the leading slash for path())
# - maintenance-mode and database-guard middlewares exempt them exactly
# - facts.json (tier 2) advertises them in agentDocumentation
STATIC_INFO_PATHS = {
    "sitemap": "/sitemap.xml",
    "robots": "/robots.txt",
    "llms": "/llms.txt",
    "llms-full": "/llms-full.txt",
    "llms-dynamic": "/llms-dynamic.txt",
    "facts": "/facts.json",
    "openapi": "/openapi.json",
    "data-license": "/data-license.txt",
    "agents": "/agents.md",
    "security": "/.well-known/security.txt",
    "agent-card": "/.well-known/agent-card.json",
}

# Licence of the data /api/snapshot/ serves (not of the software, which is
# AGPL). Scope and exceptions: the /data-license.txt template.
DATA_LICENSE_ID = "CC-BY-NC-4.0"
DATA_LICENSE_URL = "https://creativecommons.org/licenses/by-nc/4.0/"
DATA_LICENSE_CREDIT = "Data: LeagueSphere (https://leaguesphere.app), CC BY-NC 4.0"

# Prefix-based exemptions for static assets and the RFC 8615 well-known
# directory (covers security.txt and agent-card.json).
STATIC_INFO_PREFIXES = ("/static/", "/media/", "/.well-known/")

# The Scorecard v2 service worker must stay reachable while the database is
# down or the site is in maintenance. A worker update answered with a redirect
# would leave every installed device on its first cached build. Single source
# of truth: both guard middlewares exempt these paths.
SERVICE_WORKER_PATHS = ("/scorecard/v2/sw.js",)


def static_info_url_pattern(key: str) -> str:
    """URL pattern for a STATIC_INFO_PATHS entry (paths carry a leading
    slash for middleware matching; Django path() patterns must not)."""
    return STATIC_INFO_PATHS[key].removeprefix("/")
