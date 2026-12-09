import asyncio

import pytest
from asgiref.sync import sync_to_async
from django.test import SimpleTestCase

from core.authz import (
    ANONYMOUS,
    Actor,
    active_league,
    authz_scope,
    current_actor,
)


class TestAuthzContext(SimpleTestCase):
    def test_defaults_are_anonymous_and_no_league(self):
        assert current_actor() is ANONYMOUS
        assert active_league() is None

    def test_scope_sets_and_resets(self):
        actor = Actor(official_id=7)
        with authz_scope(actor, 3):
            assert current_actor() is actor
            assert active_league() == 3
        assert current_actor() is ANONYMOUS
        assert active_league() is None

    def test_nesting_restores_previous_value(self):
        outer, inner = Actor(official_id=1), Actor(official_id=2)
        with authz_scope(outer, 1):
            with authz_scope(inner, 2):
                assert current_actor() is inner
                assert active_league() == 2
            assert current_actor() is outer
            assert active_league() == 1

    def test_exception_inside_scope_resets(self):
        with pytest.raises(RuntimeError):
            with authz_scope(Actor(official_id=1), 5):
                raise RuntimeError("boom")
        assert current_actor() is ANONYMOUS
        assert active_league() is None

    def test_sync_to_async_sees_context(self):
        actor = Actor(official_id=9)

        async def run():
            with authz_scope(actor, 4):
                return await sync_to_async(lambda: (current_actor(), active_league()))()

        assert asyncio.run(run()) == (actor, 4)

    def test_reused_thread_does_not_see_stale_value(self):
        from concurrent.futures import ThreadPoolExecutor

        def first():
            with authz_scope(Actor(official_id=1), 1):
                return current_actor().official_id

        def second():
            return current_actor(), active_league()

        with ThreadPoolExecutor(max_workers=1) as pool:  # one thread, reused
            assert pool.submit(first).result() == 1
            assert pool.submit(second).result() == (ANONYMOUS, None)
        assert current_actor() is ANONYMOUS

    def test_a_nested_scope_without_a_league_clears_the_league(self):
        with authz_scope(Actor(official_id=1), 5):
            with authz_scope(Actor(official_id=2)):
                assert active_league() is None
            assert active_league() == 5
