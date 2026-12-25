"""Names whose slug is empty or taken (#3391)."""

import pytest
from django.urls import reverse

from gamedays.models import Club, League, Season

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("model", [Club, League, Season])
# query-assertion-exempt: a refused form or a single write, not a page
def test_every_name_gets_a_slug_of_its_own(model):
    slugs = [
        model.objects.create(name=name).slug
        for name in ("Спартак", "東京", "Verein Ä & Söhne", "Verein A Söhne")
    ]
    kind = model._meta.model_name
    assert slugs == [kind, f"{kind}-2", "verein-a-sohne", "verein-a-sohne-2"]


# query-assertion-exempt: a refused form or a single write, not a page
def test_saving_again_keeps_the_slug():
    club = Club.objects.create(name="Verein A")
    club.save()
    assert club.slug == "verein-a"


# query-assertion-exempt: a refused form or a single write, not a page
def test_the_public_venue_map_shows_a_club_without_latin_letters(client):
    club = Club.objects.create(name="Спартак")
    assert client.get(reverse("venue-map-page")).status_code == 200
    assert client.get(reverse("api-venue-map")).status_code == 200
    assert client.get(f"/club/{club.slug}/").status_code == 200
