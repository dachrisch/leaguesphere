"""/liveticker/ and the retired /liveticker/v1/ address lead to v2."""

from django.test import TestCase


class LivetickerRetiredV1Test(TestCase):
    # query-assertion-exempt: the redirect runs no query; the maintenance middleware reads its config through a cache
    def test_the_bare_url_redirects_temporarily_to_v2(self):
        response = self.client.get("/liveticker/")

        assert response.status_code == 302
        assert response["Location"] == "/liveticker/v2/"

    # query-assertion-exempt: the redirect runs no query; the maintenance middleware reads its config through a cache
    def test_the_redirect_keeps_the_query_of_an_old_link(self):
        response = self.client.get("/liveticker/?league=dffl&gameday=7")

        assert response["Location"] == "/liveticker/v2/?league=dffl&gameday=7"

    # query-assertion-exempt: the redirect runs no query; the maintenance middleware reads its config through a cache
    def test_the_retired_v1_url_also_redirects_to_v2(self):
        response = self.client.get("/liveticker/v1/?gameday=7")

        assert response.status_code == 302
        assert response["Location"] == "/liveticker/v2/?gameday=7"
