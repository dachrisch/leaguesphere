from types import SimpleNamespace

import pytest
from django.test import SimpleTestCase

from core.authz import ANONYMOUS, Actor


class TestActor(SimpleTestCase):
    def test_anonymous(self):
        assert ANONYMOUS.is_anonymous
        assert not ANONYMOUS.is_user
        assert ANONYMOUS.user_id is None

    def test_anonymous_django_user_is_not_a_user(self):
        user = SimpleNamespace(is_authenticated=False, pk=None)
        actor = Actor(user=user)
        assert actor.is_anonymous
        assert actor.user_id is None

    def test_signed_in_user(self):
        actor = Actor(user=SimpleNamespace(is_authenticated=True, pk=5))
        assert actor.is_user and not actor.is_anonymous
        assert actor.user_id == 5

    def test_moodle_only_official_is_not_anonymous(self):
        actor = Actor(official_id=12)
        assert not actor.is_anonymous
        assert not actor.is_user
        assert actor.user_id is None

    def test_cache_is_per_actor_and_ignored_in_equality(self):
        a, b = Actor(official_id=1), Actor(official_id=1)
        a.cache["grants"] = [1]
        assert b.cache == {}
        assert a == b

    def test_the_shared_anonymous_actor_never_keeps_a_cache(self):
        ANONYMOUS.cache["grants"] = ["leak"]
        assert "grants" not in ANONYMOUS.cache
        assert Actor().cache == {}

    def test_the_cache_idiom_works_on_both_kinds_of_cache(self):
        def cached(actor, key, value):
            held = actor.cache.get(key)
            if held is None:
                held = value
                actor.cache[key] = held
            return held

        for actor in (Actor(), ANONYMOUS):
            assert cached(actor, "grants", ("a",)) == ("a",)
        assert Actor().cache.get("grants") is None
        real = Actor()
        cached(real, "grants", ("a",))
        assert cached(real, "grants", ("b",)) == ("a",)  # a real cache keeps it
        assert cached(ANONYMOUS, "grants", ("b",)) == ("b",)  # the shared one does not

    def test_reading_the_shared_anonymous_cache_after_a_write_is_a_miss(self):
        ANONYMOUS.cache["rollout"] = {"x": 1}
        assert ANONYMOUS.cache.get("rollout") is None
        with pytest.raises(KeyError):
            ANONYMOUS.cache["rollout"]
