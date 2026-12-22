"""A league/season without a config renders an empty table, not an error."""

from league_table.service.league_table_service import LeagueTableService


def test_get_standing_without_a_league_season_config_returns_an_empty_table():
    table = LeagueTableService(None).get_standing()

    assert table.empty
    assert list(table.columns) == ["standing"]
    assert table["standing"].tolist() == []
