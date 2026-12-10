"""Shared fixtures for the dbaccess tests."""

import pytest

from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


@pytest.fixture(autouse=True)
def _fresh_request_path_caches():
    """Start every test with fresh DB-guard and maintenance caches.

    The DB-guard ping is cached for 10 s from whenever it last ran. A test that
    warms it with one request and counts the queries of the next can see it
    expire in between when an earlier test set it almost 10 s before (CI saw a
    `SELECT 1` as the extra query in the detail-page count). Pinning both at the
    start gives each test a full window.
    """
    pin_request_path_caches()
