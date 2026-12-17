"""Roster import pipeline (plan Phase 10, interface only).

An adapter supplies rows and the service previews them against the target team
and season, then imports the selected new rows in one transaction. No concrete
source is wired yet: ``get_import_adapter`` returns ``None`` and the view shows
the friendly "Import noch nicht verfügbar" stub.
"""

from dataclasses import dataclass
from datetime import date
from typing import Iterable, List, Optional, Protocol

from django.db import transaction
from django.utils.translation import gettext

from gamedays.models import Person, Season
from roster.models import Player, Playerlist, SidelineRole
from roster.service.history_service import RosterHistoryService


class ImportNotConfigured(RuntimeError):
    """No import adapter is wired for this team/season."""


@dataclass(frozen=True)
class ImportRow:
    """One player as supplied by an adapter."""

    pass_number: str
    first_name: str
    last_name: str
    year_of_birth: Optional[int] = None
    sex: Optional[int] = None
    jersey_number: Optional[int] = None
    sideline_role: str = ""


class RosterImportAdapter(Protocol):
    """The swappable import source (plan Phase 10: interface only)."""

    def fetch_rows(self, team, season) -> List[ImportRow]: ...


def get_import_adapter() -> Optional[RosterImportAdapter]:
    """Production wiring: no concrete source is chosen yet."""
    return None


@dataclass(frozen=True)
class ImportPreviewRow:
    row: ImportRow
    exists: bool

    @property
    def sex_label(self) -> str:
        return dict(Person.SEX_CHOICES).get(self.row.sex, "")


@dataclass(frozen=True)
class ImportPreview:
    rows: List[ImportPreviewRow]

    @property
    def new_count(self) -> int:
        return sum(1 for item in self.rows if not item.exists)

    @property
    def existing_count(self) -> int:
        return sum(1 for item in self.rows if item.exists)


def _unique_rows(rows: Iterable[ImportRow]) -> List[ImportRow]:
    unique: List[ImportRow] = []
    seen = set()
    for row in rows:
        if row.pass_number in seen:
            continue
        seen.add(row.pass_number)
        unique.append(row)
    return unique


class RosterImportService:
    """Preview and apply a roster import (no production adapter yet)."""

    @staticmethod
    def preview(team, season, adapter=None) -> ImportPreview:
        if adapter is None:
            adapter = get_import_adapter()
        if adapter is None:
            raise ImportNotConfigured("No roster import adapter configured.")
        rows = _unique_rows(adapter.fetch_rows(team, season))
        existing = set()
        if rows:
            existing = set(
                Player.objects.filter(
                    pass_number__in=[row.pass_number for row in rows]
                ).values_list("pass_number", flat=True)
            )
        return ImportPreview(
            rows=[
                ImportPreviewRow(row=row, exists=row.pass_number in existing)
                for row in rows
            ]
        )

    @staticmethod
    @transaction.atomic
    def apply(team, season, rows: Iterable[ImportRow], actor, joined_on=None) -> dict:
        rows = _unique_rows(rows)
        result = {
            "created": 0,
            "skipped_existing": 0,
            "skipped_conflict": 0,
            "skipped_invalid": 0,
            "collisions": [],
        }
        if not rows:
            return result

        Season.objects.select_for_update().get(pk=season.pk)
        existing = set(
            Player.objects.filter(
                pass_number__in=[row.pass_number for row in rows]
            ).values_list("pass_number", flat=True)
        )
        taken = set(
            Playerlist.objects.filter(
                team=team,
                season=season,
                left_on__isnull=True,
                jersey_number__isnull=False,
            ).values_list("jersey_number", flat=True)
        )
        role_names = {
            row.sideline_role.strip()
            for row in rows
            if row.sideline_role and row.sideline_role.strip()
        }
        roles = (
            {
                role.name: role
                for role in SidelineRole.objects.filter(name__in=role_names)
            }
            if role_names
            else {}
        )
        joined_on = joined_on or date.today()
        conflicts = []
        invalid = []
        for row in rows:
            if row.pass_number in existing:
                result["skipped_existing"] += 1
                continue
            role_name = (row.sideline_role or "").strip()
            role = None
            if role_name:
                role = roles.get(role_name)
                if role is None or row.jersey_number is not None:
                    invalid.append(row)
                    continue
            number = row.jersey_number
            if number is not None:
                if number in taken:
                    conflicts.append((number, f"{row.first_name} {row.last_name}"))
                    continue
                taken.add(number)
            person = Person.objects.create(
                first_name=row.first_name,
                last_name=row.last_name,
                year_of_birth=row.year_of_birth,
                sex=row.sex,
            )
            player = Player.objects.create(person=person, pass_number=row.pass_number)
            entry = Playerlist.objects.create(
                team=team,
                player=player,
                jersey_number=number,
                season=season,
                joined_on=joined_on,
                sideline_role=role,
            )
            RosterHistoryService.record(
                actor=actor,
                action="imported",
                player=player,
                playerlist=entry,
                note=gettext("Import"),
            )
            result["created"] += 1
        result["skipped_conflict"] = len(conflicts)
        result["skipped_invalid"] = len(invalid)
        result["collisions"] = conflicts
        return result
