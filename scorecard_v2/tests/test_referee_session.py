"""The field app admits a referee signed in through Moodle (RBAC R3-4, D16)."""

from django.test import Client, TestCase
from django.urls import reverse

from officials.constants import MOODLE_LOGGED_IN_USER


class TestRefereeSession(TestCase):
    # query-assertion-exempt: a full page request through the middleware, whose session and guard reads differ by database
    def test_a_moodle_only_referee_gets_the_app(self):
        client = Client()
        session = client.session
        session[MOODLE_LOGGED_IN_USER] = 42
        session.save()
        response = client.get(reverse("scorecard-v2-home"))
        assert response.status_code == 200
        assert 'id="scorecard-v2-app"' in response.content.decode()

    # query-assertion-exempt: a full page request through the middleware, whose session and guard reads differ by database
    def test_without_user_or_official_it_is_the_login(self):
        response = Client().get(reverse("scorecard-v2-home"))
        assert response.status_code == 302
        assert response["Location"].startswith(reverse("login"))
