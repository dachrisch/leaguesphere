"""Unit branches of the jersey validation (#3199).

The API tests cover the rule end to end; these cover the shapes that a real
game rarely reaches (a marker, a side without a team, a malformed legacy
entry, one confirmed and one unconfirmed team in the same submission) without
a database.
"""

from types import SimpleNamespace

from gamedays.service import jersey_validation


def value(side="home", player=None, payload=None):
    return SimpleNamespace(side=side, player=player, payload=payload or {})


def test_event_claims_reads_players_quarterbacks_and_defenders(monkeypatch):
    monkeypatch.setattr(
        jersey_validation, "team_ids_by_side", lambda game: {"home": 1, "away": 2}
    )

    claims = list(
        jersey_validation.event_claims(
            object(),
            [
                value(side=None),  # a period marker names no team
                value(player=7),
                value(player=8, payload={"qb": 9}),
                value(payload={"defense": {"player": 12}}),
                # bool is an int in Python, and True is no jersey.
                value(payload={"defense": {"player": True}}),
                value(payload={"defense": "not a dict"}),
            ],
        )
    )

    assert claims == [(1, 7), (1, 8), (1, 9), (2, 12)]


def test_event_claims_skips_a_side_without_a_team(monkeypatch):
    monkeypatch.setattr(jersey_validation, "team_ids_by_side", lambda game: {"home": 1})

    assert (
        list(jersey_validation.event_claims(object(), [value(side="away", player=7)]))
        == []
    )


def test_legacy_claims_skip_malformed_entries():
    entries = [
        None,
        "not a dict",
        {"player": 7},
        {"player": "abc"},  # coerced to no jersey
        {"player": "8"},
    ]

    assert list(jersey_validation.claims_from_legacy(entries, 1)) == [(1, 7), (1, 8)]


def test_validate_skips_unconfirmed_named_teams(monkeypatch):
    class NoNames:
        def filter(self, **kwargs):
            return self

        def values_list(self, *args):
            return self

        def order_by(self, *args):
            return []

    monkeypatch.setattr(
        jersey_validation,
        "Gameresult",
        SimpleNamespace(objects=NoNames()),
    )
    monkeypatch.setattr(
        jersey_validation.passcheck_hooks,
        "verified_team_ids",
        lambda gameday_id, team_ids: {1},
    )
    monkeypatch.setattr(
        jersey_validation.roster_hooks,
        "roster_rows",
        lambda gameday_id, team_ids, joined_before: [
            SimpleNamespace(playerlist=SimpleNamespace(team_id=1), gameday_jersey=7)
        ],
    )
    game = SimpleNamespace(gameday_id=1, gameday=SimpleNamespace(date=None))

    # Team 2 is named but not confirmed: no snapshot check for it.
    jersey_validation.validate_jerseys(game, [(1, 7), (2, 99)])
