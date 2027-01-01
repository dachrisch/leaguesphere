"""Flag & Fun tournament registration service (#3134).

Thin, HTTP-free operations behind the registration views: permission checks
through the ``core.authz`` kernel, validation, transactional writes, name
normalisation and best-effort analytics events.

Input shapes
------------

``additional_teams`` is an iterable; each entry is a mapping or object with
``team`` (a saved ``Team``) and/or ``name`` (free text). A bare ``Team`` or
string is accepted too, as is a ``(team, name)`` tuple. Exactly one of a known
team (stored with empty name) or non-empty free-text name must be supplied;
duplicates and the primary team are refused.

``additional_referees`` is an iterable; each entry is a mapping or object with
``official_id`` (positive int) and/or ``name`` (optional snapshot for a known
official, required free text otherwise). A bare int, string or
``(official_id, name)`` tuple is accepted too.

Both lists trim names and cap them at 255 characters.
"""

import unicodedata
from collections.abc import Mapping
from datetime import date, datetime

from django.db import transaction
from django.db.models import Count, Max, Prefetch
from django.utils import timezone

from core.authz import can, scopes_for
from gamedays.models import (
    Association,
    FlagFunRegistration,
    FlagFunRegistrationReferee,
    FlagFunRegistrationTeam,
    Team,
)
from gamedays.service.club_visibility import public_teams
from gamedays.service.flagfun_events import (
    ACTION_CREATED,
    ACTION_EDITED,
    ACTION_WITHDRAWN,
    NAME_KIND_EXACT,
    NAME_KIND_NEW,
    NAME_KIND_VARIANT,
    OUTCOME_SUCCESS,
    ROLE_ADMIN,
    ROLE_ASSOCIATION,
    ROLE_TEAM,
    build_metadata,
    record_event,
)

UNSET = object()


class FlagFunError(Exception):
    """Base for every Flag & Fun registration refusal."""


class InvalidRegistrationError(FlagFunError):
    pass


class InvalidAssociationError(FlagFunError):
    pass


class NotAllowedError(FlagFunError):
    pass


class AlreadyWithdrawnError(FlagFunError):
    pass


# --- permissions -----------------------------------------------------------


def manageable_teams(actor):
    """Teams ``actor`` may register for, without N+1 queries.

    A platform grant (``SYSTEM_ADMIN``) sees every public team; a team-scoped
    grant sees the public teams among its ``team_ids``; everyone else sees
    none. Public means ``club_visibility.public_teams`` (dummy placeholders are
    hidden) and rows are ordered by ``description``.
    """
    scopes = scopes_for(actor, "flagfun.register")
    queryset = (
        public_teams().select_related("association", "club").order_by("description")
    )
    if scopes.platform:
        return queryset
    if not scopes.team_ids:
        return queryset.none()
    return queryset.filter(pk__in=scopes.team_ids)


def can_register_team(actor, team):
    return can(actor, "flagfun.register", team)


def _is_owner_or_manager(actor, registration):
    if actor.user_id is not None and actor.user_id == registration.created_by_id:
        return True
    return can(actor, "flagfun.manage", registration)


def can_edit_registration(actor, registration):
    """The submitter or an association/platform manager may edit."""
    return _is_owner_or_manager(actor, registration)


def can_withdraw_registration(actor, registration):
    """The submitter or an association/platform manager may withdraw."""
    return _is_owner_or_manager(actor, registration)


def actor_role_for(actor, registration):
    """One of team/association/admin for analytics metadata."""
    if scopes_for(actor, "flagfun.manage").platform:
        return ROLE_ADMIN
    if actor.user_id is not None and actor.user_id == registration.created_by_id:
        return ROLE_TEAM
    if can(actor, "flagfun.manage", registration):
        return ROLE_ASSOCIATION
    return ROLE_TEAM


# --- names -----------------------------------------------------------------


def normalize_name(name):
    """Collapse whitespace, trim and casefold a tournament name."""
    return " ".join((name or "").split()).casefold()


def variant_key(name):
    """Punctuation-insensitive key: punctuation becomes whitespace, collapsed."""
    text = "".join(
        " " if unicodedata.category(char).startswith("P") else char
        for char in normalize_name(name)
    )
    return " ".join(text.split())


def name_kind_for(name, exclude_pk=None):
    """Classify ``name`` against active registrations.

    Returns ``exact_existing`` (collapsed-casefold equal), ``variant_existing``
    (same punctuation-insensitive key only) or ``new``.

    The lookup runs a single DB-side ``distinct`` query over active tournament
    names instead of a per-row Python scan, so the cost scales with the number
    of distinct names rather than the number of registrations.
    """
    normalized = normalize_name(name)
    variant = variant_key(name)
    queryset = FlagFunRegistration.objects.active()
    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)
    names = queryset.values_list("tournament_name", flat=True).distinct()
    exact = False
    variant_match = False
    for existing in names:
        if existing.strip().casefold() == normalized:
            exact = True
            break
        if variant_key(existing) == variant:
            variant_match = True
    if exact:
        return NAME_KIND_EXACT
    if variant_match:
        return NAME_KIND_VARIANT
    return NAME_KIND_NEW


