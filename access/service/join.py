"""Team join links (R4-8; R74, R40, R66, R70, D45).

- ``create()``: a team's manager or an admin of its league (the role page's
  gate, ``people.manage`` on the team) makes a link for a preset they could
  grant there (R66, ``roles.may_grant``), valid up to 7 days and 30 uses.
- ``use()``: files an ``AccessRequest`` (R4-7) for the team in the user's name,
  for the link's preset or another one the link's creator could grant; the
  request's own rules hold (one open request per right, the ``people`` area
  *on*). A use that files nothing is not counted. The link grants nothing.
- ``revoke()``: ends the link at once.

Each create, use and revoke writes a ``RoleAudit`` row with ``change=link``
and ``source`` ``join_create``/``join_use``/``join_revoke`` (never a grant row).
"""

from datetime import timedelta
from typing import List, Tuple

import segno
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from access import actions as catalogue
from access.models import JoinLink, RoleAudit
from access.models.join_link import DEFAULT_VALID, MAX_USES, MAX_VALID
from access.service import requests, roles
from access.service.roles import RoleError
from access.predicates import current_leagues
from access.service.rollout import modes_for
from core.authz import ON, Actor

JOIN_PRESETS = ("SCOREKEEPER", "TEAM_MANAGER")
HOUR_CHOICES = (24, 48, 72, 168)


def _audit(link: JoinLink, actor_user, source: str, subject=None) -> None:
    """A ``LINK`` row. The joiner is named in ``subject_label`` only: grant
    readers that go by ``subject`` (``seed.seeded_sources``, the R2-5 report)
    must never take a link event for the latest change of a grant."""
    RoleAudit.objects.create(
        actor=actor_user,
        subject=None,
        subject_label=f"user:{subject.pk}" if subject is not None else "",
        preset_or_action=link.preset,
        scope_key=link.scope_key,
        change=RoleAudit.LINK,
        source=source,
    )


# A link makes accounts for people nobody vetted. While any of these areas is
# not *on* for the team's leagues, a legacy check that only asks for a login
# (game scoring, roster reads) would let such an account act at once, before
# any approval (D45: "no right until approved"). So a link works only where
# all of them are on; the go-live switches them together (D33), and a
# per-league rollback of any one switches the links there off again.
GUARDED_AREAS = tuple(a for a in catalogue.LEAGUE_AREAS if a != "team-accounts")


def links_work(actor: Actor, team) -> bool:
    """Is every guarded area *on* in each of the team's current leagues?"""
    leagues = current_leagues(actor, team.pk)
    modes = modes_for(actor)
    return bool(leagues) and all(
        modes.get((f"league:{pk}", area)) == ON
        for pk in leagues
        for area in GUARDED_AREAS
    )


def presets_for(actor: Actor, team) -> List[str]:
    """The join presets ``actor`` could grant on ``team`` (R66)."""
    return [p for p in JOIN_PRESETS if roles.may_grant(actor, None, team, preset=p)]


def create(
    actor: Actor, team, preset: str, hours: int = 48, max_uses: int = MAX_USES
) -> Tuple[JoinLink, str]:
    """A new link for ``team``; returns it and its token (shown once)."""
    if preset not in presets_for(actor, team):
        raise RoleError(roles.NOT_ALLOWED)
    if not links_work(actor, team):
        raise RoleError(
            "Beitrittslinks gibt es erst, wenn alle Bereiche der Liga umgestellt sind."
        )
    # bounded before timedelta(): a huge number would overflow it (a 500)
    max_hours = int(MAX_VALID.total_seconds() // 3600)
    if hours and not 1 <= hours <= max_hours:
        raise RoleError("Ein Beitrittslink gilt höchstens 7 Tage.")
    valid = timedelta(hours=hours) if hours else DEFAULT_VALID
    if not 1 <= max_uses <= MAX_USES:
        raise RoleError(f"Ein Beitrittslink kann 1 bis {MAX_USES}-mal benutzt werden.")
    link = JoinLink(
        team=team,
        created_by=actor.user,
        preset=preset,
        expires_at=timezone.now() + valid,
        max_uses=max_uses,
    )
    token = link.new_token()
    with transaction.atomic():
        link.save()
        _audit(link, actor.user, "join_create")
    return link, token


def active_links(team) -> List[JoinLink]:
    return list(
        JoinLink.objects.filter(team=team).usable().select_related("created_by")
    )


@transaction.atomic
def revoke(actor: Actor, team, pk: int) -> JoinLink:
    """End a link of ``team``. Anyone who manages the team's people may (the
    role page's gate): revoking only takes access away."""
    link = (
        JoinLink.objects.select_for_update()
        .filter(pk=pk, team=team, revoked_at__isnull=True)
        .first()
    )
    if link is None:
        raise RoleError("Diesen Beitrittslink gibt es hier nicht (mehr).")
    link.revoked_at = timezone.now()
    link.save(update_fields=["revoked_at"])
    _audit(link, actor.user, "join_revoke")
    return link


def offered_presets(link: JoinLink) -> List[str]:
    """What a joiner may pick: the presets the link's creator could grant
    (the link's own first). Nothing once the creator is deactivated."""
    if not link.created_by.is_active:
        return []
    found = presets_for(Actor(user=link.created_by), link.team)
    return sorted(found, key=lambda p: p != link.preset)


def use(link: JoinLink, user, preset: str, reason: str = ""):
    """File the joiner's request; count the use. ``RequestError`` if refused."""
    with transaction.atomic():
        locked = (
            JoinLink.objects.select_for_update()
            .select_related("team", "created_by")
            .get(pk=link.pk)
        )
        if not locked.is_usable:
            raise requests.RequestError(
                "Dieser Beitrittslink ist abgelaufen, aufgebraucht oder zurückgezogen."
            )
        if preset not in offered_presets(locked):
            raise requests.RequestError("Diese Rolle bietet der Link nicht an.")
        row = requests.file(
            Actor(user=user),
            requests.target(preset, team=locked.team),
            reason,
        )
        JoinLink.objects.filter(pk=locked.pk).update(uses=F("uses") + 1)
        _audit(locked, user, "join_use", subject=user)
    return row


def qr_svg(url: str) -> str:
    """The link as an inline SVG QR code, made here (no external service)."""
    return segno.make_qr(url, error="m").svg_inline(scale=4, border=2)
