"""Which ``UserProfile`` belongs to which ``Person`` in one league (R2-3, R7, R22).

R7 allows one mapping source for players: a ``UserProfile`` with a user, matched
to a ``Person`` on the roster of the profile's own team by first name, last name
and year of birth. The username is never compared (B8). The result is a
proposal for review; R2-6 applies it, and only while nothing is ambiguous.

A person is

- ``matched`` when exactly one ``UserProfile`` matches it, that profile matches
  no other person, and the profile's user is proposed for no other person;
- ``ambiguous`` when several ``UserProfile``\\ s match it (``UserProfile.user`` is
  a foreign key, so one user may hold several), when its profile matches several
  people, or when the profile's user would be linked to several people;
- ``unmatched`` otherwise.

``UserProfile`` names hold 20 characters and ``Person`` names 50 (C9), so a
longer ``Person`` name matches a profile name that equals its first 20
characters. Case and surrounding or repeated whitespace are ignored.

The league is the ``derived:slt`` scope of the tenancy matrix: the teams of the
league's ``SeasonLeagueTeam`` rows in any season. A user whose profiles sit in
two leagues is checked once per league; the one-to-one rule on ``Person.user``
(R2-2) catches a clash between leagues when the links are applied.

Officials cannot be matched (R7: ``external_id`` names a Moodle account, not a
Django user); their links come from R2-2's sign-in flow, so the audit only
counts them as linked or unlinked. Until ``Official.user`` exists (R2-2) every
official counts as unlinked and ``officials_linkable`` is false.

Nothing here writes; the result holds ids and counts only, no names.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Set, Tuple

from django.apps import apps
from django.core.exceptions import FieldDoesNotExist
from django.db.models import Q

MATCHED = "matched"
AMBIGUOUS = "ambiguous"
UNMATCHED = "unmatched"
STATUSES = (MATCHED, AMBIGUOUS, UNMATCHED)

# The field R2-2 adds to ``Official``; read only if it exists.
OFFICIAL_LINK_FIELD = "user"

_SPACES = re.compile(r"\s+")


@dataclass(frozen=True)
class PersonMatch:
    """One person on a roster of the league and the profiles that match it."""

    person_id: int
    status: str
    profile_ids: Tuple[int, ...]
    user_id: Optional[int] = None  # set when matched


@dataclass(frozen=True)
class IdentityAudit:
    league_id: int
    persons: Tuple[PersonMatch, ...]
    profiles: int  # UserProfiles with a user on the league's teams
    officials_linkable: bool
    officials_linked: Tuple[int, ...]
    officials_unlinked: Tuple[int, ...]

    def of(self, status: str) -> Tuple[PersonMatch, ...]:
        return tuple(match for match in self.persons if match.status == status)

    def counts(self) -> Dict[str, int]:
        found = {status: len(self.of(status)) for status in STATUSES}
        found["profiles"] = self.profiles
        found["officials_linked"] = len(self.officials_linked)
        found["officials_unlinked"] = len(self.officials_unlinked)
        return found


def _normal(value: Optional[str]) -> str:
    return _SPACES.sub(" ", (value or "").strip()).casefold()


def same_name(short: Optional[str], full: Optional[str], limit: int) -> bool:
    """``short`` (a ``UserProfile`` name, ``limit`` characters) names ``full``."""
    short = _normal(short)
    if not short:
        return False
    if short == _normal(full):
        return True
    # cut before normalising: casefold() turns "ß" into "ss" and would shift the cut
    stored = (full or "").strip()
    return len(stored) > limit and _normal(stored[:limit]) == short


def _teams(league):
    """The league's teams in any season (``derived:slt``), as a subquery."""
    through = apps.get_model("gamedays", "SeasonLeagueTeam").teams.through
    return through.objects.filter(seasonleagueteam__league=league).values("team_id")


def _officials(league) -> Q:
    """Officials signed up for or assigned to a gameday of the league (``assignment``)."""
    signups = apps.get_model("officials", "OfficialGamedaySignup").objects
    assigned = apps.get_model("gamedays", "GameOfficial").objects
    return Q(pk__in=signups.filter(gameday__league=league).values("official_id")) | Q(
        pk__in=assigned.filter(
            gameinfo__gameday__league=league, official__isnull=False
        ).values("official_id")
    )


