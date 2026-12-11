"""Invitations: one-time links to a role (R4-2; R7, R40, R66, D20).

- ``create()`` / ``regenerate()`` return the link's token once; only its hash
  is stored. Inviting needs what granting needs (R66, asked in advance like
  the role pages do); regenerating makes the regenerating admin the inviter,
  so the rule is checked against them, and the old link stops working.
- ``accept()`` turns an open invitation into a grant through
  ``Grant.objects.grant(..., by=<inviter>)``, so R66 is checked again on
  accept: the inviter may have lost rights meanwhile. The acceptor is never
  the inviter, and an account with an e-mail address must have the invited one.
  It runs in one transaction with the invitation row locked: used once.
  The pages' two extra rules hold here too (``access.service.roles``): a
  shared account never gets ``people.manage`` (D42), and a team must still be
  in the inviter's league's current season.
- Accounts: a new account is created with the invitee's own password (the
  accept view); an existing account is used only once its owner is logged in.
  Nothing here sets or resets a password.
"""

from typing import List, Tuple

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from access.models import Grant, Invitation
from access.policy import DelegationError
from access.service import roles
from access.service.roles import RoleError
from core.authz import Actor


def _check_may_invite(actor: Actor, league, team, kind: dict) -> None:
    if not roles.may_grant(actor, league, team, **kind):
        raise RoleError("Nicht erlaubt: diese Rolle kannst du hier nicht vergeben.")


def pending_in(scope) -> List[Invitation]:
    """Open and expired (not accepted, not withdrawn) invitations of ``scope``."""
    league, team = roles.scope_of(scope)
    return list(
        Invitation.objects.filter(
            league=league,
            team=team,
            accepted_at__isnull=True,
            withdrawn_at__isnull=True,
        ).select_related("created_by")
    )


def create(actor: Actor, scope, email: str, key: str) -> Tuple[Invitation, str]:
    """Invite ``email`` to ``key`` in ``scope``; returns the row and its token."""
    league, team = roles.scope_of(scope)
    email = (email or "").strip()
    try:
        validate_email(email)
    except ValidationError:
        raise RoleError("Bitte eine gültige E-Mail-Adresse angeben.")
    kind = roles.kind_of(key)
    _check_may_invite(actor, league, team, kind)
    if (
        Invitation.objects.pending()
        .filter(email__iexact=email, league=league, team=team, **kind)
        .exists()
    ):
        raise RoleError(
            "Für diese Adresse gibt es schon eine offene Einladung: "
            "erzeuge dort einen neuen Link."
        )
    row = Invitation(
        email=email, league=league, team=team, created_by=actor.user, **kind
    )
    token = row.new_token()
    row.save()
    return row, token


def _own(scope, pk) -> Invitation:
    """The unused invitation ``pk`` of ``scope``, locked (call in a transaction),
    so a regenerate or withdraw cannot race an accept."""
    league, team = roles.scope_of(scope)
    row = (
        Invitation.objects.select_for_update()
        .filter(
            pk=pk,
            league=league,
            team=team,
            accepted_at__isnull=True,
            withdrawn_at__isnull=True,
        )
        .select_related("league", "team")
        .first()
    )
    if row is None:
        raise RoleError("Diese Einladung gibt es hier nicht (mehr).")
    return row


@transaction.atomic
def regenerate(actor: Actor, scope, pk: int) -> Tuple[Invitation, str]:
    """A new link (and 14 days) for an unused invitation; the old link dies."""
    row = _own(scope, pk)
    _check_may_invite(
        actor, row.league, row.team, {"preset": row.preset, "action": row.action}
    )
    token = row.new_token()
    row.created_by = actor.user
    row.save(update_fields=["token_hash", "expires_at", "created_by"])
    return row, token


@transaction.atomic
def withdraw(actor: Actor, scope, pk: int) -> Invitation:
    """Withdraw an unused invitation: only for a role the actor could grant."""
    row = _own(scope, pk)
    _check_may_invite(
        actor, row.league, row.team, {"preset": row.preset, "action": row.action}
    )
    row.withdrawn_at = timezone.now()
    row.save(update_fields=["withdrawn_at"])
    return row


class InvitationError(ValueError):
    """An invitation that cannot be accepted; the message is for the user."""


EXPIRED = "Diese Einladung ist abgelaufen oder schon benutzt."
LOG_IN = (
    "Zu dieser E-Mail-Adresse gibt es schon ein Konto: bitte anmelden und die "
    "Einladung dann annehmen."
)
REISSUE = (
    "Die einladende Person darf diese Rolle nicht mehr vergeben. "
    "Bitte um eine neue Einladung."
)


def address_taken(email: str) -> bool:
    """Has an active account this e-mail address already?"""
    from django.contrib.auth import get_user_model

    return get_user_model().objects.filter(is_active=True, email__iexact=email).exists()


def check_acceptable(invitation: Invitation, user) -> None:
    """Raise ``InvitationError`` unless ``user`` may accept ``invitation`` now."""
    if not invitation.is_open:
        raise InvitationError(EXPIRED)
    if user.pk == invitation.created_by_id:
        raise InvitationError("Die eigene Einladung kann man nicht annehmen.")
    if user.email and user.email.casefold() != invitation.email.casefold():
        raise InvitationError(
            "Dieses Konto hat eine andere E-Mail-Adresse als die Einladung."
        )


@transaction.atomic
def accept(invitation: Invitation, user) -> Grant:
    """Grant the invited role to ``user``; one use, R66 checked again."""
    row = (
        Invitation.objects.select_for_update()
        .select_related("created_by", "league", "team")
        .get(pk=invitation.pk)
    )
    check_acceptable(row, user)
    kind = {"preset": row.preset} if row.preset else {"action": row.action}
    try:
        roles.check_subject(user, kind)  # D42: no people.manage for a shared account
    except RoleError as error:
        raise InvitationError(str(error))
    if not row.created_by.is_active:  # an inviter who left grants nothing
        raise InvitationError(REISSUE)
    # the inviter's R66, with the pages' current-season rule for a team
    inviter = Actor(user=row.created_by)
    if row.team_id is not None and not roles.reaches_team(inviter, row.team_id):
        raise InvitationError(REISSUE)
    try:
        grant, _created = Grant.objects.grant(
            user,
            by=row.created_by,
            preset=row.preset,
            action=row.action,
            league=row.league,
            team=row.team,
        )
    except DelegationError:
        raise InvitationError(REISSUE)
    row.accepted_at = timezone.now()
    row.accepted_by = user
    row.save(update_fields=["accepted_at", "accepted_by"])
    return grant