def tournament_name_suggestions(limit=200):
    """Distinct active tournament names, recently used/frequent first."""
    if limit <= 0:
        return []
    queryset = (
        FlagFunRegistration.objects.active()
        .values("tournament_name")
        .annotate(
            uses=Count("pk"),
            last_used=Max("date_from"),
            latest=Max("created_at"),
        )
        .order_by("-last_used", "-uses", "-latest", "tournament_name")
    )
    return [row["tournament_name"] for row in queryset[:limit]]


# --- validation ------------------------------------------------------------


def contact_name_for(user):
    """Display name snapshot: full name if set, else shared-account username."""
    full_name = user.get_full_name().strip()
    return (full_name or user.username)[:255]


def _clean_text(value, *, field, max_length=None, required=False):
    if value is None:
        cleaned = ""
    elif isinstance(value, str):
        cleaned = value.strip()
    else:
        raise InvalidRegistrationError(f"{field} must be text")
    if required and not cleaned:
        raise InvalidRegistrationError(f"{field} is required")
    if max_length is not None and len(cleaned) > max_length:
        raise InvalidRegistrationError(f"{field} is too long")
    return cleaned


def _validate_registration_fields(
    tournament_name, date_from, date_to, comment, is_international
):
    name = _clean_text(
        tournament_name, field="tournament_name", max_length=200, required=True
    )
    if not isinstance(date_from, date) or isinstance(date_from, datetime):
        raise InvalidRegistrationError("date_from must be a date")
    if date_to is not None:
        if not isinstance(date_to, date) or isinstance(date_to, datetime):
            raise InvalidRegistrationError("date_to must be a date")
        if date_to < date_from:
            raise InvalidRegistrationError("date_to must not precede date_from")
    comment_text = _clean_text(comment, field="comment")
    return name, date_from, date_to, comment_text, bool(is_international)


def _resolve_association(team, association, actor):
    if team.association_id is not None:
        if association is not None and (
            not isinstance(association, Association)
            or association.pk != team.association_id
        ):
            raise InvalidAssociationError(
                "association does not match the team's association"
            )
        return team.association
    if not isinstance(association, Association) or association.pk is None:
        raise InvalidAssociationError(
            "the team has no association; choose a saved association"
        )
    scopes = scopes_for(actor, "flagfun.manage")
    if not scopes.platform and association.pk not in scopes.association_ids:
        raise InvalidAssociationError("the actor does not manage this association")
    return association


def _normalize_additional_teams(primary_team, entries):
    cleaned = []
    seen = {primary_team.pk}
    for entry in entries or ():
        if isinstance(entry, Team):
            team, raw_name = entry, ""
        elif isinstance(entry, str):
            team, raw_name = None, entry
        elif isinstance(entry, Mapping):
            team = entry.get("team")
            raw_name = entry.get("name", "")
        elif isinstance(entry, (tuple, list)) and len(entry) == 2:
            team, raw_name = entry
        else:
            team = getattr(entry, "team", None)
            raw_name = getattr(entry, "name", "")
        if team is not None:
            if not isinstance(team, Team) or team.pk is None:
                raise InvalidRegistrationError(
                    "additional team must be a saved Team instance"
                )
            if _clean_text(raw_name, field="additional team name", max_length=255):
                raise InvalidRegistrationError(
                    "an additional team may not have both team and name"
                )
            if team.pk in seen:
                raise InvalidRegistrationError(
                    "each additional team may appear only once"
                )
            seen.add(team.pk)
            cleaned.append((team, ""))
        else:
            name = _clean_text(
                raw_name,
                field="additional team name",
                max_length=255,
                required=True,
            )
            cleaned.append((None, name))
    return cleaned


def _normalize_additional_referees(entries):
    cleaned = []
    for entry in entries or ():
        if isinstance(entry, Mapping):
            official_id = entry.get("official_id")
            raw_name = entry.get("name", "")
        elif isinstance(entry, (tuple, list)) and len(entry) == 2:
            official_id, raw_name = entry
        elif isinstance(entry, str):
            official_id, raw_name = None, entry
        elif isinstance(entry, int) and not isinstance(entry, bool):
            official_id, raw_name = entry, ""
        else:
            official_id = getattr(entry, "official_id", None)
            raw_name = getattr(entry, "name", "")
        name = _clean_text(raw_name, field="additional referee name", max_length=255)
        if official_id is None:
            if not name:
                raise InvalidRegistrationError(
                    "an additional referee needs an official_id or a name"
                )
        elif (
            isinstance(official_id, bool)
            or not isinstance(official_id, int)
            or official_id <= 0
        ):
            raise InvalidRegistrationError(
                "additional referee official_id must be a positive integer"
            )
        cleaned.append((official_id, name))
    return cleaned


