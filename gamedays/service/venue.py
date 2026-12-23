"""Pure venue address helpers (#3245).

One club has one venue address (the place its teams play), separate from the
club's legal address. These helpers format the venue for display, for the
gameday address inheritance and for the Nominatim query without touching the
database or network.
"""

VENUE_ADDRESS_FIELDS = (
    "venue_name",
    "venue_street",
    "venue_postal_code",
    "venue_city",
    "venue_country",
)
VENUE_COORDINATE_FIELDS = (
    "venue_latitude",
    "venue_longitude",
    "venue_geocoded_address",
)
VENUE_MATCH_FIELDS = ("venue_street", "venue_name")


def _text(value) -> str:
    return (value or "").strip()


def venue_has_address(club) -> bool:
    """True when at least one venue address field is filled."""
    return any(_text(getattr(club, field, "")) for field in VENUE_ADDRESS_FIELDS)


def venue_address_lines(club) -> list[str]:
    """The non-empty lines of the venue address, in display order."""
    lines = []
    name = _text(getattr(club, "venue_name", ""))
    if name:
        lines.append(name)
    street = _text(getattr(club, "venue_street", ""))
    if street:
        lines.append(street)
    city_line = " ".join(
        part
        for part in (
            _text(getattr(club, "venue_postal_code", "")),
            _text(getattr(club, "venue_city", "")),
        )
        if part
    )
    if city_line:
        lines.append(city_line)
    country = _text(getattr(club, "venue_country", ""))
    if country:
        lines.append(country)
    return lines


def venue_address_text(club) -> str:
    """The venue address on one line (used for inheritance and APIs)."""
    return ", ".join(venue_address_lines(club))


def venue_geocode_query(club) -> str:
    """The Nominatim query: street (or venue name), postal city, country."""
    street_or_name = _text(getattr(club, "venue_street", "")) or _text(
        getattr(club, "venue_name", "")
    )
    city = " ".join(
        part
        for part in (
            _text(getattr(club, "venue_postal_code", "")),
            _text(getattr(club, "venue_city", "")),
        )
        if part
    )
    country = _text(getattr(club, "venue_country", ""))
    return ", ".join(part for part in (street_or_name, city, country) if part)


def venue_match_terms(club) -> list[str]:
    """The terms the legacy free-text gameday match looks for."""
    return [term for term in (_text(club.venue_street), _text(club.venue_name)) if term]
