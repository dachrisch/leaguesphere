"""Fan-facing team display names (#3267).

The single resolution rule for fan surfaces:

    Team.display_name -> Club.display_name -> Club.name

with the team description as the fallback for a team without a club and for a
Spielgemeinschaft (which keeps its own identity, never a member club's brand)
or a playoff placeholder ("Gewinner SF1"), whose shared ``dummy`` club is no
brand at all.
When two teams in the same view or game resolve to the same base name, the
resolver appends a distinguishing category badge (when every member of the
duplicate group has a distinct category) or a stable Roman suffix derived
from the team primary key. Every member of a collision carries a suffix so
none is left as the bare parent brand, and a team's suffix does not depend on
the order or presence of its peers.

The resolver is pure and query-free: callers must load ``club`` (usually via
``select_related``) before passing teams in. It never parses brands out of
free-text names; a brand is only ever an explicit ``display_name``.
"""

from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from gamedays.constants import TeamCategory

DISPLAY_NAME_MAX_LENGTH = 255


def normalize_display_name(value, field="display_name") -> str:
    """Strip a display name and enforce the shared maximum length."""
    cleaned = (value or "").strip()
    if len(cleaned) > DISPLAY_NAME_MAX_LENGTH:
        raise ValidationError(
            {
                field: _("gamedays.models.display_name_too_long")
                % {"max": DISPLAY_NAME_MAX_LENGTH}
            }
        )
    return cleaned


def team_display_label(team) -> str:
    """The team's own label: explicit ``display_name``, else ``description``."""
    return (getattr(team, "display_name", "") or "").strip() or (
        getattr(team, "description", "") or ""
    )


def club_brand(club) -> str:
    """A club's fan-facing brand: its display name, else the legal name."""
    return (club.display_name or "").strip() or club.name


def _keeps_own_name(team) -> bool:
    """SG, clubless and placeholder teams are never named after a club."""
    # Imported late: the club model imports this module.
    from gamedays.models.club import is_dummy_club

    return (
        getattr(team, "is_sg", False)
        or not getattr(team, "club_id", None)
        or is_dummy_club(getattr(team, "club", None))
    )


def fan_base_name(team) -> str:
    """The base fan display before same-view disambiguation.

    ``Team.display_name`` wins; an SG, clubless or placeholder team keeps its
    own description; otherwise the club's display name, then the legal club
    name.
    """
    explicit = (getattr(team, "display_name", "") or "").strip()
    if explicit:
        return explicit
    club = None if _keeps_own_name(team) else getattr(team, "club", None)
    if club is not None:
        brand = (getattr(club, "display_name", "") or "").strip() or club.name
        if brand:
            return brand
    return team.description


def _category_label(category: str) -> str:
    if not category:
        return ""
    return str(dict(TeamCategory.choices).get(category, ""))


def _roman(number: int) -> str:
    if not 0 < number < 4000:
        return str(number)
    values = (
        (1000, "M"),
        (900, "CM"),
        (500, "D"),
        (400, "CD"),
        (100, "C"),
        (90, "XC"),
        (50, "L"),
        (40, "XL"),
        (10, "X"),
        (9, "IX"),
        (5, "V"),
        (4, "IV"),
        (1, "I"),
    )
    parts = []
    for value, numeral in values:
        while number >= value:
            parts.append(numeral)
            number -= value
    return "".join(parts)


def _append_badge(name: str, badge: str) -> str:
    if not badge or name.casefold().endswith(badge.casefold()):
        return name
    return f"{name} {badge}"


@dataclass(frozen=True)
class FanDisplay:
    """One team's resolved fan display.

    ``name`` is the resolved base brand, ``category`` the raw category value
    whose badge disambiguates a duplicate group (or ``""``), and ``suffix``
    the stable Roman suffix when badges cannot distinguish the teams.
    """

    name: str
    category: str = ""
    suffix: str = ""

    @property
    def badge(self) -> str:
        return _category_label(self.category)

    @property
    def full_name(self) -> str:
        parts = [_append_badge(self.name, self.badge)]
        if self.suffix:
            parts.append(self.suffix)
        return " ".join(part for part in parts if part).strip()


def _default_group_badge(team) -> str:
    """The badge a single club team carries without a collision.

    A team with an explicit brand override or a clubless/SG/placeholder team
    already names itself; a club-derived base shows its category badge (the
    #3254 behaviour, e.g. "Augsburg Centurions U13").
    """
    if (getattr(team, "display_name", "") or "").strip():
        return ""
    if _keeps_own_name(team):
        return ""
    return getattr(team, "category", "") or ""


def _disambiguated_group(teams):
    """Resolve one group of teams whose base names collide."""
    labels = {}
    for team in teams:
        category = getattr(team, "category", "") or ""
        label = _category_label(category)
        if not category or not label:
            labels = None
            break
        # A badge that repeats the base name cannot distinguish the teams.
        base = fan_base_name(team)
        if _append_badge(base, label).casefold() == base.casefold():
            labels = None
            break
        labels[team.pk] = (category, label)
    if labels is not None and len(
        {label.casefold() for _, label in labels.values()}
    ) == len(teams):
        return [
            FanDisplay(
                name=fan_base_name(team),
                category=labels[team.pk][0],
            )
            for team in teams
        ]

    resolved = {
        team.pk: FanDisplay(
            name=fan_base_name(team),
            suffix=_roman(team.pk),
        )
        for team in teams
    }
    return [resolved[team.pk] for team in teams]


def resolve_fan_displays(teams) -> dict[int, FanDisplay]:
    """Resolve fan displays for the teams of one view/game, keyed by team pk.

    Duplicate detection is case-insensitive on the base name and spans every
    team passed in, so two teams of one club playing each other both get the
    category badge (or a deterministic suffix) instead of one ambiguous name.
    """
    team_list = []
    seen = set()
    for team in teams or ():
        pk = getattr(team, "pk", None)
        if pk is None or pk in seen:
            continue
        seen.add(pk)
        team_list.append(team)

    groups: dict[str, list] = {}
    for team in team_list:
        base = fan_base_name(team)
        groups.setdefault(base.strip().casefold(), []).append(team)

    resolved: dict[int, FanDisplay] = {}
    for group in groups.values():
        if len(group) == 1:
            team = group[0]
            resolved[team.pk] = FanDisplay(
                name=fan_base_name(team),
                category=_default_group_badge(team),
            )
            continue
        for team, display in zip(group, _disambiguated_group(group)):
            resolved[team.pk] = display
    return resolved


def resolve_fan_display(team) -> FanDisplay:
    """Resolve one team in isolation (no duplicate context, so no badge)."""
    return resolve_fan_displays([team]).get(
        getattr(team, "pk", None), FanDisplay(name=fan_base_name(team))
    )
