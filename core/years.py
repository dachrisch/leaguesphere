"""Which numbers are a plausible season year in a URL or a query parameter.

A year outside this window reaches ``datetime``/SQL as an impossible date
(``0-10-01``, ``99999-01-01``) and answers with a 500, so it is refused where
it enters.
"""

from django.urls import register_converter

MIN_YEAR = 1900
MAX_YEAR = 2099


def parse_year(raw) -> int | None:
    """The year ``raw`` denotes, or ``None`` when it is not a plausible one."""
    try:
        year = int(raw)
    except (TypeError, ValueError):
        return None
    return year if MIN_YEAR <= year <= MAX_YEAR else None


class YearConverter:
    """``<year:season>``: a plausible year, anything else does not match (404)."""

    regex = "(?:19|20)[0-9]{2}"

    def to_python(self, value):
        return int(value)

    def to_url(self, value):
        return str(value)


# Once, here: Django refuses a second registration of the same name.
register_converter(YearConverter, "year")
