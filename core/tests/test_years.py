import pytest
from django.urls import Resolver404, resolve, reverse

from core.years import parse_year


@pytest.mark.parametrize("raw", [None, "", "abc", "0", "1899", "2100", "9" * 20])
def test_implausible_years_are_refused(raw):
    assert parse_year(raw) is None


@pytest.mark.parametrize("raw", ["1900", 2026, "2099"])
def test_plausible_years_are_read(raw):
    assert parse_year(raw) == int(raw)


@pytest.mark.parametrize(
    "path",
    [
        "/officials/statistics/99999/",
        "/officials/einsaetze/99999/",
        "/officials/team/1/list/1/",
        "/officials/team/1/gamelist/99999/",
        "/officials/profile/1/gamelist/99999/",
        "/matchreport/99999/",
        "/matchreport/download/1/",
    ],
)
def test_pages_of_an_impossible_year_do_not_exist(path):
    with pytest.raises(Resolver404):
        resolve(path)


def test_a_year_page_resolves_and_reverses():
    match = resolve("/officials/statistics/2026/")
    assert match.kwargs == {"season": 2026}
    assert reverse(match.url_name, kwargs=match.kwargs) == "/officials/statistics/2026/"
