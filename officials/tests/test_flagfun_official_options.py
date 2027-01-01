"""The officials hook backing the Flag & Fun referee select (#3134)."""

import pytest
from django.contrib.auth.models import User

from gamedays.tests.setup_factories.factories import TeamFactory
from officials.models import Official
from officials.service.gamedays_hooks import flagfun_official_options


@pytest.mark.django_db
def test_flagfun_official_options_is_deterministic_named_and_one_query(
    django_assert_num_queries,
):
    team = TeamFactory(name="Hook Team", description="Hook Team")
    zoe = Official.objects.create(first_name="Zoe", last_name="Zulu", team=team)
    alice = Official.objects.create(first_name="Alice", last_name="Alpha", team=team)
    user = User.objects.create_user("mike-username")
    fallback = Official.objects.create(
        first_name="", last_name="", team=team, user=user
    )
    unknown = Official.objects.create(first_name="", last_name="", team=team)
    with django_assert_num_queries(1):
        options = flagfun_official_options()
    assert {option["id"]: option["name"] for option in options} == {
        alice.pk: "Alice Alpha",
        fallback.pk: "mike-username",
        zoe.pk: "Zoe Zulu",
        unknown.pk: str(unknown),
    }
    assert options == sorted(
        options, key=lambda option: (option["name"].casefold(), option["id"])
    )
    with django_assert_num_queries(1):
        assert flagfun_official_options() == options


@pytest.mark.django_db
def test_the_accessor_reaches_the_registered_hook(django_assert_num_queries):
    from gamedays.service import officials_hooks

    team = TeamFactory(name="Accessor Team", description="Accessor Team")
    official = Official.objects.create(
        first_name="Accessor", last_name="Ref", team=team
    )
    with django_assert_num_queries(1):
        options = officials_hooks.flagfun_official_options()
    assert options == [{"id": official.pk, "name": "Accessor Ref"}]
