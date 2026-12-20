"""The club/eligibility half of ``core.roster_port``, implemented in passcheck.

``roster`` must not import ``passcheck`` (siblings in ``.importlinter``), but
the transfer classifier needs two facts: which teams belong to one Verein, and
whether an ``EligibilityRule`` allows an upward move between two leagues.
``Team.club`` (gamedays) owns the Verein membership now; ``EligibilityRule``
stays passcheck's. ``PasscheckConfig.ready`` registers this reader, so roster
asks the port and the boundary stays one-directional.

One query per call, batched over all requested ids: the classifier quotes many
transfers in one pass and the query count must not grow with the rows.
"""

from gamedays.models import Team
from passcheck.models import EligibilityRule


def group_by_club(team_ids, club_by_team):
    """Union teams by club: team id -> the smallest team id of its group.

    The club id is only the internal grouping key, never the answer: a club id
    can equal an unrelated team id, and the port's contract stays "smallest
    team id of the group" (so a key never collides across groups). A team
    without a club is its own group, exactly as it was before clubs existed.

    Separated from the query so the grouping is testable with a hand-ordered
    mapping (the database's row order is not guaranteed).
    """
    members = {}
    for team_id in team_ids:
        club_id = club_by_team.get(team_id)
        key = ("club", club_id) if club_id is not None else ("team", team_id)
        members.setdefault(key, []).append(team_id)
    groups = {}
    for ids in members.values():
        smallest = min(ids)
        for team_id in ids:
            groups[team_id] = smallest
    return groups


class PasscheckClubReader:
    def club_groups(self, team_ids):
        """Team id -> the smallest team id of its club group."""
        ids = set(team_ids)
        club_by_team = dict(
            Team.objects.filter(pk__in=ids).values_list("pk", "club_id")
        )
        return group_by_club(ids, club_by_team)

    def upward_pairs(self, from_league_ids, to_league_ids):
        """``(lower, higher)`` league pairs a rule allows: eligible_in -> league."""
        return set(
            EligibilityRule.objects.filter(
                league_id__in=to_league_ids, eligible_in__id__in=from_league_ids
            ).values_list("eligible_in__id", "league_id")
        )
