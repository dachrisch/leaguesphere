from django.test import TestCase

from core.serializer_utils import Obfuscator


def test_staff_sees_the_full_value():
    assert Obfuscator.reveal_unless_obfuscated(True, "Anna", "", "Muster") == (
        "Anna Muster"
    )


def test_others_see_the_obfuscated_value():
    assert Obfuscator.reveal_unless_obfuscated(
        False, "Anna", "Muster"
    ) == Obfuscator.obfuscate("Anna", "Muster")


class TestRevealsOfficialNames(TestCase):
    """``reveals_official_names`` routes through ``decide()`` (R3-7)."""

    def test_anonymous_is_masked_without_a_lookup(self):
        from core.authz import Actor
        from core.serializer_utils import reveals_official_names

        with self.assertNumQueries(0):
            assert reveals_official_names(Actor(), None, legacy=lambda: True) is False

    def test_off_answers_with_the_legacy_rule(self):
        from django.contrib.auth.models import User

        from core.authz import Actor
        from core.serializer_utils import reveals_official_names

        user = User.objects.create_user("reveal-legacy")
        with self.assertNumQueries(1):  # the rollout rows
            assert reveals_official_names(Actor(user=user), legacy=lambda: True)
