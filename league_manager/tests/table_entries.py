"""Shared by the tests of the phone tables (``table-entries`` in brand.css).

``CASES`` renders every converted page with ordinary, long and sparse rows, and
once without any row. The dicts carry what the views pass, no database needed.
"""

from collections import namedtuple
from datetime import date
from types import SimpleNamespace

from bs4 import BeautifulSoup
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.backends.signed_cookies import SessionStore
from django.core.paginator import Paginator
from django.template.loader import render_to_string
from django.test import RequestFactory

LONG_NAME = "Maximiliane-Alexandra von Hohenstein-Wittelsbach-Schwarzenberg"
LONG_TEAM = "Spielgemeinschaft Rhein-Neckar Bandits Mannheim-Ludwigshafen"
LONG_WORD = "Donaudampfschifffahrtsgesellschaftskapitaensmuetze" * 2
DAY = date(2026, 5, 9)

Case = namedtuple("Case", "template filled empty")


def render(template: str, context: dict) -> str:
    """The page as an anonymous visitor gets it."""
    request = RequestFactory().get("/table-entries/")
    request.user = AnonymousUser()
    request.session = SessionStore()
    return render_to_string(template, context, request=request)


def soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def _official(pk, name, team, *, games, positions, external=0, licence="F2"):
    counts = zip(("referee", "down_judge", "field_judge", "side_judge"), positions)
    return SimpleNamespace(
        id=pk,
        display_name=name,
        team=SimpleNamespace(description=team),
        license_name=licence,
        total_games=games,
        total_games_with_external=games + external,
        unique_gamedays_count=4,
        external_games_total=external,
        **{f"{position}_count": count for position, count in counts},
    )


_STATISTICS = [
    _official(1, "Alex Berger", "Walldorf", games=15, positions=(15, 0, 0, 0)),
    _official(
        2,
        LONG_NAME,
        LONG_TEAM,
        games=1234.5,
        positions=(320, 310, 305, 299),
        external=5,
    ),
    _official(3, "Kim Lange", "", games=0, positions=(0, 0, 0, 0), licence=None),
]


def _statistics(rows):
    return {
        "season": 2026,
        "officials_list_without_external": rows,
        "officials_list_with_external": rows,
    }


def _duty(pk, name, *, official_id=None, game=("Falken", "Adler"), **flags):
    return {
        "id": pk,
        "gameday_date": DAY,
        "gameday_id": 7,
        "gameday_name": "Final 8, Tag 2",
        "team_official_id": 3,
        "team_name": "Walldorf Wanderers",
        "official_id": official_id,
        "name": name,
        "position": "Down Judge",
        "home": game[0],
        "away": game[1],
        "gameinfo_id": 4711,
        "standing": "Gruppe 1",
        "is_own_row": False,
        "is_own_open_row": False,
        "can_reclaim": False,
    } | flags


def _duties(rows, **extra):
    return {
        "season": 2026,
        "object_list": rows,
        "page_obj": Paginator(rows, 1000).page(1),
        "is_staff": True,
        "moodle_official_id": 1,
        "claim_url_name": "view-officials-selfservice-claim",
        "unassign_url_name": "view-officials-selfservice-unassign",
        "add_assignment_url": "/",
    } | extra


def _licensed(pk, name, team, **extra):
    return {
        "id": pk,
        "name": name,
        "team": team,
        "team_id": 3,
        "license": "F3",
        "wants_to_whistle": True,
        "valid_until": DAY,
        "email": "alex.berger@example.org",
        "courses": [{"label": "F2-Lehrgang 14.03.2026"}],
    } | extra


def _association(rows):
    return {
        "association": "afcv",
        "season": 2026,
        "reveals": True,
        "result": rows,
        "summary": {"valid": 1, "teams": 1, "levels": [], "wants_to_whistle": 1},
    }


def _candidate(pk, first_name, last_name, *errors, licence_year=2026):
    return {
        "external_id": 4700 + pk,
        "id": pk,
        "team": LONG_TEAM,
        "first_name": first_name,
        "last_name": last_name,
        "license_name": "F2",
        "license_year": licence_year,
        "license_years": "2024, 2025",
        "total_season_games": 12,
        "total_games": 1048,
        "validation_errors": dict.fromkeys(errors, True),
    }


def _license_check(rows):
    return {
        "license_requirements": {"course_license": "F1"},
        "license_id": 1,
        "course_date": date(2026, 3, 1),
        "year_before_course_date": date(2025, 3, 1),
        "profile_url": "view-officials-profile-gamelist",
        "officials_list": rows,
    }


CASES = {
    "statistics": Case(
        "officials/statistics.html", _statistics(_STATISTICS), _statistics([])
    ),
    "duties": Case(
        "officials/game_officials_list.html",
        _duties(
            [
                _duty(1, "Alex Berger", official_id=5, is_own_row=True),
                _duty(2, "?", can_reclaim=True, is_own_open_row=True),
                _duty(
                    3,
                    LONG_NAME,
                    official_id=6,
                    can_reclaim=True,
                    game=(LONG_TEAM, LONG_WORD),
                ),
                _duty(4, "Robin Vogel"),
            ]
        ),
        _duties([]),
    ),
    "association": Case(
        "officials/association_list.html",
        _association(
            [
                _licensed(1, "Alex Berger", "Walldorf"),
                _licensed(2, LONG_NAME, LONG_TEAM, email=f"{LONG_WORD}@example.org"),
                _licensed(3, "K****", "", team_id=None, email="", courses=[]),
            ]
        ),
        _association([]),
    ),
    "license check": Case(
        "officials/license_check.html",
        _license_check(
            [
                _candidate(1, "Alex", "Berger"),
                _candidate(
                    2,
                    *LONG_NAME.split(" ", 1),
                    "total_season_games",
                    "total_games",
                    "no_license",
                    licence_year=2020,
                ),
                {"external_id": 4999, "id": None, "team": "Noch nie an einem Kurs"},
            ]
        ),
        _license_check([]),
    ),
}
