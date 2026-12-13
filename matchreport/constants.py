MATCHREPORT_GAMEDAY_LIST = "matchreport-gameday-list"
MATCHREPORT_GAMEDAY_LEAGUE_STATISTICS = "matchreport-gameday-statistics"
MATCHREPORT_GAMEDAY_LIST_AND_YEAR = "matchreport-gameday-list-and-year"
MATCHREPORT_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE = (
    "matchreport-gameday-list-and-year-and-league"
)
MATCHREPORT_GAMEDAY_DETAIL = "matchreport-gameday-detail"
MATCHREPORT_GAME_DETAIL = "matchreport-game-detail"
MATCHREPORT_GAMEDAY_PRINT = "matchreport-gameday-print"
MATCHREPORT_GAME_PRINT = "matchreport-game-print"
MATCHREPORT_GAMEDAY_PASSCHECK_DOWNLOAD = "matchreport-gameday-passcheck-download"
MATCHREPORT_GAMEDAY_LIST_CSV_DOWNLOAD = "matchreport-gameday-list-csv-download"
MATCHREPORT_GAMEDAY_LIST_CSV_DOWNLOAD_AND_LEAGUE = (
    "matchreport-gameday-list-csv-download-and-league"
)

# Pandas .to_html() kwargs for the officials and penalty tables of
# MachtreportModelWrapper.get_gameday_match_report(), as used by
# matchreport/service/officiated_games_service.py.
REPORT_TABLE_RENDER_CONFIG = {
    "index": False,
    "classes": [
        "table",
        "table-hover",
        "table-condensed",
        "table-responsive",
        "text-center",
    ],
    "border": 0,
    "justify": "center",
    "escape": False,
    "table_id": "schedule",
    # Several columns (officials Lizenz/Lizenznummer) use None to mean an
    # intentionally blank cell. Without an explicit na_rep, pandas'
    # to_html() default turns that into the literal text "NaN" (or, when a
    # whole column is None, the literal word "None") - render both as an
    # actual blank cell instead.
    "na_rep": "",
}

# Display order of the officials of a game; other positions come last.
POSITION_ORDER = {
    "Referee": 0,
    "Down Judge": 1,
    "Field Judge": 2,
    "Side Judge": 3,
    "Scorecard Judge": 4,
}

# Smallest number of rows of a printed roster: a team with fewer players gets empty
# ones to fill in. Not a limit, leagues may allow more players and all are printed.
PRINT_ROSTER_ROWS = 15
