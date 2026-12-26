"""What a league still lacks before its first matchday (issue #3423).

The pass check refuses to open without an eligibility rule and no table is
calculated without a league season configuration. Both live in consumer apps,
which answer through hooks: ``{league id: link to set it up, "" without one}``
for the leagues with a gap.
"""

from gamedays.service import league_table_hooks, passcheck_hooks

ELIGIBILITY_RULE = "eligibility_rule"
SEASON_CONFIG = "season_config"


def missing_setup(request, leagues, season) -> dict[int, list[dict]]:
    """``{league id: [{"kind", "url"}, ...]}``; two queries for any number."""
    leagues = list(leagues)
    if not leagues:
        return {}
    gaps = {}
    for kind, found in (
        (ELIGIBILITY_RULE, passcheck_hooks.eligibility_rule_gaps(request, leagues)),
        (
            SEASON_CONFIG,
            league_table_hooks.season_config_gaps(request, leagues, season),
        ),
    ):
        for league_id, url in found.items():
            gaps.setdefault(league_id, []).append({"kind": kind, "url": url})
    return gaps
