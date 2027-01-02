from django.db import models
from django.utils.translation import gettext_lazy as _


class TeamCategory(models.TextChoices):
    """The age/gender class of a team, shown as the badge next to its club.

    ``Team.description`` stays the full, unique team name (it is the Moodle
    matching key); the category is the structured part a fan-facing surface
    may show next to the club name.
    """

    ADULTS = "adults", _("gamedays.models.team_category_adults")
    WOMEN = "women", _("gamedays.models.team_category_women")
    YOUTH_U11 = "u11", _("gamedays.models.team_category_u11")
    YOUTH_U13 = "u13", _("gamedays.models.team_category_u13")
    YOUTH_U15 = "u15", _("gamedays.models.team_category_u15")
    YOUTH_U17 = "u17", _("gamedays.models.team_category_u17")
    YOUTH_U19 = "u19", _("gamedays.models.team_category_u19")


CLUB_HISTORY_ACTIONS = [
    ("created", _("gamedays.models.club_history_action_created")),
    ("updated", _("gamedays.models.club_history_action_updated")),
    (
        "referee_reassigned",
        _("gamedays.models.club_history_action_referee_reassigned"),
    ),
    (
        "sg_member_added",
        _("gamedays.models.club_history_action_sg_member_added"),
    ),
    (
        "sg_member_removed",
        _("gamedays.models.club_history_action_sg_member_removed"),
    ),
    ("team_added", _("gamedays.models.club_history_action_team_added")),
    ("team_removed", _("gamedays.models.club_history_action_team_removed")),
    ("renamed", _("gamedays.models.club_history_action_renamed")),
]

ASSOCIATION_HISTORY_ACTIONS = [
    ("created", _("gamedays.models.association_history_action_created")),
    ("updated", _("gamedays.models.association_history_action_updated")),
    (
        "parent_changed",
        _("gamedays.models.association_history_action_parent_changed"),
    ),
]

LEAGUE_GAMEDAY_DETAIL = "league-gameday-detail"
LEAGUE_GAMEDAY_GAME_DETAIL = "league-gameday-game-detail"
LEAGUE_GAMEDAY_LIST = "league-gameday-list"
LEAGUE_GAMEDAY_LEAGUE_STATISTICS = "league-gameday-statistics"
LEAGUE_GAMEDAY_LIST_AND_YEAR = "league-gameday-list-and-year"
LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE = "league-gameday-list-and-year-and-league"
LEAGUE_GAMEDAY_CREATE = "league-gameday-create"
LEAGUE_GAMEDAY_CREATE_CHOOSER = "league-gameday-create-chooser"
LEAGUE_GAMEDAY_DELETE = "league-gameday-delete"
LEAGUE_GAMEDAY_UPDATE = "league-gameday-update"
LEAGUE_GAMEDAY_GAMEINFOS_UPDATE = "league-gameday-gameinfos-update"
LEAGUE_GAMEDAY_GAMEINFOS_DELETE = "league-gameday-gameinfos-delete"
LEAGUE_GAMEDAY_GAMEINFOS_WIZARD = "league-gameday-gameinfos-wizard"
LEAGUE_GAMEDAY_APPLY = "league-gameday-apply"
LEAGUE_GAMEDAY_APPLY_LINK = "league-gameday-apply-link"
LEAGUE_GAMEDAY_APPLICATIONS = "league-gameday-applications"
LEAGUE_SEASON_LIST = "league-season-list"
LEAGUE_SEASON_CREATE = "league-season-create"
LEAGUE_SEASON_UPDATE = "league-season-update"
LEAGUE_SEASON_LEAGUE_SETUP = "league-season-league-setup"
LEAGUE_SEASON_LEAGUE_COPY = "league-season-league-copy"
LEAGUE_SEASON_LEAGUE_ASSIGN = "league-season-league-assign"
LEAGUE_TOURNAMENT_DETAIL = "league-tournament-detail"
FLAGFUN_INDEX = "flagfun-index"
FLAGFUN_CREATE = "flagfun-create"
FLAGFUN_EDIT = "flagfun-edit"
FLAGFUN_WITHDRAW = "flagfun-withdraw"
FLAGFUN_ASSOCIATION = "flagfun-association"
FLAGFUN_AUTOCOMPLETE_TEAMS = "flagfun-autocomplete-teams"
API_GAMEDAY_WHISTLEGAMES = "api-gameday-whistlegames"
API_GAMEDAY_LIST = "api-gameday-list"
API_GAMELOG = "api-gamelog"
API_CONFIG_SCORECARD_PENALTIES = "api-config-scorecard-penalties"
API_CONFIG_SCORECARD_RULES = "api-config-scorecard-rules"
API_GAME_POSSESSION = "api-game-possession"
API_GAME_SCORE = "api-game-score"
API_GAME_FINALIZE = "api-game-finalize"
API_GAME_HALFTIME = "api-game-halftime"
API_GAME_OFFICIALS = "api-game-officials"
API_GAME_SETUP = "api-game-setup"
API_GAME_DEVICE = "api-game-device"
