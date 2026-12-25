"""The team autocomplete finds a team under every name it goes by (#3423)."""

import pytest
from django.core.cache import cache

from gamedays.models import Team
from gamedays.tests.setup_factories.factories import TeamFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


@pytest.fixture
def teams(db):
    cache.clear()  # the view is cached for a day
    team = TeamFactory(name="Phoenix United", description="The rising bird team")
    Team.objects.filter(pk=team.pk).update(display_name="Firebirds")
    TeamFactory(name="Other", description="Somebody else")
    TeamFactory(name="Phoenix slot", description="Slot", location="dummy")
    yield
    cache.clear()


@pytest.mark.parametrize("term", ["rising", "phoenix", "firebirds"])
def test_a_team_is_found_by_each_of_its_names(
    client, teams, term, django_assert_num_queries
):
    pin_request_path_caches()
    with django_assert_num_queries(2):
        response = client.get("/dal/team/", {"q": term})

    assert [row["text"] for row in response.json()["results"]] == [
        "The rising bird team"
    ]
