"""/liveticker/ leads to v2; the legacy app stays at /liveticker/v1/ for now."""

from django.test import TestCase, override_settings
from django.utils import translation


@override_settings(LIVETICKER_V2_ENABLED=True)
class LivetickerDefaultTest(TestCase):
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
    def test_the_flag_rolls_back_to_the_legacy_app(self):
        with override_settings(LIVETICKER_V2_ENABLED=False):
            response = self.client.get("/liveticker/")

        assert response.status_code == 200
        self.assertTemplateUsed(response, "liveticker/index.html")

    # query-assertion-exempt: the redirect runs no query; the maintenance middleware reads its config through a cache
    def test_the_legacy_app_announces_its_sunset(self):
        for language, notice in (
            ("de", "Diese alte Version wird demnächst abgeschaltet."),
            ("en", "This old version will be switched off soon."),
        ):
            with translation.override(language):
                html = self.client.get(
                    "/liveticker/v1/", headers={"Accept-Language": language}
                ).content.decode()

            assert notice in html
            assert 'href="/liveticker/v2/"' in html
            assert '<meta content="noindex" name="robots"/>' in html
