"""URL names for the roster surface.

They live in their own module so ``urls.py`` and ``views.py`` can both use them
without importing each other (the views reverse by name).
"""

ROSTER_APP = "roster-app-view"

ROSTER_PLAYER_GAMES_LIST = "roster-player-games-list"
ROSTER_PLAYER_DETAIL = "roster-player-detail"
ROSTER_PLAYER_DETAIL_SEASON = "roster-player-detail-season"
ROSTER_PLAYER_CREATE = "roster-player-create"
ROSTER_LIST = "roster-list"
ROSTER_LIST_FOR_SEASON = "roster-list-for-season"
ROSTER_LIST_FOR_YEAR = "roster-list-for-year"
ROSTER_CARRYOVER = "roster-carryover"
ROSTER_IMPORT = "roster-import"
ROSTER_PLAYER_UPDATE = "roster-player-update"
ROSTER_PLAYER_DELETE = "roster-player-delete"
ROSTER_PLAYER_LEAVE = "roster-player-leave"
ROSTER_PLAYER_REACTIVATE = "roster-player-reactivate"
ROSTER_PLAYER_HISTORY = "roster-player-history"
ROSTER_PLAYER_TRANSFER = "roster-player-transfer"
ROSTER_TRANSFER_LIST = "roster-transfer-list"
ROSTER_TRANSFER_STATUS = "roster-transfer-status"
ROSTER_BAN_CREATE = "roster-ban-create"
ROSTER_PASS_NUMBER = "roster-pass-number"
ROSTER_PASS_NUMBER_LIST = "roster-pass-number-list"
ROSTER_PASS_NUMBER_STATUS = "roster-pass-number-status"
ROSTER_PASS_NUMBER_DECIDE = "roster-pass-number-decide"
ROSTER_BAN_OVERRIDE = "roster-ban-override"
ROSTER_BAN_LIFT = "roster-ban-lift"
ROSTER_TEAM_NOT_EXISTENT = "roster-team-not-existent"
ROSTER_LIST_FOR_ALL_TEAMS = "roster-list-for-all-teams"
