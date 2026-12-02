"""Staff plan assignments ahead, including across a season boundary.

The add-assignment page scopes gamedays to the season the visitor came from.
A gameday announced in December for January belongs to the next calendar year,
so the staff choices must not stop at 31 December.
"""

from datetime import date

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from gamedays.tests.setup_factories.factories import GamedayFactory, GameinfoFactory

ADD_URL_NAME = "view-officials-selfservice-add-assignment"


class StaffAddAssignmentAcrossSeasonsTests(TestCase):
    # query-assertion-exempt: page-visibility test; query budgets are covered by the self-service view tests.
    def test_a_gameday_in_the_next_year_is_selectable(self):
        next_year = date(date.today().year + 1, 1, 15)
        gameday = GamedayFactory(date=next_year, name="Neujahrsspieltag")
        GameinfoFactory(gameday=gameday)
        staff = Client()
        staff.force_login(
            get_user_model().objects.create_user(
                username="cross-season-staff", password="pw", is_staff=True
            )
        )

        content = staff.get(reverse(ADD_URL_NAME)).content.decode()

        assert "Neujahrsspieltag" in content
