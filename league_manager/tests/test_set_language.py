"""``/i18n/setlang/``: a local redirect target and an enabled language cookie.

The two security properties pinned here (CodeQL py/url-redirection and
py/cookie-injection): the redirect can only point at a path on this site, and
the cookie value is always one of ``settings.LANGUAGES``, never request text.

The view is called through ``RequestFactory`` -- it only reads ``GET``/``POST``
and the host, so the test needs no middleware and no database.
"""

from django.conf import settings
from django.test import RequestFactory
from django.urls import reverse

from league_manager.views import set_language

URL = reverse("set_language")


def _get(**params):
    return set_language(RequestFactory().get(URL, params))


def _location(response):
    return response.headers["Location"]


def test_a_relative_next_is_kept():
    response = _get(next="/gamedays/?page=2")

    assert response.status_code == 302
    assert _location(response) == "/gamedays/?page=2"


def test_a_same_host_absolute_next_is_reduced_to_its_path():
    response = _get(next="http://testserver/gamedays/?page=2")

    assert response.status_code == 302
    assert _location(response) == "/gamedays/?page=2"


def test_an_external_next_falls_back_to_the_root():
    response = _get(next="https://evil.example/gamedays/")

    assert response.status_code == 302
    assert _location(response) == "/"


def test_a_protocol_relative_next_falls_back_to_the_root():
    response = _get(next="//evil.example/gamedays/")

    assert response.status_code == 302
    assert _location(response) == "/"


def test_backslashes_cannot_escape_the_site():
    # Chrome reads ``\`` as ``/``: ``/\evil.example`` is ``//evil.example``.
    response = _get(next="/\\evil.example/x")

    assert response.status_code == 302
    assert _location(response) == "/evil.example/x"


def test_a_missing_next_falls_back_to_the_root():
    response = _get()

    assert response.status_code == 302
    assert _location(response) == "/"


def test_the_fragment_is_kept():
    response = _get(next="/gamedays/#table")

    assert _location(response) == "/gamedays/#table"


def test_post_works_like_get():
    response = set_language(
        RequestFactory().post(URL, {"next": "/passcheck/", "language": "en"})
    )

    assert response.status_code == 302
    assert _location(response) == "/passcheck/"
    assert response.cookies[settings.LANGUAGE_COOKIE_NAME].value == "en"


def test_an_enabled_language_sets_the_cookie():
    response = _get(language="de")

    assert response.cookies[settings.LANGUAGE_COOKIE_NAME].value == "de"


def test_an_unknown_language_sets_no_cookie():
    response = _get(language="xx")

    assert settings.LANGUAGE_COOKIE_NAME not in response.cookies


def test_a_crafted_language_value_sets_no_cookie():
    response = _get(language="de\r\nSet-Cookie: injected=1")

    assert settings.LANGUAGE_COOKIE_NAME not in response.cookies
