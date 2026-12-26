from django.test import TestCase

from gamedays.models import Club


class ClubAutocompleteViewTest(TestCase):
    def setUp(self):
        Club.objects.create(name="Adler Nord", slug="adler-nord", display_name="Adler")
        Club.objects.create(name="Biber Süd", slug="biber-sued")
        Club.objects.create(name="dummy", slug="dummy")

    def labels(self, params=None):
        response = self.client.get("/dal/club/", params or {})
        assert response.status_code == 200
        return [entry["text"] for entry in response.json()["results"]]

    # query-assertion-exempt: autocomplete JSON outcome; club search query flatness is covered by the directory service tests
    def test_lists_public_clubs_without_query(self):
        labels = self.labels()
        assert labels == ["Adler Nord", "Biber Süd"]
        assert "dummy" not in labels

    # query-assertion-exempt: autocomplete JSON outcome; club search query flatness is covered by the directory service tests
    def test_search_matches_name_or_display_name(self):
        assert self.labels({"q": "Adler"}) == ["Adler Nord"]
        assert self.labels({"q": "Biber"}) == ["Biber Süd"]
