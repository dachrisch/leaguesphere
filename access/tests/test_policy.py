"""The kernel matrix: presets x actions (requirements 3.4, R65-R67, D17-D19, D30-D37)."""

import pytest
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase

from access import actions as catalogue
from access.models import SYSTEM
from access.policy import can, scopes_for
from access.tests.world import World
from core.authz import ANONYMOUS, Actor, Scopes
from gamedays.models import Gameday, Gameinfo, Season, SeasonLeagueTeam, Team
from core.authz import can as port_can
from core.authz import scopes_for as port_scopes


def cases(w):
    """Every catalogued grantable action against the objects it is about."""
    return {
        "gameday.read_draft": dict(obj=w.draft),
        "gameday.create": dict(league=w.a),
        "gameday.edit": dict(obj=w.gd),
        "team.manage": dict(obj=w.x),
        "club.manage": dict(obj=w.club_a),
        "template.share": dict(league=w.a),
        "template.share_global": dict(),
        "team.create_mock": dict(),
        "matchreport.read": dict(obj=w.gd),
        "league.overview": dict(league=w.a),
        "analytics.read": dict(),
        "dbaccess.request": dict(),
        "game.score": dict(obj=w.g1),
        "game.assign_officials": dict(obj=w.g1),
        "game.release_lock": dict(obj=w.g1),
        "roster.read": dict(obj=w.x),
        "roster.edit": dict(obj=w.x),
        "transfer.approve": dict(obj=w.x),
        "passcheck.read": dict(obj=w.g1),
        "passcheck.run": dict(obj=w.g1),
        "officials.assign": dict(obj=w.gd),
        "officials.read_unmasked": dict(obj=w.g1),
        "officials.manage": dict(league=w.a),
        "league.configure": dict(league=w.a),
        "league.create": dict(),
        "platform.configure": dict(),
        "people.manage": dict(obj=w.x),
        "flagfun.register": dict(obj=w.x),
        "flagfun.manage": dict(obj=w.association),
        "association.manage": dict(obj=w.association),
    }


class KernelTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def allowed(self, actor, **only):
        w = self.w
        return {
            key
            for key, kw in cases(w).items()
            if can(w.fresh(actor), key, kw.get("obj"), kw.get("league"))
        }

    # --- presets x actions ---------------------------------------------------
    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_system_admin_holds_everything(self):
        actor = self.w.user_with("sa", preset="SYSTEM_ADMIN")
        assert self.allowed(actor) == set(catalogue.GRANTABLE_ACTIONS)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_league_admin_of_a(self):
        actor = self.w.user_with("la", preset="LEAGUE_ADMIN", league=self.w.a)
        assert self.allowed(actor) == set(catalogue.PRESETS["LEAGUE_ADMIN"].actions)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_league_admin_is_denied_in_another_league(self):
        w = self.w
        actor = w.user_with("la", preset="LEAGUE_ADMIN", league=w.b)
        assert self.allowed(actor) == set()
        assert not can(actor, "game.score", w.g1)
        assert can(w.fresh(actor), "game.score", w.g_b)
        assert not can(w.fresh(actor), "team.manage", w.x)
        assert can(w.fresh(actor), "team.manage", w.z)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_team_manager_of_the_officiating_team(self):
        actor = self.w.user_with("tm", preset="TEAM_MANAGER", team=self.w.x)
        assert self.allowed(actor) == set(catalogue.PRESETS["TEAM_MANAGER"].actions)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_scorekeeper_only_scores_and_runs_the_pass_check(self):
        actor = self.w.user_with("sk", preset="SCOREKEEPER", team=self.w.x)
        assert self.allowed(actor) == {
            "game.score",
            "game.assign_officials",
            "passcheck.read",
            "passcheck.run",
        }

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_officials_coordinator(self):
        actor = self.w.user_with("oc", preset="OFFICIALS_COORDINATOR")
        assert self.allowed(actor) == {"officials.manage", "officials.read_unmasked"}

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_single_action_grant_equals_the_same_action_from_a_preset(self):
        w = self.w
        single = w.user_with("one", action="game.score", team=w.x)
        preset = w.user_with("tm", preset="TEAM_MANAGER", team=w.x)
        for game in (w.g1, w.g2, w.g_other, w.g_b):
            assert can(w.fresh(single), "game.score", game) == can(
                w.fresh(preset), "game.score", game
            )
        assert self.allowed(single) == {"game.score"}

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_a_single_league_action_grant(self):
        w = self.w
        actor = w.user_with("e", action="gameday.edit", league=w.a)
        assert can(actor, "gameday.edit", w.gd)
        assert not can(w.fresh(actor), "gameday.edit", w.gd_b)
        assert not can(w.fresh(actor), "gameday.create", league=w.a)

    # --- objects, not roles (D19, R65) --------------------------------------
    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_tm_of_x_is_denied_on_y_in_the_same_league(self):
        w = self.w
        actor = w.user_with("tm", preset="TEAM_MANAGER", team=w.x)
        for action in (
            "roster.read",
            "roster.edit",
            "transfer.approve",
            "people.manage",
        ):
            assert can(w.fresh(actor), action, w.x)
            assert not can(w.fresh(actor), action, w.y)
            assert not can(w.fresh(actor), action, w.z)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_officiating_tm_and_scorekeeper_score_that_game_only(self):
        w = self.w
        for preset in ("TEAM_MANAGER", "SCOREKEEPER"):
            actor = w.user_with(f"u-{preset}", preset=preset, team=w.x)
            assert can(w.fresh(actor), "game.score", w.g1)
            assert can(
                w.fresh(actor), "game.score", w.g_other
            )  # X officiates there too
            # X plays in g2 and g_b: it scores them as a team playing that gameday (D46)
            assert can(w.fresh(actor), "game.score", w.g2)
            assert can(w.fresh(actor), "game.score", w.g_b)
            # but not a game of a gameday where X has no game at all
            quiet = w.game(w.gameday(w.a, Gameday.STATUS_PUBLISHED), w.y, (w.y,))
            assert not can(w.fresh(actor), "game.score", quiet)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_a_team_officiating_in_another_league_still_scores(self):
        w = self.w
        actor = w.user_with("tmz", preset="TEAM_MANAGER", team=w.z)
        assert can(actor, "game.score", w.g_b)  # Z officiates in its own league
        assert can(w.fresh(actor), "passcheck.run", w.g_b)
        # X officiating a game of league B (a youth league, D27) is still X's game
        foreign = w.game(w.gd_b, officials=w.x, plays=(w.y, w.z))
        tmx = w.user_with("tmx", preset="TEAM_MANAGER", team=w.x)
        assert can(tmx, "game.score", foreign)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_tm_sees_official_names_of_games_it_plays_or_officiates(self):
        w = self.w
        tm = w.user_with("tm", preset="TEAM_MANAGER", team=w.x)
        assert can(w.fresh(tm), "officials.read_unmasked", w.g1)  # officiates
        assert can(w.fresh(tm), "officials.read_unmasked", w.g2)  # plays
        assert can(w.fresh(tm), "officials.read_unmasked", w.x)  # own team
        assert not can(w.fresh(tm), "officials.read_unmasked", w.y)
        stranger = w.game(w.gd, officials=w.y, plays=(w.y, w.z))
        assert not can(w.fresh(tm), "officials.read_unmasked", stranger)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_rights_over_a_team_only_in_its_current_league(self):
        w = self.w
        # a team that moved: SLT of an older season in league B
        older = Season.objects.create(name="2020")
        row = SeasonLeagueTeam.objects.create(season=older, league=w.b)
        row.teams.add(w.x)
        la_b = w.user_with("lab", preset="LEAGUE_ADMIN", league=w.b)
        tm = w.user_with("tmx", preset="TEAM_MANAGER", team=w.x)
        assert not can(w.fresh(la_b), "team.manage", w.x)  # not B's team any more
        assert can(w.fresh(tm), "roster.edit", w.x, league=w.a)
        assert not can(w.fresh(tm), "roster.edit", w.x, league=w.b)  # old league

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_league_admin_may_score_games_of_their_league(self):
        w = self.w
        la = w.user_with("la", preset="LEAGUE_ADMIN", league=w.a)
        assert can(la, "game.score", w.g2)
        assert not can(w.fresh(la), "game.score", w.g_b)

    # --- derived: referee (D30, D43) ----------------------------------------
    def referee(self):
        return Actor(official_id=self.w.official.pk)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_signed_up_referee_may_score_and_run_pass_check_on_that_gameday_only(self):
        w = self.w
        w.signup(w.gd)
        for action in (
            "game.score",
            "passcheck.read",
            "passcheck.run",
            "game.assign_officials",
        ):
            for game in (w.g1, w.g2):
                assert can(self.referee(), action, game), (action, game)
            assert not can(self.referee(), action, w.g_other)
            assert not can(self.referee(), action, w.g_b)
        assert can(self.referee(), "passcheck.run", w.gd)  # list the games to check
        assert not can(self.referee(), "gameday.edit", w.gd)
        assert not can(self.referee(), "roster.edit", w.x)
        assert not can(self.referee(), "game.release_lock", w.g1)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_signup_after_the_gameday_grants_nothing_and_on_the_day_does(self):
        w = self.w
        w.signup(w.gd, on_time=False)
        assert not can(self.referee(), "game.score", w.g1)
        from officials.models import OfficialGamedaySignup

        OfficialGamedaySignup.objects.all().delete()
        w.signup(w.gd, on_time=True)
        assert can(self.referee(), "game.score", w.g1)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_game_official_row_or_name_claim_gives_no_rights(self):
        w = self.w
        from gamedays.models import GameOfficial

        GameOfficial.objects.create(gameinfo=w.g1, official=w.official)
        assert not can(self.referee(), "game.score", w.g1)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_removed_signup_ends_the_rights_on_the_next_request(self):
        w = self.w
        row = w.signup(w.gd)
        assert can(self.referee(), "game.score", w.g1)
        row.delete()
        assert not can(self.referee(), "game.score", w.g1)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_referee_with_a_user_combines_both(self):
        w = self.w
        w.signup(w.gd)
        user = w.user_with("both", preset="TEAM_MANAGER", team=w.x)
        both = Actor(user=user.user, official_id=w.official.pk)
        assert can(both, "game.score", w.g2)  # signup
        assert can(w.fresh(both), "roster.edit", w.x)  # grant

    # --- derived: author (D36) ----------------------------------------------
    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_author_edits_and_reads_their_own_gameday_only(self):
        w = self.w
        other = w.gameday(w.a, "DRAFT")
        other.author = w.author.__class__.objects.create_user("else")
        other.save()
        author = Actor(user=w.author)
        for action in ("gameday.edit", "gameday.read_draft"):
            assert can(w.fresh(author), action, w.gd)
            assert can(w.fresh(author), action, w.g1)  # a game of it
            assert not can(w.fresh(author), action, other)
        assert not can(w.fresh(author), "gameday.create", league=w.a)
        assert not can(w.fresh(author), "game.score", w.g1)
        assert not can(w.fresh(author), "team.manage", w.x)

    # --- public reads and anonymous -----------------------------------------
    def test_public_reads_short_circuit_without_a_query(self):
        w = self.w
        with self.assertNumQueries(0):
            assert can(ANONYMOUS, "gameday.read", w.gd)
            assert can(ANONYMOUS, "standings.read")
            assert can(ANONYMOUS, "gameday.read")

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_draft_is_not_public(self):
        w = self.w
        assert not can(ANONYMOUS, "gameday.read", w.draft)
        assert not can(Actor(user=AnonymousUser()), "gameday.read", w.draft)
        assert can(Actor(user=w.author), "gameday.read", w.draft)
        la = w.user_with("la", preset="LEAGUE_ADMIN", league=w.a)
        assert can(la, "gameday.read", w.draft)
        stranger = Actor(user=w.author.__class__.objects.create_user("s"))
        assert not can(stranger, "gameday.read", w.draft)

    def test_anonymous_is_denied_everything_else_without_a_query(self):
        w = self.w
        with self.assertNumQueries(0):
            for key, kw in cases(w).items():
                assert not can(ANONYMOUS, key, kw.get("obj"), kw.get("league"))

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_signed_in_user_without_grants_is_denied(self):
        w = self.w
        nobody = Actor(user=w.author.__class__.objects.create_user("n"))
        assert self.allowed(nobody) == set()

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_unknown_action_raises(self):
        with pytest.raises(KeyError):
            can(ANONYMOUS, "nope.nope")

    # --- query budget --------------------------------------------------------
    def test_grants_load_in_one_query_for_any_number_of_grants(self):
        w = self.w
        actor = w.user_with("many", preset="LEAGUE_ADMIN", league=w.a)
        from access.models import Grant

        for team in (w.x, w.y, w.z):
            Grant.objects.grant(actor.user, preset="TEAM_MANAGER", team=team, by=SYSTEM)
        Grant.objects.grant(actor.user, action="game.score", league=w.b, by=SYSTEM)
        a = w.fresh(actor)
        with self.assertNumQueries(1):
            can(a, "gameday.edit", w.gd)
            can(a, "game.score", w.g2)
            can(a, "game.score", w.g1)
            scopes_for(a, "game.score")
        # a league grant on a *team* needs the team's current leagues: one more
        # query, once per team and request
        with self.assertNumQueries(1):
            can(a, "roster.edit", w.x)
            can(a, "roster.read", w.x)

    def test_anonymous_and_moodle_only_actors_load_no_grants(self):
        w = self.w
        with self.assertNumQueries(1):  # only the signup lookup, no grants
            assert not can(self.referee(), "game.score", w.g1)

    def test_a_signup_is_looked_up_once_per_gameday(self):
        w = self.w
        w.signup(w.gd)
        ref = self.referee()
        with self.assertNumQueries(1):
            assert can(ref, "game.score", w.g1)
            assert can(ref, "passcheck.run", w.g2)
            assert can(ref, "officials.read_unmasked", w.g1)

    # --- scopes_for ----------------------------------------------------------
    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_scopes_for(self):
        w = self.w
        actor = w.user_with("la", preset="LEAGUE_ADMIN", league=w.a)
        from access.models import Grant

        Grant.objects.grant(actor.user, action="game.score", team=w.z, by=SYSTEM)
        a = w.fresh(actor)
        assert scopes_for(a, "game.score") == Scopes(
            False, frozenset({w.a.pk}), frozenset({w.z.pk})
        )
        assert scopes_for(a, "league.create") == Scopes()
        sa = w.user_with("sa", preset="SYSTEM_ADMIN")
        assert scopes_for(sa, "league.create").platform

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests below
    def test_policy_is_registered_with_the_core_port(self):
        w = self.w
        sa = w.user_with("sa", preset="SYSTEM_ADMIN")
        assert port_can(sa, "league.create")
        assert port_scopes(w.fresh(sa), "league.create").platform

    # query-assertion-exempt: cross-league outcome; budgets are asserted elsewhere
    def test_an_explicit_league_cannot_widen_a_grant_to_another_leagues_object(self):
        w = self.w
        la_b = w.user_with("lab", preset="LEAGUE_ADMIN", league=w.b)
        for action, obj in (
            ("roster.edit", w.x),
            ("game.score", w.g1),
            ("gameday.edit", w.gd),
            ("team.manage", w.x),
        ):
            assert not can(w.fresh(la_b), action, obj, league=w.b), action
        assert can(
            w.fresh(la_b), "gameday.create", league=w.b
        )  # no object: the league stands
        assert not can(w.fresh(la_b), "gameday.create", league=w.a)

    # query-assertion-exempt: public-read outcome
    def test_a_game_of_a_draft_gameday_is_not_public(self):
        w = self.w
        draft_game = w.game(w.draft, officials=w.x, plays=(w.y, w.z))
        assert not can(ANONYMOUS, "gameday.read", draft_game)
        assert can(ANONYMOUS, "gameday.read", w.g1)
        assert can(Actor(user=w.author), "gameday.read", draft_game)

    # query-assertion-exempt: a rule outcome
    def test_a_signup_on_the_gameday_late_in_the_evening_counts(self):
        import datetime

        from django.utils import timezone

        from officials.models import OfficialGamedaySignup

        w = self.w
        w.licence()
        row = OfficialGamedaySignup.objects.create(gameday=w.gd, official=w.official)
        stamp = timezone.make_aware(
            datetime.datetime.combine(w.date, datetime.time(23, 59))
        )
        OfficialGamedaySignup.objects.filter(pk=row.pk).update(created_at=stamp)
        assert can(self.referee(), "game.score", w.g1)
        OfficialGamedaySignup.objects.filter(pk=row.pk).update(
            created_at=stamp + datetime.timedelta(minutes=2)
        )
        assert not can(Actor(official_id=w.official.pk), "game.score", w.g1)

    # --- D46: playing teams score, finished games are locked -----------------
    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in test_teams_on_a_gameday_load_in_one_query_for_any_number_of_grants
    def test_a_team_playing_on_the_gameday_scores_every_game_of_it(self):
        w = self.w
        tm = w.user_with("tm_x", preset="TEAM_MANAGER", team=w.x)
        sk = w.user_with("sk_z", preset="SCOREKEEPER", team=w.z)
        quiet = w.game(w.gameday(w.a, Gameday.STATUS_PUBLISHED), w.y, (w.y,))
        for actor in (tm, sk):
            for game in (w.g1, w.g2):  # x and z both have a game in each
                assert can(w.fresh(actor), "game.score", game)
            assert not can(w.fresh(actor), "game.score", quiet)  # a day without them
        # only scoring widens: the rest of the game actions stay with the officiating team
        assert not can(w.fresh(tm), "game.release_lock", w.g2)
        assert not can(w.fresh(tm), "passcheck.run", w.g2)
        assert can(w.fresh(tm), "passcheck.run", w.g1)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in test_teams_on_a_gameday_load_in_one_query_for_any_number_of_grants
    def test_a_team_not_playing_that_day_may_not_score(self):
        w = self.w
        w.game(w.gd_b, officials=w.z, plays=(w.x, w.y))  # z only officiates on gd_b
        tm = w.user_with("tm_z", preset="TEAM_MANAGER", team=w.z)
        assert can(w.fresh(tm), "game.score", w.g_b)  # z officiates it
        loner = Team.objects.create(name="W", description="W", location="x")
        out = w.user_with("tm_w", preset="TEAM_MANAGER", team=loner)
        for game in (w.g1, w.g2, w.g_b):
            assert not can(w.fresh(out), "game.score", game)

    def test_teams_on_a_gameday_load_in_one_query_for_any_number_of_grants(self):
        w = self.w
        actor = w.user_with("many", preset="TEAM_MANAGER", team=w.x)
        from access.models import Grant

        Grant.objects.grant(actor.user, preset="SCOREKEEPER", team=w.y, by=SYSTEM)
        Grant.objects.grant(actor.user, preset="TEAM_MANAGER", team=w.z, by=SYSTEM)
        a = w.fresh(actor)
        with self.assertNumQueries(2):  # the grants, the gameday's teams
            assert can(a, "game.score", w.g1)
            assert can(a, "game.score", w.g2)
            assert can(a, "passcheck.run", w.g1)

    def test_a_gamedays_teams_are_looked_up_once_per_request(self):
        w = self.w
        loner = Team.objects.create(name="V", description="V", location="x")
        actor = w.fresh(w.user_with("tm_v", preset="TEAM_MANAGER", team=loner))
        with self.assertNumQueries(2):  # the grants, the gameday's teams once
            assert not can(actor, "game.score", w.g1)
            assert not can(actor, "game.score", w.g2)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in test_teams_on_a_gameday_load_in_one_query_for_any_number_of_grants
    def test_a_finished_game_is_scored_only_by_its_league_admin_and_system_admin(self):
        w = self.w
        done = w.finish(w.g1)
        tm_off = w.user_with("tm_x2", preset="TEAM_MANAGER", team=w.x)  # officiates
        tm_pl = w.user_with("tm_y2", preset="TEAM_MANAGER", team=w.y)  # plays
        sk = w.user_with("sk_x2", preset="SCOREKEEPER", team=w.x)
        single = w.user_with("single", action="game.score", league=w.a)
        for actor in (tm_off, tm_pl, sk, single):
            assert not can(w.fresh(actor), "game.score", done)
        w.signup(w.gd)
        assert not can(Actor(official_id=w.official.pk), "game.score", done)
        la = w.user_with("la2", preset="LEAGUE_ADMIN", league=w.a)
        other_la = w.user_with("la_b", preset="LEAGUE_ADMIN", league=w.b)
        sa = w.user_with("sa2", preset="SYSTEM_ADMIN")
        assert can(w.fresh(la), "game.score", done)
        assert can(w.fresh(sa), "game.score", done)
        assert not can(w.fresh(other_la), "game.score", done)
        # the lock is for game.score only, and only on the finished game
        assert can(w.fresh(tm_off), "passcheck.run", done)
        assert can(w.fresh(tm_off), "game.score", w.g_other)
        assert can(w.fresh(tm_pl), "game.score", w.g2)

    # --- D47: the referee's licence --------------------------------------------
    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in test_a_signup_is_looked_up_once_per_gameday
    def test_a_signed_up_official_without_a_valid_licence_gets_no_rights(self):
        w = self.w
        w.signup(w.gd, licensed=False)  # never licensed
        assert not can(self.referee(), "game.score", w.g1)
        w.licence(name="-")  # the no-licence placeholder
        assert not can(self.referee(), "game.score", w.g1)
        lapsed = w.licence(name="F1", days_before=400)  # more than a year before
        assert not can(self.referee(), "game.score", w.g1)
        lapsed.delete()
        w.licence(name="F3 2030", days_before=364)  # still inside the window
        assert can(self.referee(), "game.score", w.g1)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in test_a_signup_is_looked_up_once_per_gameday
    def test_a_licence_obtained_after_the_gameday_does_not_count(self):
        w = self.w
        w.signup(w.gd, licensed=False)
        w.licence(days_before=-1)  # the day after
        assert not can(self.referee(), "game.score", w.g1)
        w.licence(days_before=0)  # on the day
        assert can(self.referee(), "game.score", w.g1)

    # query-assertion-exempt: the anonymous path needs a database only for the lookups it makes
    def test_the_shared_anonymous_actor_decides_without_a_cache(self):
        w = self.w
        assert not can(ANONYMOUS, "game.score", w.g1)
        assert not can(ANONYMOUS, "game.score", w.g1)
        assert can(ANONYMOUS, "standings.read", w.g1)
        from access.policy import grants_for

        assert grants_for(ANONYMOUS) == ()
        assert ANONYMOUS.cache.get("grants") is None

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in the budget tests above
    def test_the_lock_is_per_game_and_ignores_the_league_argument_and_status_case(self):
        w = self.w
        done = w.finish(w.g1)
        Gameinfo.objects.filter(pk=w.g2.pk).update(status=" Beendet ")
        locked = Gameinfo.objects.select_related("gameday").get(pk=w.g2.pk)
        la = w.user_with("la3", preset="LEAGUE_ADMIN", league=w.a)
        tm = w.user_with("tm3", preset="TEAM_MANAGER", team=w.x)
        for game in (done, locked):
            assert not can(w.fresh(tm), "game.score", game, league=w.a)
            assert can(w.fresh(la), "game.score", game, league=w.a)
            assert not can(w.fresh(la), "game.score", game, league=w.b)
        # a gameday is not a game: nothing is locked for it
        assert can(w.fresh(la), "game.score", w.gd)
        assert can(w.fresh(tm), "game.score", w.g_other)

    # query-assertion-exempt: decision matrix over a fixed world; the query budget is asserted in test_a_signup_is_looked_up_once_per_gameday
    def test_licence_names_follow_the_officials_rule(self):
        w = self.w
        w.signup(w.gd, licensed=False)
        for name, counts in (
            ("F2-2027", True),
            ("F3/2027", True),
            ("F10", False),
            ("Fx", False),
            ("-", False),
            ("", False),
        ):
            row = w.licence(name=name)
            assert can(self.referee(), "game.score", w.g1) is counts, name
            row.delete()
