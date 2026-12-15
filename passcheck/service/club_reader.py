"""The club/eligibility half of ``core.roster_port``, implemented in passcheck.

``roster`` must not import ``passcheck`` (siblings in ``.importlinter``), but
the transfer classifier needs two of passcheck's facts: whether two teams are
one Verein (``TeamRelationship``) and whether an ``EligibilityRule`` allows an
upward move between two leagues. ``PasscheckConfig.ready`` registers this
reader, so roster asks the port and the boundary stays one-directional.

One query per call, batched over all requested ids: the classifier quotes many
transfers in one pass and the query count must not grow with the rows.
"""

from django.db.models import Q

from passcheck.models import EligibilityRule, TeamRelationship


def group_teams(team_ids, edges):
    """Union-find over ``(team, partner)`` edges: team id -> smallest id.

    Separated from the query so the chain/compression cases are testable with
    a hand-ordered edge list (the database's row order is not guaranteed).
    """
    parent = {team_id: team_id for team_id in team_ids}

    def find(team_id):
        root = team_id
        while parent[root] != root:
            root = parent[root]
        while parent[team_id] != root:
            parent[team_id], team_id = root, parent[team_id]
        return root

    def union(left, right):
        for team_id in (left, right):
            parent.setdefault(team_id, team_id)
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            # the smaller id wins, so the group key is stable
            low, high = sorted((left_root, right_root))
            parent[high] = low

    for team_id, partner_id in edges:
        if partner_id is not None:
            union(team_id, partner_id)
    return {team_id: find(team_id) for team_id in team_ids}


class PasscheckClubReader:
    def club_groups(self, team_ids):
        """Team id -> the smallest team id of its Verein relationship group."""
        ids = set(team_ids)
        edges = TeamRelationship.objects.filter(
            Q(team_id__in=ids) | Q(additional_teams__id__in=ids)
        ).values_list("team_id", "additional_teams__id")
        return group_teams(ids, edges)

    def upward_pairs(self, from_league_ids, to_league_ids):
        """``(lower, higher)`` league pairs a rule allows: eligible_in -> league."""
        return set(
            EligibilityRule.objects.filter(
                league_id__in=to_league_ids, eligible_in__id__in=from_league_ids
            ).values_list("eligible_in__id", "league_id")
        )
