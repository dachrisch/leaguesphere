"""Browser tests of the league dashboard and the statistics page.

Run them with::

    pytest gamedays/tests/e2e/ --ds=test_settings

The pages load Bootstrap from its CDN, so the browser needs network access.
"""

import os

# The tests write through the ORM while the live server serves the same
# database in another thread.
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

import pytest
from django.core.servers.basehttp import WSGIServer
from django.test.testcases import LiveServerThread


class SingleThreadedWSGIServer(WSGIServer):
    """One request at a time: concurrent access raises SQLITE_LOCKED."""

    def __init__(self, *args, connections_override=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.connections_override = connections_override or {}


LiveServerThread.server_class = SingleThreadedWSGIServer


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    return {**browser_context_args, "locale": "de-DE"}
