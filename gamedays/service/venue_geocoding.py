"""Nominatim (OpenStreetMap) geocoding of club venues (#3245).

Respects the Nominatim usage policy: an identifying User-Agent, at most one
request per second (serialized through the Django cache across workers), one
lookup per changed address, no bulk geocoding. Failures are logged and leave
the coordinates blank; the venue map's coverage list surfaces them.
"""

import logging
import time
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings
from django.core.cache import cache

from gamedays.service.venue import venue_geocode_query

logger = logging.getLogger(__name__)

RATE_LIMIT_CACHE_KEY = "venue_geocoding:last_request"
RATE_LIMIT_LOCK_KEY = "venue_geocoding:lock"
LOCK_TIMEOUT_SECONDS = 5
LOCK_WAIT_SECONDS = 0.05
LOCK_DEADLINE_SECONDS = 5.0
RATE_LIMIT_MEMORY_SECONDS = 60
COORDINATE_PLACES = Decimal("0.000001")


def _min_interval() -> float:
    return float(getattr(settings, "VENUE_GEOCODING_MIN_INTERVAL_SECONDS", 1.0))


def _acquire_rate_slot() -> bool:
    """Wait for the per-second slot; False when another worker holds the lock."""
    deadline = time.monotonic() + LOCK_DEADLINE_SECONDS
    while not cache.add(RATE_LIMIT_LOCK_KEY, "1", timeout=LOCK_TIMEOUT_SECONDS):
        if time.monotonic() >= deadline:
            return False
        time.sleep(LOCK_WAIT_SECONDS)
    try:
        last = cache.get(RATE_LIMIT_CACHE_KEY)
        now = time.monotonic()
        if last is not None:
            wait = _min_interval() - (now - last)
            if wait > 0:
                time.sleep(wait)
        cache.set(
            RATE_LIMIT_CACHE_KEY, time.monotonic(), timeout=RATE_LIMIT_MEMORY_SECONDS
        )
        return True
    finally:
        cache.delete(RATE_LIMIT_LOCK_KEY)


def _parse_coordinates(payload):
    """Return ``(lat, lon)`` from the Nominatim JSON response, or ``None``."""
    if not isinstance(payload, list) or not payload:
        return None
    first = payload[0]
    if not isinstance(first, dict):
        return None
    try:
        latitude = Decimal(str(first["lat"]))
        longitude = Decimal(str(first["lon"]))
    except (KeyError, TypeError, InvalidOperation, ValueError):
        return None
    if not (Decimal("-90") <= latitude <= Decimal("90")):
        return None
    if not (Decimal("-180") <= longitude <= Decimal("180")):
        return None
    return (
        latitude.quantize(COORDINATE_PLACES),
        longitude.quantize(COORDINATE_PLACES),
    )


def geocode_address(query: str):
    """Geocode one address through Nominatim; ``None`` on failure or disabled."""
    if not getattr(settings, "VENUE_GEOCODING_ENABLED", True):
        return None
    if not query:
        return None
    if not _acquire_rate_slot():
        logger.warning("venue geocoding skipped: rate limiter busy")
        return None
    headers = {
        "User-Agent": getattr(
            settings,
            "VENUE_GEOCODING_USER_AGENT",
            "LeagueSphere venue geocoder (+https://leaguesphere.app)",
        )
    }
    params = {"q": query, "format": "jsonv2", "limit": 1}
    timeout = float(getattr(settings, "VENUE_GEOCODING_TIMEOUT_SECONDS", 5))
    try:
        response = requests.get(
            getattr(
                settings,
                "VENUE_GEOCODING_URL",
                "https://nominatim.openstreetmap.org/search",
            ),
            params=params,
            headers=headers,
            timeout=timeout,
        )
        if response.status_code != 200:
            logger.warning("venue geocoding failed with HTTP %s", response.status_code)
            return None
        payload = response.json()
    except (requests.RequestException, ValueError) as error:
        logger.warning("venue geocoding failed: %s", error)
        return None
    return _parse_coordinates(payload)


def sync_club_venue(club) -> bool:
    """Geocode ``club``'s venue on save when needed; return whether it changed.

    Skips when geocoding is disabled, the manual override is on, the address
    is unchanged since the last lookup, or coordinates were supplied manually.
    A failed lookup clears stale auto-coordinates and records the attempted
    address so the next unrelated save does not call Nominatim again.
    """
    if not getattr(settings, "VENUE_GEOCODING_ENABLED", True):
        return False
    if getattr(club, "venue_coordinate_override", False):
        return False
    query = venue_geocode_query(club)
    coordinates_present = (
        club.venue_latitude is not None and club.venue_longitude is not None
    )
    if not query:
        if not club.venue_geocoded_address:
            return False
        club.venue_latitude = None
        club.venue_longitude = None
        club.venue_geocoded_address = ""
        return True
    if coordinates_present and not club.venue_geocoded_address:
        return False
    if club.venue_geocoded_address == query:
        return False
    before = (
        club.venue_latitude,
        club.venue_longitude,
        club.venue_geocoded_address,
    )
    coordinates = geocode_address(query)
    if coordinates is None:
        club.venue_latitude = None
        club.venue_longitude = None
    else:
        club.venue_latitude, club.venue_longitude = coordinates
    club.venue_geocoded_address = query
    after = (
        club.venue_latitude,
        club.venue_longitude,
        club.venue_geocoded_address,
    )
    return before != after
