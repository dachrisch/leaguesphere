"""The designer index hands the SPA the server's login route (issue #3021).

The bundle is static, so it cannot know where the URLconf puts the login page.
A hard-coded path drifts from the server and dead-ends an expired session on a
404; the index template renders ``{% url 'login' %}`` into
``window.__LS_LOGIN_URL__`` instead, and ``readLoginUrl()`` in ``ls-client``
reads it back.
"""

import json
import re
from http import HTTPStatus

from django.urls import reverse
from django_webtest import WebTest

from gamedays.tests.setup_factories.db_setup import DBSetup

LOGIN_URL_ASSIGNMENT = re.compile(r'window\.__LS_LOGIN_URL__ = (".*?");')


class TestDesignerIndexLoginUrl(WebTest):
    def test_index_exposes_the_server_login_route(self):
        user = DBSetup().create_new_user("designer-login-url", is_staff=True)
        self.app.set_user(user)

        login_url = reverse("login")
        response = self.app.get(reverse("gameday_designer_app:index"))

        assert response.status_code == HTTPStatus.OK
        match = LOGIN_URL_ASSIGNMENT.search(response.text)
        assert match, "the index must hand the SPA its login route"
        # Decode the literal instead of matching the escaped spelling, so the
        # assertion survives a change of escaping filter.
        assert json.loads(match.group(1)) == login_url
        # The vitest fallback (DEFAULT_LOGIN_URL in ls-client) pins the same
        # route, and so does the compatibility redirect for the old path.
        assert login_url == "/login/"
