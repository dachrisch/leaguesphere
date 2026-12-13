"""The designer index hands the SPA the server's login route (issue #3021).

The bundle is static, so it cannot know where the URLconf puts the login page.
A hard-coded path drifts from the server and dead-ends an expired session on a
404; the index template injects ``{% url 'login' %}`` instead.
"""

from http import HTTPStatus

from django.urls import reverse
from django_webtest import WebTest

from gamedays.tests.setup_factories.db_setup import DBSetup


class TestDesignerIndexLoginUrl(WebTest):
    def test_index_exposes_the_server_login_route(self):
        user = DBSetup().create_new_user("designer-login-url", is_staff=True)
        self.app.set_user(user)

        login_url = reverse("login")
        response = self.app.get(reverse("gameday_designer_app:index"))

        assert response.status_code == HTTPStatus.OK
        assert f'window.__LS_LOGIN_URL__ = "{login_url}";' in response.text
        # The vitest fallback (DEFAULT_LOGIN_URL) pins the same route: /login/.
        assert login_url == "/login/"
