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
counts them as linked or unlinked by ``Official.user`` (added in R2-2).

``audit_league`` only reads; its result holds ids and counts only, no names.
``apply_links`` (R2-6) writes the reviewed result to ``Person.user`` and nothing
else, and ``unlink_league`` is its reverse.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Set, Tuple

from django.apps import apps
from django.db import IntegrityError, transaction
from django.db.models import Q

MATCHED = "matched"
AMBIGUOUS = "ambiguous"
UNMATCHED = "unmatched"
STATUSES = (MATCHED, AMBIGUOUS, UNMATCHED)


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


def _official_links(league) -> Tuple[Tuple[int, ...], Tuple[int, ...]]:
    officials = apps.get_model("officials", "Official").objects
    rows = (
        officials.filter(_officials(league)).order_by("pk").values_list("pk", "user_id")
    )
    linked = tuple(pk for pk, user in rows if user is not None)
    unlinked = tuple(pk for pk, user in rows if user is None)
    return linked, unlinked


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
    linked, unlinked = _official_links(league)
    return IdentityAudit(
        league_id=league.pk,
        persons=persons,
        profiles=len(profiles),
        officials_linked=linked,
        officials_unlinked=unlinked,
    )


# --- R2-6: apply the reviewed result -------------------------------------------------


class LinksRefused(Exception):
    """The audit is not clean enough to apply; nothing was written."""


@dataclass(frozen=True)
class AppliedLinks:
    linked: Tuple[int, ...]  # people linked now
    kept: Tuple[int, ...]  # people already linked to the proposed user


def _person_model():
    return apps.get_model("gamedays", "Person")


def _clashes(proposed: Dict[int, int], rows) -> List[str]:
    """Links that ``Person.user`` (one-to-one) already holds otherwise."""
    found = []
    for person, user in rows:
        if person in proposed and user is not None and user != proposed[person]:
            found.append(f"person={person} holds user={user}")
        elif person not in proposed:
            # another person (another league, or off this roster) has the user
            found.append(f"user={user} held by person={person}")
    return found


def apply_links(audit: IdentityAudit) -> AppliedLinks:
    """Set ``Person.user`` for every matched person of ``audit`` (R2-6).

    Writes ``Person.user`` and nothing else. Refuses, writing nothing, while any
    person is ambiguous or a proposed link clashes with one already stored (the
    one-to-one rule, e.g. the same user matched in another league). Applying
    the same audit twice changes nothing. The check and the write are one
    transaction over locked rows, so a concurrent apply cannot slip in between.
    """
    ambiguous = len(audit.of(AMBIGUOUS))
    if ambiguous:
        raise LinksRefused(f"ambiguous={ambiguous}: resolve them before --apply")
    proposed = {match.person_id: match.user_id for match in audit.of(MATCHED)}
    if not proposed:
        return AppliedLinks((), ())
    Person = _person_model()
    try:
        with transaction.atomic():
            rows = list(
                Person.objects.select_for_update()
                .filter(Q(pk__in=proposed) | Q(user_id__in=proposed.values()))
                .values_list("pk", "user_id")
                .order_by("pk")
            )
            clashes = _clashes(proposed, rows)
            if clashes:
                raise LinksRefused("clashes: " + "; ".join(clashes))
            kept = tuple(pk for pk, user in rows if user is not None)
            todo = [
                Person(pk=pk, user_id=proposed[pk]) for pk, user in rows if user is None
            ]
            if todo:
                Person.objects.bulk_update(todo, ["user"])
    except IntegrityError as error:  # a link stored by a concurrent run
        raise LinksRefused(f"clashes: {error}") from error
    return AppliedLinks(tuple(p.pk for p in todo), kept)


def unlink_league(league) -> int:
    """The reverse of ``apply_links``: ``Person.user`` back to NULL for the league.

    Clears the link of every person on a roster of the league's teams
    (``derived:slt``); a person also on another league's roster loses the link
    there too, since ``Person.user`` is one field. Returns the number cleared.
    """
    people = apps.get_model("passcheck", "Playerlist").objects.filter(
        team__in=_teams(league)
    )
    return (
        _person_model()
        .objects.filter(pk__in=people.values("player__person_id"), user__isnull=False)
        .update(user=None)
    )
