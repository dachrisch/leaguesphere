"""The tenancy matrix as test parameters (R5-4).

The suite reads ``scripts/tenancy_matrix.txt`` through the same parser the CI
coverage guard uses, so a grammar change cannot silently make the isolation
suite test nothing.
"""

from access.tests.isolation.matrix import (
    MATRIX,
    Row,
    league_rows,
    non_public_rows,
    rows,
    skipped_rows,
)


def test_every_matrix_row_is_read():
    parsed = rows()
    lines = [
        line
        for line in MATRIX.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert len(parsed) == len(lines)
    assert all(isinstance(row, Row) for row in parsed)


def test_the_known_shape_of_the_matrix():
    by_label = {row.label: row for row in rows()}
    assert by_label["gamedays.Gameday"].visibility == "mixed:status"
    assert by_label["gamedays.Gameday"].tenant == "league"
    assert by_label["gamedays.League"].visibility == "public"
    assert by_label["passcheck.Player"].tenant == "derived:slt"
    assert by_label["journey.Journey"].tenant == "global"


def test_non_public_drops_the_public_rows():
    non_public = non_public_rows()
    labels = {row.label for row in non_public}
    assert "gamedays.Gameday" in labels  # mixed counts as non-public
    assert "gamedays.League" not in labels
    assert all(row.visibility != "public" for row in non_public)


def test_league_rows_keep_only_tenant_scoped_rows():
    labels = {row.label for row in league_rows()}
    assert "gamedays.Gameday" in labels
    assert "passcheck.Player" in labels
    # platform-scoped rows have no league to isolate
    assert "journey.Journey" not in labels
    assert "league_manager.ChatMessage" not in labels


def test_skipped_rows_name_a_reason():
    skipped = skipped_rows()
    assert skipped, "the matrix has platform-scoped rows"
    assert not (set(skipped) & {row.label for row in league_rows()})
    assert all(skipped.values())


def test_a_global_non_public_row_is_reported_as_platform_scoped():
    assert "platform" in skipped_rows()["journey.Journey"].lower()
