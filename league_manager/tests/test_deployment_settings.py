"""Sanity checks on the prod/stage settings modules themselves, imported
directly since `check --deploy` needs a live MySQL connection.
"""

import importlib
import re

import pytest


@pytest.mark.parametrize(
    "module_name", ["league_manager.settings.prod", "league_manager.settings.stage"]
)
def test_cookies_hsts_and_ssl_redirect_enabled(module_name):
    settings_module = importlib.import_module(module_name)

    assert settings_module.SESSION_COOKIE_SECURE is True
    assert settings_module.CSRF_COOKIE_SECURE is True
    assert settings_module.SECURE_SSL_REDIRECT is True
    assert settings_module.SECURE_HSTS_SECONDS > 0
    assert settings_module.SECURE_HSTS_INCLUDE_SUBDOMAINS is True
    assert settings_module.SECURE_REFERRER_POLICY == "strict-origin-when-cross-origin"
    # The *backend* container healthcheck hits /health/ over plain HTTP; keep
    # it exempt from the SSL redirect. The frontend (nginx) container probes
    # /login/ and advertises X-Forwarded-Proto: https instead -- covered by
    # scripts/tests/test_container_healthcheck.py.
    assert any(
        re.match(pattern, "health/")
        for pattern in settings_module.SECURE_REDIRECT_EXEMPT
    )


def test_agent_stage_tunnel_origins_are_csrf_trusted():
    """Equivalence scripts POST through the long-lived ref/cand tunnels.

    Django's CsrfViewMiddleware checks the Origin against CSRF_TRUSTED_ORIGINS
    (ALLOWED_HOSTS alone is not enough). The tunnel hostnames are public in
    Certificate Transparency logs, never credentials.
    """
    settings_module = importlib.import_module("league_manager.settings.stage")
    for origin in (
        "https://4c674588450f112f.tqmkqsd5pajm.opentunnel.xyz",
        "https://12b40f208cf3024f.tqmkqsd5pajm.opentunnel.xyz",
    ):
        assert origin in settings_module.CSRF_TRUSTED_ORIGINS
