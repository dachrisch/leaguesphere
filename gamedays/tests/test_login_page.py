"""The login page's primary call to action."""

from django.test import TestCase
from django.urls import reverse

from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


class LoginPageTests(TestCase):
    def test_submit_is_a_full_width_primary_button(self):
        pin_request_path_caches()
        with self.assertNumQueries(2):
            response = self.client.get(reverse("login"))

        self.assertContains(
            response, '<button class="btn btn-primary w-100" type="submit">'
        )
        self.assertNotContains(response, "btn-outline-info")
