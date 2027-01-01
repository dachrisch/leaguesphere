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
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from access.models import Grant, Invitation
from access.policy import DelegationError
from access.service import roles
from access.service.roles import RoleError
from core.authz import Actor


def _check_may_invite(actor: Actor, league, team, club, kind: dict) -> None:
    if not roles.may_grant(actor, league, team, club=club, **kind):
        raise RoleError(_("access.invitations.not_allowed"))


def _scope_objects(scope):
    """``(league, team, club)``; invitations do not exist on associations."""
    league, team, club, association = roles.scope_of(scope)
    if association is not None:
        raise RoleError(_("access.invitations.not_allowed"))
    return league, team, club


def pending_in(scope) -> List[Invitation]:
    """Open and expired (not accepted, not withdrawn) invitations of ``scope``."""
    league, team, club = _scope_objects(scope)
    return list(
        Invitation.objects.filter(
            league=league,
            team=team,
            club=club,
            accepted_at__isnull=True,
            withdrawn_at__isnull=True,
        ).select_related("created_by")
    )


def create(actor: Actor, scope, email: str, key: str) -> Tuple[Invitation, str]:
    """Invite ``email`` to ``key`` in ``scope``; returns the row and its token."""
    league, team, club = _scope_objects(scope)
    email = (email or "").strip()
    try:
        validate_email(email)
    except ValidationError:
        raise RoleError(_("access.invitations.email_invalid"))
    kind = roles.kind_of(key)
    _check_may_invite(actor, league, team, club, kind)
    if (
        Invitation.objects.pending()
        .filter(email__iexact=email, league=league, team=team, club=club, **kind)
        .exists()
    ):
        raise RoleError(_("access.invitations.already_pending"))
    row = Invitation(
        email=email,
        league=league,
        team=team,
        club=club,
        created_by=actor.user,
        **kind,
    )
    token = row.new_token()
    row.save()
    return row, token


def _own(scope, pk) -> Invitation:
    """The unused invitation ``pk`` of ``scope``, locked (call in a transaction),
    so a regenerate or withdraw cannot race an accept."""
    league, team, club = _scope_objects(scope)
    row = (
        Invitation.objects.select_for_update()
        .filter(
            pk=pk,
            league=league,
            team=team,
            club=club,
            accepted_at__isnull=True,
            withdrawn_at__isnull=True,
        )
        .select_related("league", "club", "team")
        .first()
    )
    if row is None:
        raise RoleError(_("access.invitations.not_found"))
    return row


@transaction.atomic
def regenerate(actor: Actor, scope, pk: int) -> Tuple[Invitation, str]:
    """A new link (and 14 days) for an unused invitation; the old link dies."""
    row = _own(scope, pk)
    _check_may_invite(
        actor,
        row.league,
        row.team,
        row.club,
        {"preset": row.preset, "action": row.action},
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
        actor,
        row.league,
        row.team,
        row.club,
        {"preset": row.preset, "action": row.action},
    )
    row.withdrawn_at = timezone.now()
    row.save(update_fields=["withdrawn_at"])
    return row


class InvitationError(ValueError):
    """An invitation that cannot be accepted; the message is for the user."""


EXPIRED = gettext_lazy("access.invitations.expired")
LOG_IN = gettext_lazy("access.invitations.log_in")
REISSUE = gettext_lazy("access.invitations.reissue")


def address_taken(email: str) -> bool:
    """Has an active account this e-mail address already?"""
    from django.contrib.auth import get_user_model

    return get_user_model().objects.filter(is_active=True, email__iexact=email).exists()


def check_acceptable(invitation: Invitation, user) -> None:
    """Raise ``InvitationError`` unless ``user`` may accept ``invitation`` now."""
    if not invitation.is_open:
        raise InvitationError(EXPIRED)
    if user.pk == invitation.created_by_id:
        raise InvitationError(_("access.invitations.own_invitation"))
    if user.email and user.email.casefold() != invitation.email.casefold():
        raise InvitationError(_("access.invitations.wrong_email"))


@transaction.atomic
def accept(invitation: Invitation, user) -> Grant:
    """Grant the invited role to ``user``; one use, R66 checked again."""
    row = (
        Invitation.objects.select_for_update()
        .select_related("created_by", "league", "club", "team")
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
    if row.club_id is not None and not roles.reaches_club(inviter, row.club_id):
        raise InvitationError(REISSUE)
    try:
        grant, _created = Grant.objects.grant(
            user,
            by=row.created_by,
            preset=row.preset,
            action=row.action,
            league=row.league,
            team=row.team,
            club=row.club,
        )
    except DelegationError:
        raise InvitationError(REISSUE)
    row.accepted_at = timezone.now()
    row.accepted_by = user
    row.save(update_fields=["accepted_at", "accepted_by"])
    return grant
