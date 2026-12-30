"""Assemble the personal home page context.

``build_context`` is the only entry point the view uses. It resolves the
visitor's role and delegates the role-specific cards to an ordered provider
registry (``cards/providers.py``); the presentation shell - greeting, display
name, avatar and the site sections - is added here.

Roles, in precedence order (the provider order):

* ``team``     - the user belongs to a team (profile or team account)
* ``club``     - no team, but the user manages a club (``club.manage`` grant)
* ``official`` - no team or club, but the Moodle officials session is present
  (``request.session["moodle_logged_in_user"]``; there is no User-Official
  relation in the schema)
* ``staff``    - oversees leagues without a team (``league.overview``,
  R3-9; ``is_staff`` while the platform ``misc`` switch is off)
* ``guest``    - everyone else

Nothing here is stored per user or per team: "since last gameday" is derived
from data every request.
"""

from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from core.authz import ON, decide, mode_for, scopes_for
from gamedays.constants import LEAGUE_GAMEDAY_LIST
from gamedays.permissions import user_actor
from gamedays.models import Team, UserProfile

from .cards.providers import (  # noqa: F401
    OVERVIEW,
    designer_url,
    league_overview,
    resolve_provider,
)

TEAMMANAGER_URL_NAME = "teammanager"
OFFICIALS_URL_NAME = "view-officials-list-for-all-teams"
HELP_URL_NAME = "help-index"
SEASON_LIST_URL_NAME = "league-season-list"

WEEKDAYS = (
    gettext_lazy("home.shell.weekday_mo"),
    gettext_lazy("home.shell.weekday_di"),
    gettext_lazy("home.shell.weekday_mi"),
    gettext_lazy("home.shell.weekday_do"),
    gettext_lazy("home.shell.weekday_fr"),
    gettext_lazy("home.shell.weekday_sa"),
    gettext_lazy("home.shell.weekday_so"),
)


def _greeting(now) -> str:
    if now.hour < 11:
        return _("home.shell.greeting_morning")
    if now.hour < 18:
        return _("home.shell.greeting_day")
    return _("home.shell.greeting_evening")


def _profile_for_user(user):
    if not user.is_authenticated:
        return None
    return (
        UserProfile.objects.filter(user=user)
        .select_related("team__club")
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


def _sections(*, table_url=None, oversees=False) -> list:
    """Quiet links into the rest of the site - this page is the landing page."""
    sections = [
        {
            "label": _("home.nav.gamedays"),
            "icon": "bi-calendar3",
            "url": reverse(LEAGUE_GAMEDAY_LIST),
        }
    ]
    if table_url is not None:
        sections.append(
            {
                "label": _("home.nav.leagues_tables"),
                "icon": "bi-bar-chart",
                "url": table_url,
            }
        )
    sections.extend(
        [
            {
                "label": _("home.nav.officials"),
                "icon": "bi-person-badge",
                "url": reverse(OFFICIALS_URL_NAME),
            },
            {
                "label": _("home.nav.team"),
                "icon": "bi-people",
                "url": reverse(TEAMMANAGER_URL_NAME),
            },
        ]
    )
    if oversees:
        sections.append(
            {
                "label": _("home.nav.seasons"),
                "icon": "bi-tags",
                "url": reverse(SEASON_LIST_URL_NAME),
            }
        )
    sections.append(
        {
            "label": _("home.nav.help"),
            "icon": "bi-question-circle",
            "url": reverse(HELP_URL_NAME),
        }
    )
    return sections


def _team_account(user):
    """The team whose name is the username (a shared team account), if any.

    The name match is the legacy check; ``decide()`` compares it with the
    kernel's ``roster.read`` on that team (R2-5, area ``rosters``). R3-9 replaces
    the name match with the team manager grant.
    """
    from gamedays.service.team_name_history import find_team_by_short_name

    team = find_team_by_short_name(user.username)
    if team is None:
        return None
    if decide(user_actor(user), "roster.read", team, legacy=lambda: True):
        return team
    return None


def _grant_team(actor):
    """The team of the actor's team manager grant (``roster.edit`` held for a
    team), the lowest id when there are several."""
    team_ids = scopes_for(actor, "roster.edit").team_ids
    if not team_ids:
        return None
    return Team.objects.select_related("club").filter(pk=min(team_ids)).first()


def _team_of(user, profile):
    """The team the signed-in ``user`` manages (``profile``: their first).

    With the platform ``misc`` switch *on* (R3-9): the team of their team
    manager grant; else the profile team, kept read-only until R7 (D41); the
    ``Team.name == username`` fallback is gone. *Off* and *shadow*: today's
    rule, the profile team, then the team account (whose name match R2-5
    compares with the kernel).
    """
    actor = user_actor(user)
    profile_team = (
        profile.team if profile is not None and profile.team_id is not None else None
    )
    if mode_for(actor, OVERVIEW) == ON:
        return _grant_team(actor) or profile_team
    if profile_team is not None:
        return profile_team
    return _team_account(user)


def team_for_user(user):
    """The team this user manages, if any (see ``_team_of``).

    ``UserProfile.user`` is a foreign key (several profiles per user are
    possible), so the lowest pk wins.
    """
    if not user.is_authenticated:
        return None
    return _team_of(user, _profile_for_user(user))


def build_context(user, *, official_id=None, today=None, now=None) -> dict:
    today = today or timezone.localdate()
    now = now or timezone.localtime()

    profile = _profile_for_user(user)
    team = _team_of(user, profile) if user.is_authenticated else None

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
        heading=(
            _("home.shell.heading") % {"greeting": greeting, "name": display_name}
            if display_name
            else greeting
        ),
        date_text=_("home.shell.date")
        % {
            "weekday": WEEKDAYS[today.weekday()],
            "date": today.strftime("%d.%m.%Y"),
        },
        avatar=_avatar(profile, team, user, display_name),
        sections=_sections(table_url=table_url, oversees=league_overview(user).allowed),
    )
    return context