# --- write operations ------------------------------------------------------


def create_registration(
    actor,
    user,
    *,
    team,
    tournament_name,
    date_from,
    date_to=None,
    comment="",
    is_international=False,
    association=None,
    additional_teams=(),
    additional_referees=(),
):
    """Register ``team`` after validating permission, dates and child rows."""
    if not can_register_team(actor, team):
        raise NotAllowedError("the actor may not register this team")
    resolved_association = _resolve_association(team, association, actor)
    (
        clean_name,
        clean_date_from,
        clean_date_to,
        clean_comment,
        clean_international,
    ) = _validate_registration_fields(
        tournament_name, date_from, date_to, comment, is_international
    )
    team_rows = _normalize_additional_teams(team, additional_teams)
    referee_rows = _normalize_additional_referees(additional_referees)
    name_kind = name_kind_for(clean_name)
    with transaction.atomic():
        registration = FlagFunRegistration.objects.create(
            team=team,
            association=resolved_association,
            tournament_name=clean_name,
            date_from=clean_date_from,
            date_to=clean_date_to,
            comment=clean_comment,
            is_international=clean_international,
            contact_user=user,
            contact_name=contact_name_for(user),
            created_by=user,
        )
        FlagFunRegistrationTeam.objects.bulk_create(
            [
                FlagFunRegistrationTeam(
                    registration=registration, team=row_team, name=row_name
                )
                for row_team, row_name in team_rows
            ]
        )
        FlagFunRegistrationReferee.objects.bulk_create(
            [
                FlagFunRegistrationReferee(
                    registration=registration,
                    official_id=official_id,
                    name=row_name,
                )
                for official_id, row_name in referee_rows
            ]
        )
    actor_role = actor_role_for(actor, registration)
    record_event(
        actor_user=user,
        action=ACTION_CREATED,
        outcome=OUTCOME_SUCCESS,
        metadata=build_metadata(
            registration, actor_role=actor_role, name_kind=name_kind
        ),
    )
    return registration


def _collect_changed_fields(
    registration,
    *,
    clean_name,
    clean_date_from,
    clean_date_to,
    clean_comment,
    clean_international,
    existing_teams,
    existing_referees,
    team_rows,
    referee_rows,
):
    changed = []
    for field, new_value in (
        ("tournament_name", clean_name),
        ("date_from", clean_date_from),
        ("date_to", clean_date_to),
        ("comment", clean_comment),
        ("is_international", clean_international),
    ):
        if new_value != getattr(registration, field):
            changed.append(field)
    if team_rows is not None:
        new_keys = sorted(
            (team.pk if team is not None else 0, name) for team, name in team_rows
        )
        old_keys = sorted((team_id or 0, name) for team_id, name in existing_teams)
        if new_keys != old_keys:
            changed.append("additional_teams")
    if referee_rows is not None:
        new_keys = sorted(
            (official_id or 0, name) for official_id, name in referee_rows
        )
        old_keys = sorted(
            (official_id or 0, name) for official_id, name in existing_referees
        )
        if new_keys != old_keys:
            changed.append("additional_referees")
    return sorted(changed)


def _replace_additional_rows(registration, team_rows, referee_rows):
    if team_rows is not None:
        registration.additional_teams.all().delete()
        FlagFunRegistrationTeam.objects.bulk_create(
            [
                FlagFunRegistrationTeam(registration=registration, team=team, name=name)
                for team, name in team_rows
            ]
        )
    if referee_rows is not None:
        registration.additional_referees.all().delete()
        FlagFunRegistrationReferee.objects.bulk_create(
            [
                FlagFunRegistrationReferee(
                    registration=registration, official_id=official_id, name=name
                )
                for official_id, name in referee_rows
            ]
        )
    registration._prefetched_objects_cache = {}


