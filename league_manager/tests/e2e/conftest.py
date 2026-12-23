"""Browser tests of the option D site header (desktop panel, mobile sheets).

Run them with::

    pytest league_manager/tests/e2e/ --ds=test_settings --headed

The pages load Bootstrap from its CDN, so the browser needs network access.
"""

import os

# The tests write through the ORM while the live server serves the same
# database in another thread.
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

import pytest
from django.core.servers.basehttp import WSGIServer
from django.test.testcases import LiveServerThread


def pytest_configure(config):
    """Enforce SQLite settings for E2E tests; exit early with a clear error."""
    ds = config.getoption("--ds", default=None, skip=True) or config.getini(
        "DJANGO_SETTINGS_MODULE"
    )
    if ds != "test_settings":
        pytest.exit(
            f"\nLeague manager E2E tests require SQLite settings.\n"
            f"Run with:  pytest league_manager/tests/e2e/ --ds=test_settings\n"
            f"Current DJANGO_SETTINGS_MODULE: {ds!r}\n",
            returncode=4,
        )


class SingleThreadedWSGIServer(WSGIServer):
    """One request at a time: concurrent access raises SQLITE_LOCKED."""

    def __init__(self, *args, connections_override=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.connections_override = connections_override or {}


LiveServerThread.server_class = SingleThreadedWSGIServer


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    return {**browser_context_args, "locale": "de-DE"}


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args):
    executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
    if executable:
        return {**browser_type_launch_args, "executable_path": executable}
    return browser_type_launch_args
