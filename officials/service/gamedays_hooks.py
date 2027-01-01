"""officials implementations of gamedays hooks (Phase 1, #2537)."""

from __future__ import annotations

from core.serializer_utils import reveals_official_names
from gamedays.permissions import authz_actor
from gamedays.service import registry, detail_context
from officials.service.game_official_licenses import resolve_current_licenses
from officials.service.signup_service import OfficialSignupService
from officials.urls import OFFICIALS_PROFILE_LICENSE, OFFICIALS_SIGN_UP_LIST
from core.url_service import UrlService


def current_licenses(official_ids):
    return resolve_current_licenses(official_ids)


def sync_team_rename(team):
    """Write a renamed team's new description to its linked officials."""
    from officials.models import Official
    from officials.service.moodle.team_writeback import sync_team_to_moodle

    results = []
    officials = Official.objects.filter(team=team).select_related("team").order_by("pk")
    for official in officials:
        outcome = sync_team_to_moodle(official)
        results.append(
            {
                "official_id": official.pk,
                "name": f"{official.first_name} {official.last_name}".strip(),
                "external_id": bool(official.external_id),
                "status": outcome.status,
                "error": outcome.error,
            }
        )
    return results


def flagfun_official_options():
    """Deterministic ``{"id", "name"}`` options for Flag & Fun referees."""
    from officials.models import Official

    options = []
    officials = Official.objects.select_related("user", "team", "association").order_by(
        "pk"
    )
    for official in officials:
        name = f"{official.first_name} {official.last_name}".strip()
        if not name:
            user = official.user
            name = (getattr(user, "username", "") or "").strip()
        if not name:
            name = str(official)
        options.append({"id": official.pk, "name": name})
    options.sort(key=lambda option: (option["name"].casefold(), option["id"]))
    return options


def _legacy_show_names(draft) -> bool:
    """Today's rule: staff, or a team account of a team in the table."""
    user = draft.request.user
    if user.is_staff:
        return True
    if not user.username:
        return False
    try:
        # Use the raw table: the original view ran this membership check
        # before TableContextBuilder.build() converted the DataFrame.
        return user.username in draft.raw_qualify_table
    except TypeError:
        return False


def detail_contributor(draft):
    # The signed-up officials of the gameday (R3-7): unmasked for its league's
    # admin, the team managers of every team with a game on it (D37), the
    # referees signed up for it (X9) and the coordinator.
    show_official_names = reveals_official_names(
        authz_actor(draft.request),
        draft.gameday,
        legacy=lambda: _legacy_show_names(draft),
    )

    draft.officials = OfficialSignupService.get_signed_up_officials(
        draft.gameday.pk, show_official_names
    )
    draft.url_pattern_official = OFFICIALS_PROFILE_LICENSE
    draft.url_pattern_official_signup = UrlService.build_absolute_url(
        OFFICIALS_SIGN_UP_LIST
    )
    if draft.allow_officials_to_register is False:
        draft.officials = []
        draft.url_pattern_official = ""
        draft.url_pattern_official_signup = ""


def register():
    detail_context.register_contributor("officials", 20, detail_contributor)
    registry.register("detail_signups", detail_contributor, "officials")
    registry.register("current_licenses", current_licenses, "officials")
    registry.register("sync_team_rename", sync_team_rename, "officials")
    registry.register("flagfun_official_options", flagfun_official_options, "officials")
