"""Wiring: the `home` route, the login redirect, the nav entry, and `/`.

`/` keeps its permanent redirect to the gameday list so bookmarks and
`league_manager/tests/test_views.py::TestHomeView` stay valid.
"""

import re

import pytest
from django.conf import settings
from django.urls import reverse

from gamedays.constants import LEAGUE_GAMEDAY_LIST


def test_home_url():
    assert reverse("home") == "/home/"


def test_login_redirects_to_home():
    assert settings.LOGIN_REDIRECT_URL == "home"


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt(
    "pre-existing wiring test; the header redesign only updates its markup assertions"
)
def test_login_lands_on_home(client, django_user_model):
    django_user_model.objects.create_user(
        username="home-login", password="a-long-test-password"
    )

    response = client.post(
        "/login/", {"username": "home-login", "password": "a-long-test-password"}
    )

    assert response.status_code == 302
    assert response.url == "/home/"


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt(
    "pre-existing wiring test; the header redesign only updates its markup assertions"
)
def test_root_still_redirects_permanently_to_the_gameday_list(client):
    response = client.get("/")

    assert response.status_code == 301
    assert response.url == reverse(LEAGUE_GAMEDAY_LIST)


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt(
    "pre-existing wiring test; the header redesign only updates its markup assertions"
)
def test_root_redirect_keeps_the_query_string(client):
    response = client.get("/?search=1")

    assert response.status_code == 301
    assert response.url == f"{reverse(LEAGUE_GAMEDAY_LIST)}?search=1"


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt(
    "pre-existing wiring test; the header redesign only updates its markup assertions"
)
def test_navigation_home_entry_points_at_the_home_page(client):
    response = client.get(reverse(LEAGUE_GAMEDAY_LIST))

    assert 'href="/home/"' in response.content.decode()


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt(
    "pre-existing wiring test; the header redesign only updates its markup assertions"
)
@pytest.mark.parametrize("role", ["anonymous", "non-staff", "staff"])
def test_navigation_spieltage_section(client, django_user_model, role):
    """The panel/sheet section holds the list link and, for non-staff, the designer."""
    if role != "anonymous":
        is_staff = role == "staff"
        django_user_model.objects.create_user(
            username=f"nav-{role}",
            password="a-long-test-password",
            is_staff=is_staff,
        )
        assert client.login(username=f"nav-{role}", password="a-long-test-password")

    html = client.get(reverse(LEAGUE_GAMEDAY_LIST)).content.decode()

    gameday_list_url = reverse(LEAGUE_GAMEDAY_LIST)
    assert 'data-section="spieltage"' in html
    assert re.search(
        rf'<a[^>]*href="{re.escape(gameday_list_url)}"[^>]*>\s*Übersicht\s*</a>',
        html,
        re.S,
    )
    assert ("Spieltag ansehen" in html) == (role == "non-staff")
    assert f'<a class="nav-link" href="{gameday_list_url}">Spieltage</a>' not in html


def test_dead_homeview_is_removed():
    from league_manager import views

    assert not hasattr(views, "homeview")
