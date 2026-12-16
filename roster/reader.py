"""The ``core.roster_port`` implementation: roster's services, in process.

Registered from :class:`roster.apps.RosterConfig.ready`. Passcheck calls the port
and never this module, so the two apps stay independent siblings.
"""

from roster.service.roster_service import RosterService


class RosterReader:
    def roster_for_gameday(
        self, team_id, gameday_id, count_league_ids=(), on_date=None
    ):
        return RosterService().roster_for_gameday(
            team_id, gameday_id, count_league_ids=count_league_ids, on_date=on_date
        )

    def player_gamedays(self, player_id):
        return RosterService().player_gamedays(player_id)

    def active_bans(self, team_id, on_date, player_ids=None):
        return RosterService().active_bans(team_id, on_date, player_ids)

    def set_gameday_selection(self, team_ids, gameday_id, selections, actor=None):
        RosterService().set_gameday_selection(
            team_ids, gameday_id, selections, actor=actor
        )

    def set_sideline_presence(self, team_ids, gameday_id, entries):
        RosterService().set_sideline_presence(team_ids, gameday_id, entries)
