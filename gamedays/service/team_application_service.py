"""Team applications for a gameday (#3251).

A league/season opts in with ``LeagueSeasonConfig.allow_teams_to_apply`` (a
gameday may override it), and each gameday carries the application window
(``application_opens_at``/``application_closes_at``). While the window is open,
a team registered in the gameday's league+season applies once; after the
deadline the organizer reviews the applicants in FIFO order.

Errors mirror the officials signup precedent (``SignupClosedError``): the views
translate them into a message, the service never decides HTTP.
"""

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from gamedays.models import (
    GamedayApplicationLink,
    TeamApplication,
    hash_application_token,
)
from gamedays.service import league_table_hooks
from core.authz import holders_of
from notifications.service import notify, resolve

DISABLED = "disabled"
NOT_CONFIGURED = "not_configured"
SCHEDULED = "scheduled"
OPEN = "open"
CLOSED = "closed"


class TeamApplicationError(Exception):
    """Base for every refusal of the application flow."""


class ApplicationsDisabledError(TeamApplicationError):
    pass


class ApplicationWindowNotConfiguredError(TeamApplicationError):
    pass


class ApplicationWindowClosedError(TeamApplicationError):
    pass


class TeamNotEligibleError(TeamApplicationError):
    pass


class DuplicateApplicationError(TeamApplicationError):
    pass


def enabled(gameday) -> bool:
    """Is the feature on for this gameday?

    The gameday's override wins; otherwise the league/season config decides
    (resolved through the league_table hook -- gamedays imports no league app).
    """
    override = gameday.allow_teams_to_apply_override
    if override is not None:
        return override
    config = league_table_hooks.season_config(gameday.league.name, gameday.season.name)
    return bool(config is not None and config.allow_teams_to_apply)


def window_state(gameday, at=None) -> str:
    """One of DISABLED, NOT_CONFIGURED, SCHEDULED, OPEN, CLOSED for ``at``."""
    if not enabled(gameday):
        return DISABLED
    opens = gameday.application_opens_at
    closes = gameday.application_closes_at
    if opens is None and closes is None:
        return NOT_CONFIGURED
    now = at or timezone.now()
    if opens is not None and now < opens:
        return SCHEDULED
    if closes is not None and now > closes:
        return CLOSED
    return OPEN


def is_open(gameday, at=None) -> bool:
    return window_state(gameday, at) == OPEN


def eligible_team_queryset(gameday):
    """Teams registered in the gameday's league+season (SeasonLeagueTeam)."""
    from gamedays.models import Team

    return (
        Team.objects.filter(
            seasonleagueteam__league=gameday.league,
            seasonleagueteam__season=gameday.season,
        )
        .distinct()
        .select_related("club")
        .order_by("description")
    )


def eligible_teams(gameday):
    return eligible_team_queryset(gameday).values_list("pk", flat=True)


def _check_window(gameday):
    state = window_state(gameday)
    if state == DISABLED:
        raise ApplicationsDisabledError(_("gamedays.applications.disabled"))
    if state == NOT_CONFIGURED:
        raise ApplicationWindowNotConfiguredError(
            _("gamedays.applications.window_not_configured")
        )
    if state != OPEN:
        raise ApplicationWindowClosedError(_("gamedays.applications.window_closed"))


def _application_subject(pk: int) -> str:
    return f"teamapplication:{pk}"


def _active_staff():
    return get_user_model().objects.filter(is_active=True, is_staff=True)


def apply(gameday, team, *, user=None, source=TeamApplication.SOURCE_SIGN_IN):
    """Apply for ``team``; raises a TeamApplicationError subclass on refusal."""
    _check_window(gameday)
    if not eligible_teams(gameday).filter(pk=team.pk).exists():
        raise TeamNotEligibleError(_("gamedays.applications.team_not_registered"))
    with transaction.atomic():
        try:
            with transaction.atomic():
                application = TeamApplication.objects.create(
                    gameday=gameday,
                    team=team,
                    created_by=user,
                    source=source,
                )
        except IntegrityError:
            raise DuplicateApplicationError(_("gamedays.applications.duplicate"))
        notify(
            "gameday.team_application_created",
            users=holders_of("gameday.edit", gameday, legacy=_active_staff),
            params={
                "team": team.description or team.name,
                "gameday": gameday.name,
            },
            url=reverse("league-gameday-applications", kwargs={"pk": gameday.pk}),
            subject=_application_subject(application.pk),
            actor=user,
        )
    return application


def withdraw(gameday, team):
    """Withdraw while the window is open; returns the deleted row count."""
    _check_window(gameday)
    with transaction.atomic():
        pks = list(
            TeamApplication.objects.filter(gameday=gameday, team=team).values_list(
                "pk", flat=True
            )
        )
        deleted, _ = TeamApplication.objects.filter(gameday=gameday, team=team).delete()
        for pk in pks:
            resolve(_application_subject(pk))
    return deleted


def applications(gameday):
    """The applicants in FIFO order (application time, then pk)."""
    return (
        TeamApplication.objects.filter(gameday=gameday)
        .select_related("team")
        .order_by("created_at", "pk")
    )


def applied_team_ids(gameday) -> set:
    return set(
        TeamApplication.objects.filter(gameday=gameday).values_list(
            "team_id", flat=True
        )
    )


# -- shareable application link ------------------------------------------------


def create_or_regenerate_link(gameday, user) -> tuple:
    """(Re)create the link; returns ``(link, token)`` -- the token is only
    available here, the model stores its hash (JoinLink pattern)."""
    link = GamedayApplicationLink.objects.filter(gameday=gameday).first()
    if link is None:
        link = GamedayApplicationLink(gameday=gameday)
    token = link.new_token()
    link.created_by = user
    # The link follows the gameday's window (apply() checks it on every use),
    # so extending application_closes_at must not leave a stale snapshot
    # expiry behind. expires_at stays for an explicit narrower expiry only.
    link.expires_at = None
    link.revoked_at = None
    link.save()
    return link, token


def revoke_link(gameday) -> int:
    return GamedayApplicationLink.objects.filter(
        gameday=gameday, revoked_at__isnull=True
    ).update(revoked_at=timezone.now())


def link_for_token(token):
    """The link this token opens, if it is not revoked/expired (else None)."""
    if not token:
        return None
    link = (
        GamedayApplicationLink.objects.select_related(
            "gameday__league", "gameday__season"
        )
        .filter(token_hash=hash_application_token(token))
        .first()
    )
    if link is None or not link.is_usable:
        return None
    return link
