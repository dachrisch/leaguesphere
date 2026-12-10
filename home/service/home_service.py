"""Assemble the personal home page context.

``build_context`` is the only entry point the view uses. It resolves the
visitor's role and delegates the role-specific cards to an ordered provider
registry (``cards/providers.py``); the presentation shell - greeting, display
name, avatar and the site sections - is added here.

Roles, in precedence order (the provider order):

* ``team``     - the user belongs to a team (profile or team account)
* ``official`` - no team, but the Moodle officials session is present
  (``request.session["moodle_logged_in_user"]``; there is no User-Official
  relation in the schema)
* ``staff``    - ``is_staff`` without a team
* ``guest``    - everyone else

Nothing here is stored per user or per team: "since last gameday" is derived
from data every request.
"""

from django.urls import reverse
from django.utils import timezone

from core.authz import decide
from gamedays.constants import LEAGUE_GAMEDAY_LIST
from gamedays.permissions import user_actor
from gamedays.models import Team, UserProfile

from .cards.providers import designer_url, resolve_provider  # noqa: F401

TEAMMANAGER_URL_NAME = "teammanager"
OFFICIALS_URL_NAME = "view-officials-list-for-all-teams"
HELP_URL_NAME = "help-index"
SEASON_LIST_URL_NAME = "league-season-list"

WEEKDAYS = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")


def _greeting(now) -> str:
    if now.hour < 11:
        return "Guten Morgen"
    if now.hour < 18:
        return "Guten Tag"
    return "Guten Abend"


def _profile_for_user(user):
    if not user.is_authenticated:
        return None
    return (
        UserProfile.objects.filter(user=user)
        .select_related("team")
        .order_by("pk")
        .first()
    )


def _display_name(user, profile):
    for candidate in (
        profile.firstname if profile is not None else None,
        user.first_name,
    ):
        if candidate and candidate.strip():
            return candidate.strip()
    return None


def _initials(user, profile, display_name) -> str:
    first = (profile.firstname if profile is not None else None) or user.first_name
    last = (profile.lastname if profile is not None else None) or user.last_name
    if first and last:
        return f"{first[0]}{last[0]}".upper()
    if display_name:
        return display_name[:2].upper()
    return user.username[:2].upper()


def _avatar(profile, team, user, display_name) -> dict:
    """Prefer the person's avatar, then the team's logo, then initials."""
    if profile is not None and profile.avatar:
        return {"kind": "image", "url": profile.avatar.url, "initials": ""}
    if team is not None and team.logo:
        return {"kind": "team_logo", "url": team.logo.url, "initials": ""}
    return {
        "kind": "initials",
        "url": None,
        "initials": _initials(user, profile, display_name),
    }


def _sections(*, table_url=None, is_staff=False) -> list:
    """Quiet links into the rest of the site - this page is the landing page."""
    sections = [
        {
            "label": "Spieltage",
            "icon": "bi-calendar3",
            "url": reverse(LEAGUE_GAMEDAY_LIST),
        }
    ]
    if table_url is not None:
        sections.append(
            {"label": "Ligen & Tabellen", "icon": "bi-bar-chart", "url": table_url}
        )
    sections.extend(
        [
            {
                "label": "Offizielle",
                "icon": "bi-person-badge",
                "url": reverse(OFFICIALS_URL_NAME),
            },
            {
                "label": "Team",
                "icon": "bi-people",
                "url": reverse(TEAMMANAGER_URL_NAME),
            },
        ]
    )
    if is_staff:
        sections.append(
            {
                "label": "Saisons",
                "icon": "bi-tags",
                "url": reverse(SEASON_LIST_URL_NAME),
            }
        )
    sections.append(
        {"label": "Hilfe", "icon": "bi-question-circle", "url": reverse(HELP_URL_NAME)}
    )
    return sections


def _team_account(user):
    """The team whose name is the username (a shared team account), if any.

    The name match is the legacy check; ``decide()`` compares it with the
    kernel's ``roster.read`` on that team (R2-5, area ``rosters``). R3-9 replaces
    the name match with the team manager grant.
    """
    team = Team.objects.filter(name=user.username).first()
    if team is None:
        return None
    if decide(user_actor(user), "roster.read", team, legacy=lambda: True):
        return team
    return None


def team_for_user(user):
    """The team this user manages, if any.

    ``UserProfile.user`` is a foreign key (several profiles per user are
    possible), so the lowest pk wins; the ``Team.name == username`` team-account
    convention used by ``PermissionHelper`` is the fallback.
    """
    if not user.is_authenticated:
        return None

    profile = _profile_for_user(user)
    if profile is not None and profile.team_id is not None:
        return profile.team
    return _team_account(user)


def build_context(user, *, official_id=None, today=None, now=None) -> dict:
    today = today or timezone.localdate()
    now = now or timezone.localtime()

    profile = _profile_for_user(user)
    team = None
    if profile is not None and profile.team_id is not None:
        team = profile.team
    elif user.is_authenticated:
        team = _team_account(user)

    provider = resolve_provider(user=user, team=team, official_id=official_id)
    context = provider.build(user=user, team=team, official_id=official_id, today=today)
    role = provider.role

    table_url = context.pop("table_url", None)

    display_name = _display_name(user, profile)
    greeting = _greeting(now)
    context.update(
        role=role,
        today=today,
        greeting=greeting,
        display_name=display_name,
        heading=f"{greeting}, {display_name}" if display_name else greeting,
        date_text=f"{WEEKDAYS[today.weekday()]}, {today.strftime('%d.%m.%Y')}",
        avatar=_avatar(profile, team, user, display_name),
        sections=_sections(table_url=table_url, is_staff=user.is_staff),
    )
    return context
