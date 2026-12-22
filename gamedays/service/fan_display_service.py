"""Writes for editable fan-facing display names (#3267).

Every club/team display-name change goes through this module (the club edit
view calls it for team fields) so the validation and the append-only
``ClubHistoryEntry`` audit stay on one choke point. A club's own team records
on that club; an SG team records on every member club, matching the existing
SG membership audit convention.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from gamedays.service.club_history_service import ClubHistoryService
from gamedays.service.fan_display import normalize_display_name


def update_team_display_name(team, value, actor, note="") -> bool:
    """Set ``team.display_name`` and record the audit; return whether it changed."""
    new_value = normalize_display_name(value)
    old_value = team.display_name or ""
    if new_value == old_value:
        return False
    if team.pk is None:
        raise ValidationError(_("gamedays.service.display_name_team_unsaved"))
    if team.is_sg:
        clubs = list(team.sg_clubs.all())
    elif team.club_id:
        clubs = [team.club]
    else:
        clubs = []
    if not clubs:
        raise ValidationError(_("gamedays.service.display_name_club_required"))

    with transaction.atomic():
        team.display_name = new_value
        team.save(update_fields=["display_name"])
        changes = {
            "team": {"id": team.pk, "name": team.description},
            "display_name": {"old": old_value, "new": new_value},
        }
        for club in clubs:
            ClubHistoryService.record(
                actor=actor,
                action="updated",
                club=club,
                changes=changes,
                note=note,
            )
    return True
