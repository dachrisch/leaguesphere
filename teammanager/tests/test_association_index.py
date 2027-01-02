"""The public association index at ``/association/`` (#3565)."""

from http import HTTPStatus

from django.core.cache import cache
from django.test import RequestFactory, TestCase
from django.urls import reverse

from gamedays.tests.setup_factories.factories import (
    AssociationFactory,
    ClubFactory,
    LeagueFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from teammanager.association_index import association_index_cards
from teammanager.menu import TeammanagerMenuAssociations


class TestAssociationIndex(TestCase):
    def setUp(self):
        cache.clear()
        pin_request_path_caches()

    def tearDown(self):
        cache.clear()

    def test_anonymous_index_renders_cards_and_hides_ohne(self):
        afvd = AssociationFactory(abbr="AFVD", name="AFVD")
        club = ClubFactory(name="Spatzen", association=afvd)
        LeagueFactory(name="DFFL", association=afvd)
        TeamFactory(
            name="Spatzen U19",
            description="Spatzen U19",
            association=afvd,
            club=club,
        )
        AssociationFactory(abbr="OHNE", name="Ohne Verband")

        with self.assertNumQueries(2):
            response = self.client.get(reverse("association-list"))

        assert response.status_code == HTTPStatus.OK
        self.assertTemplateUsed(response, "association_index.html")
        self.assertContains(response, "AFVD")
        self.assertContains(response, 'href="/association/afvd/"')
        self.assertNotContains(response, "Ohne Verband")
        card = list(association_index_cards())[0]
        assert (card.league_count, card.club_count, card.team_count) == (1, 1, 1)

    def test_card_helper_is_one_flat_query(self):
        for index in range(4):
            AssociationFactory(abbr=f"A{index}", name=f"Verband {index}")
        with self.assertNumQueries(1):
            cards = list(association_index_cards())
        assert len(cards) == 4

    # query-assertion-exempt: page shell budget; card query is pinned above
    def test_menu_entry_points_to_the_index(self):
        items = TeammanagerMenuAssociations().get_menu_items(RequestFactory().get("/"))
        assert items[0]["url"] == reverse("association-list")
        assert str(items[0]["name"]) == "Verbände"
        assert self.client.get("/association/").status_code == HTTPStatus.OK