def update_registration(
    actor,
    user,
    registration,
    *,
    tournament_name=UNSET,
    date_from=UNSET,
    date_to=UNSET,
    comment=UNSET,
    is_international=UNSET,
    additional_teams=UNSET,
    additional_referees=UNSET,
):
    """Edit the editable fields of an active registration.

    Omitted fields are preserved; ``additional_teams``/``additional_referees``
    replace the complete child list when supplied. Team and association are
    never editable here.
    """
    if not can_edit_registration(actor, registration):
        raise NotAllowedError("the actor may not edit this registration")
    if registration.withdrawn_at is not None:
        raise AlreadyWithdrawnError("a withdrawn registration cannot be edited")
    new_name = (
        registration.tournament_name if tournament_name is UNSET else tournament_name
    )
    new_date_from = registration.date_from if date_from is UNSET else date_from
    new_date_to = registration.date_to if date_to is UNSET else date_to
    new_comment = registration.comment if comment is UNSET else comment
    new_international = (
        registration.is_international if is_international is UNSET else is_international
    )
    (
        clean_name,
        clean_date_from,
        clean_date_to,
        clean_comment,
        clean_international,
    ) = _validate_registration_fields(
        new_name, new_date_from, new_date_to, new_comment, new_international
    )
    existing_teams = [
        (row.team_id, row.name) for row in registration.additional_teams.all()
    ]
    existing_referees = [
        (row.official_id, row.name) for row in registration.additional_referees.all()
    ]
    if additional_teams is UNSET:
        team_rows = None
    else:
        team_rows = _normalize_additional_teams(registration.team, additional_teams)
    if additional_referees is UNSET:
        referee_rows = None
    else:
        referee_rows = _normalize_additional_referees(additional_referees)
    changed_fields = _collect_changed_fields(
        registration,
        clean_name=clean_name,
        clean_date_from=clean_date_from,
        clean_date_to=clean_date_to,
        clean_comment=clean_comment,
        clean_international=clean_international,
        existing_teams=existing_teams,
        existing_referees=existing_referees,
        team_rows=team_rows,
        referee_rows=referee_rows,
    )
    name_kind = name_kind_for(clean_name, exclude_pk=registration.pk)
    with transaction.atomic():
        registration.tournament_name = clean_name
        registration.date_from = clean_date_from
        registration.date_to = clean_date_to
        registration.comment = clean_comment
        registration.is_international = clean_international
        registration.save()
        _replace_additional_rows(registration, team_rows, referee_rows)
    metadata = build_metadata(
        registration,
        actor_role=actor_role_for(actor, registration),
        name_kind=name_kind,
    )
    metadata["changed_fields"] = changed_fields
    record_event(
        actor_user=user,
        action=ACTION_EDITED,
        outcome=OUTCOME_SUCCESS,
        metadata=metadata,
    )
    return registration


def withdraw_registration(actor, user, registration):
    """Soft-withdraw an active registration and record the event."""
    if not can_withdraw_registration(actor, registration):
        raise NotAllowedError("the actor may not withdraw this registration")
    if registration.withdrawn_at is not None:
        raise AlreadyWithdrawnError("the registration is already withdrawn")
    with transaction.atomic():
        registration.withdrawn_at = timezone.now()
        registration.withdrawn_by = user
        registration.save(update_fields=["withdrawn_at", "withdrawn_by", "updated_at"])
    name_kind = name_kind_for(registration.tournament_name, exclude_pk=registration.pk)
    record_event(
        actor_user=user,
        action=ACTION_WITHDRAWN,
        outcome=OUTCOME_SUCCESS,
        metadata=build_metadata(
            registration,
            actor_role=actor_role_for(actor, registration),
            name_kind=name_kind,
        ),
    )
    return registration


# --- read helpers ----------------------------------------------------------


def _with_details(queryset):
    return queryset.select_related(
        "team", "association", "created_by", "contact_user"
    ).prefetch_related(
        Prefetch(
            "additional_teams",
            queryset=FlagFunRegistrationTeam.objects.select_related("team").order_by(
                "pk"
            ),
        ),
        Prefetch(
            "additional_referees",
            queryset=FlagFunRegistrationReferee.objects.order_by("pk"),
        ),
    )


def active_registrations_for_team(team):
    return _with_details(
        FlagFunRegistration.objects.active().filter(team=team)
    ).order_by("date_from", "created_at", "pk")


def active_registrations_for_association(association):
    return _with_details(
        FlagFunRegistration.objects.active().filter(association=association)
    ).order_by("date_from", "created_at", "pk")


def active_registration_count(team=None, association=None):
    queryset = FlagFunRegistration.objects.active()
    if team is not None:
        queryset = queryset.filter(team=team)
    if association is not None:
        queryset = queryset.filter(association=association)
    return queryset.count()


__all__ = [
    "UNSET",
    "AlreadyWithdrawnError",
    "FlagFunError",
    "InvalidAssociationError",
    "InvalidRegistrationError",
    "NotAllowedError",
    "active_registration_count",
    "active_registrations_for_association",
    "active_registrations_for_team",
    "actor_role_for",
    "can_edit_registration",
    "can_register_team",
    "can_withdraw_registration",
    "contact_name_for",
    "create_registration",
    "manageable_teams",
    "name_kind_for",
    "normalize_name",
    "tournament_name_suggestions",
    "update_registration",
    "variant_key",
    "withdraw_registration",
]
