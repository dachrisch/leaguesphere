"""Shared historical team-name resolution (#3266).

A team keeps its stable primary key and current name in ``Team``; every former
name lives in ``TeamNameHistory`` with a half-open validity window
``[valid_from, valid_until)``. ``team_name_as_of(team, date)`` is the single
read rule used by historical views, search aliases and the Moodle matcher:

* a history row covering ``date`` answers with its former name;
* no covering row (including a team that never had a history row) answers
  with the current ``Team`` fields.

Callers rendering lists must prefetch ``name_history`` so resolution stays
query-free; one prefetched relation is one query for the whole list.
"""

from datetime import date

from django.core.exceptions import ValidationError
from django.db.models import Case, IntegerField, Max, Q, Value, When
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from gamedays.models import Team, TeamNameHistory

NAME_HISTORY_PREFETCH = "name_history"


def _history_rows(team):
    if team is None or getattr(team, "pk", None) is None:
        return []
    return list(team.name_history.all())


def _row_as_of_rows(rows, on_date):
    if on_date is None:
        return None
    for row in rows or ():
        if row.valid_from is not None and row.valid_from > on_date:
            continue
        if on_date < row.valid_until:
            return row
    return None


def team_name_as_of_rows(current_description, rows, on_date) -> str:
    """Resolve a description from preloaded history rows (no query)."""
    row = _row_as_of_rows(rows, on_date)
    return row.description if row is not None else current_description


def team_short_name_as_of_rows(current_name, rows, on_date) -> str:
    row = _row_as_of_rows(rows, on_date)
    if row is not None and row.name:
        return row.name
    return current_name


def team_display_name_as_of_rows(
    current_display_name, current_description, rows, on_date
) -> str:
    row = _row_as_of_rows(rows, on_date)
    if row is not None:
        return (row.display_name or "").strip() or row.description
    return (current_display_name or "").strip() or current_description


def former_names_from_rows(current_description, rows) -> list[str]:
    ordered = sorted(
        rows or (),
        key=lambda row: (row.valid_until, row.pk or 0),
        reverse=True,
    )
    names = []
    for row in ordered:
        if row.description and row.description != current_description:
            names.append(row.description)
    return names


def history_by_team_ids(team_ids) -> dict[int, list]:
    """Load all history rows for a set of team ids in one query."""
    ids = list(team_ids)
    if not ids:
        return {}
    grouped: dict[int, list] = {}
    for row in TeamNameHistory.objects.filter(team_id__in=ids).order_by(
        "team_id", "valid_until", "pk"
    ):
        grouped.setdefault(row.team_id, []).append(row)
    return grouped


def _row_as_of(team, on_date):
    return _row_as_of_rows(_history_rows(team), on_date)


def team_name_as_of(team, on_date) -> str:
    """The team's full name (``description``) valid on ``on_date``."""
    if team is None:
        return ""
    row = _row_as_of(team, on_date)
    return row.description if row is not None else team.description


def team_short_name_as_of(team, on_date) -> str:
    """The team's short name (``name``) valid on ``on_date``."""
    if team is None:
        return ""
    row = _row_as_of(team, on_date)
    if row is not None and row.name:
        return row.name
    return team.name


def team_display_name_as_of(team, on_date) -> str:
    """The team's explicit display name valid on ``on_date``.

    A historical row without an explicit display name falls back to that
    period's full name; with no covering row the current display-name override
    (else the current description) wins.
    """
    if team is None:
        return ""
    row = _row_as_of(team, on_date)
    if row is not None:
        return (row.display_name or "").strip() or row.description
    return (getattr(team, "display_name", "") or "").strip() or team.description


def former_names_for(team) -> list[str]:
    """Former full names, newest first (current name excluded)."""
    rows = sorted(
        _history_rows(team),
        key=lambda row: (row.valid_until, row.pk or 0),
        reverse=True,
    )
    names = []
    for row in rows:
        if row.description and row.description != team.description:
            names.append(row.description)
    return names


