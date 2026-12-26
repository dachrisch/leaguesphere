"""
Root pytest configuration for performance and query optimization checks.

Features:
- assertNumQueries() context manager for verifying query counts
- Automatic query counting on all database operations
- Warning system for tests exceeding query limits
"""

import atexit
import shutil
import tempfile

import pytest
from contextlib import contextmanager
from django.conf import settings
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.utils import translation


@contextmanager
def assertNumQueries(num):
    """
    Context manager to assert the exact number of queries executed.

    Usage:
        with assertNumQueries(1):
            response = self.client.get('/api/gamedays/')

    Args:
        num: Expected number of queries

    Raises:
        AssertionError: If actual query count doesn't match expected
    """
    with CaptureQueriesContext(connection) as context:
        yield context

    actual = len(context)
    if actual != num:
        # Print first few queries for debugging
        queries_str = "\n".join(
            [
                f"  {i+1}. {q['sql'][:100]}..."
                for i, q in enumerate(context.captured_queries[:5])
            ]
        )
        if len(context) > 5:
            queries_str += f"\n  ... and {len(context) - 5} more"

        raise AssertionError(
            f"Expected {num} queries, got {actual}.\n"
            f"Queries executed:\n{queries_str}"
        )


# Make assertNumQueries available globally in tests
@pytest.fixture
def assert_num_queries():
    """Pytest fixture providing assertNumQueries context manager."""
    return assertNumQueries


# Monkey-patch Django TestCase to support assertNumQueries
if not hasattr(TestCase, "assertNumQueries"):
    TestCase.assertNumQueries = assertNumQueries


@pytest.fixture(autouse=True)
def reset_queries():
    """Reset query count between tests."""
    connection.queries_log.clear()
    yield
    connection.queries_log.clear()


def _isolate_snapshot_cache():
    """Give every test process its own file-based snapshot cache.

    The default location is one directory in the system temp folder, so xdist
    workers and parallel test runs read and clear each other's entries, and
    query counts come out one or more off.
    """
    from django.conf import settings

    location = tempfile.mkdtemp(prefix="leaguesphere-test-snapshot-")
    settings.CACHES["snapshot"]["LOCATION"] = location
    atexit.register(shutil.rmtree, location, ignore_errors=True)


@pytest.fixture(autouse=True)
def independent_request_state():
    """Start every test with the same request state, whatever ran before it.

    The middleware caches expire after 10 and 30 seconds, and a request leaves
    its language active. Query counts and German texts would otherwise depend
    on the order and the speed of the tests.
    """
    from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

    pin_request_path_caches()
    translation.activate(settings.LANGUAGE_CODE)


@pytest.fixture(autouse=True)
def disable_venue_geocoding(monkeypatch):
    """No test may reach Nominatim; geocoding tests override this locally."""
    from django.conf import settings

    monkeypatch.setattr(settings, "VENUE_GEOCODING_ENABLED", False)


def _pin_liveticker_flag():
    """Keep the site header off the live-status query in every test.

    With LIVETICKER_V2_ENABLED (the default) each rendered page resolves the
    header's ticker state through a 30 s cache, so exact query counts would
    depend on when a test runs. Tests about the ticker switch the flag on.
    """
    settings.LIVETICKER_V2_ENABLED = False


def pytest_configure(config):
    """Isolate shared caches and register custom markers."""
    _isolate_snapshot_cache()
    _pin_liveticker_flag()
    config.addinivalue_line(
        "markers", "skip_query_check: skip query count validation for this test"
    )
    config.addinivalue_line(
        "markers",
        "query_assertion_exempt(reason): reviewed reason a DB-touching test has no query assertion",
    )