def _roster(league) -> Dict[int, List[dict]]:
    """The people on each team's roster (current and past entries), by team id."""
    rows = (
        apps.get_model("passcheck", "Playerlist")
        .objects.filter(team__in=_teams(league))
        .values(
            "team_id",
            "player__person_id",
            "player__person__first_name",
            "player__person__last_name",
            "player__person__year_of_birth",
        )
        .distinct()
        .order_by()
    )
    by_team: Dict[int, Dict[int, dict]] = defaultdict(dict)
    for row in rows:
        by_team[row["team_id"]][row["player__person_id"]] = row
    return {team: list(people.values()) for team, people in by_team.items()}


def _profiles(league) -> List[dict]:
    # no username: R7 forbids it as an identity source
    return list(
        apps.get_model("gamedays", "UserProfile")
        .objects.filter(team__in=_teams(league), user__isnull=False)
        .values("pk", "team_id", "user_id", "firstname", "lastname", "birth_date")
        .order_by("pk")
    )


def _candidates(
    profile: dict, roster: Iterable[dict], limits: Tuple[int, int]
) -> Set[int]:
    born = profile["birth_date"]
    if born is None:
        return set()
    return {
        row["player__person_id"]
        for row in roster
        if row["player__person__year_of_birth"] == born.year
        and same_name(
            profile["firstname"], row["player__person__first_name"], limits[0]
        )
        and same_name(profile["lastname"], row["player__person__last_name"], limits[1])
    }


def _classify(
    person: int,
    matching: Set[int],
    people_of: Dict[int, Set[int]],
    user_of: Dict[int, int],
    people_of_user: Dict[int, Set[int]],
) -> PersonMatch:
    ids = tuple(sorted(matching))
    if not ids:
        return PersonMatch(person, UNMATCHED, ids)
    if len(ids) > 1:
        return PersonMatch(person, AMBIGUOUS, ids)
    profile = ids[0]
    user = user_of[profile]
    if len(people_of[profile]) > 1 or len(people_of_user[user]) > 1:
        return PersonMatch(person, AMBIGUOUS, ids)
    return PersonMatch(person, MATCHED, ids, user)


def _official_links(league) -> Tuple[bool, Tuple[int, ...], Tuple[int, ...]]:
    model = apps.get_model("officials", "Official")
    try:
        field = model._meta.get_field(OFFICIAL_LINK_FIELD)
    except FieldDoesNotExist:
        field = None
    officials = model.objects.filter(_officials(league)).order_by("pk")
    if field is None:
        return False, (), tuple(officials.values_list("pk", flat=True))
    rows = officials.values_list("pk", field.attname)
    linked = tuple(pk for pk, user in rows if user is not None)
    unlinked = tuple(pk for pk, user in rows if user is None)
    return True, linked, unlinked


def audit_league(league) -> IdentityAudit:
    """Match the league's people to its user profiles; reads only (three queries)."""
    fields = apps.get_model("gamedays", "UserProfile")._meta
    limits = (
        fields.get_field("firstname").max_length,
        fields.get_field("lastname").max_length,
    )
    roster = _roster(league)
    profiles = _profiles(league)

    people_of: Dict[int, Set[int]] = {}  # profile -> matching people
    profiles_of: Dict[int, Set[int]] = defaultdict(set)  # person -> profiles
    people_of_user: Dict[int, Set[int]] = defaultdict(set)
    user_of: Dict[int, int] = {}
    for profile in profiles:
        people = _candidates(profile, roster.get(profile["team_id"], ()), limits)
        people_of[profile["pk"]] = people
        user_of[profile["pk"]] = profile["user_id"]
        people_of_user[profile["user_id"]] |= people
        for person in people:
            profiles_of[person].add(profile["pk"])

    everyone = sorted(
        {row["player__person_id"] for rows in roster.values() for row in rows}
    )
    persons = tuple(
        _classify(person, profiles_of[person], people_of, user_of, people_of_user)
        for person in everyone
    )
    linkable, linked, unlinked = _official_links(league)
    return IdentityAudit(
        league_id=league.pk,
        persons=persons,
        profiles=len(profiles),
        officials_linkable=linkable,
        officials_linked=linked,
        officials_unlinked=unlinked,
    )