def former_name_entries(team) -> list[dict]:
    """Serializable former-name rows, oldest first (additive API/snapshot)."""
    rows = sorted(
        _history_rows(team),
        key=lambda row: (row.valid_until, row.pk or 0),
    )
    return [
        {
            "description": row.description,
            "name": row.name,
            "display_name": row.display_name,
            "valid_from": row.valid_from.isoformat() if row.valid_from else None,
            "valid_until": row.valid_until.isoformat(),
        }
        for row in rows
    ]


def _find_team_by_current_or_alias(value, field):
    """One-query lookup: current field first, then newest former alias."""
    if not value:
        return None
    return (
        Team.objects.filter(
            Q(**{field: value}) | Q(**{f"name_history__{field}": value})
        )
        .select_related("club")
        .annotate(
            _exact=Case(
                When(**{field: value}, then=Value(1)),
                default=Value(0),
                output_field=IntegerField(),
            ),
            _alias_until=Max(
                "name_history__valid_until",
                filter=Q(**{f"name_history__{field}": value}),
            ),
        )
        .order_by("-_exact", "-_alias_until", "-pk")
        .distinct()
        .first()
    )


def find_team_by_short_name(value):
    """Resolve a current short name or a former short-name alias."""
    return _find_team_by_current_or_alias(value, "name")


def team_short_name_matches(team, value) -> bool:
    """Does ``team`` currently or formerly carry the short name ``value``?"""
    if team is None:
        return False
    try:
        if team.name == value:
            return True
        if not value:
            return False
        return any(row.name == value for row in _history_rows(team))
    except Exception:  # a missing lazy team resolves to no match
        return False


def find_team_by_description(value):
    """Resolve a current description or a former-name alias to its Team.

    Current descriptions win over a former-name alias; among aliases the most
    recently valid one wins. One query, and ``None`` when nothing matches.
    """
    return _find_team_by_current_or_alias(value, "description")


def validate_name_history_row(row):
    """Validate one ``TeamNameHistory`` row's own date boundaries."""
    if row.valid_from is not None and row.valid_until is not None:
        if row.valid_from >= row.valid_until:
            raise ValidationError(_("gamedays.team_name_history.invalid_window"))
    if row.valid_until is not None and row.valid_until > timezone.localdate():
        raise ValidationError(_("gamedays.team_name_history.future_date"))


def validate_name_history(rows) -> None:
    """Validate a team's ordered former-name rows: contiguous, non-overlapping.

    Windows are half-open ``[valid_from, valid_until)``. Only the earliest row
    may leave ``valid_from`` empty; every later row must start exactly at the
    previous row's ``valid_until``. Windows must be non-empty and may not lie
    in the future.
    """
    ordered = sorted(rows, key=lambda row: (row.valid_until, row.pk or 0))
    previous = None
    for index, row in enumerate(ordered):
        validate_name_history_row(row)
        if index > 0 and row.valid_from is None:
            raise ValidationError(_("gamedays.team_name_history.missing_start"))
        if previous is not None and row.valid_from != previous.valid_until:
            raise ValidationError(_("gamedays.team_name_history.window_gap_or_overlap"))
        previous = row


def validate_effective_date(team, effective_date, *, today=None) -> None:
    """A rename's effective date must not be in the future or before history.

    It must be strictly after the latest former name's ``valid_until`` so the
    current name has a non-empty window and the history stays contiguous.
    """
    if effective_date is None:
        raise ValidationError(_("gamedays.team_name_history.effective_date_required"))
    today = today or timezone.localdate()
    if effective_date > today:
        raise ValidationError(_("gamedays.team_name_history.future_date"))
    if team is not None and getattr(team, "pk", None) is not None:
        latest = (
            TeamNameHistory.objects.filter(team_id=team.pk)
            .order_by("-valid_until")
            .values_list("valid_until", flat=True)
            .first()
        )
        if latest is not None and effective_date <= latest:
            raise ValidationError(
                _("gamedays.team_name_history.effective_date_not_after_history")
            )


def season_reference_date(season):
    """The date a season's historical names are evaluated at: its last gameday.

    One aggregate query; a season without gamedays falls back to today.
    """
    from gamedays.models import Gameday

    latest = Gameday.objects.filter(season=season).aggregate(latest=Max("date"))[
        "latest"
    ]
    return latest or timezone.localdate()
