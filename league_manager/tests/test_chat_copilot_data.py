"""Permission-scoped live data views for the chat copilot."""

import json
from datetime import date, time, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from gamedays.models import (
    Gameinfo,
    Gameresult,
    Gameday,
    League,
    Person,
    Season,
    SeasonLeagueTeam,
    Team,
    UserProfile,
)
from league_manager.chat_agent import data_access
from league_manager.chat_agent.models import ChatConversation, ChatJob, ChatMessage
from league_table.models import (
    LeagueRuleset,
    LeagueRulesetTieBreak,
    LeagueSeasonConfig,
    TieBreakStep,
)
from passcheck.models import Player, Playerlist
import pytest

User = get_user_model()

BASE = "https://opencode.example"


class DataAccessBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="team-user", password="pw")
        self.team = Team.objects.create(
            name="team-user", description="Test Team", location="Teststadt"
        )
        self.season = Season.objects.create(name="2026")
        self.league = League.objects.create(name="Testliga")
        self.membership = SeasonLeagueTeam.objects.create(
            season=self.season, league=self.league
        )
        self.membership.teams.add(self.team)
        self.other_team = Team.objects.create(
            name="other-team", description="Anderes Team", location="Teststadt"
        )
        self.membership.teams.add(self.other_team)

    def make_player(self, team, jersey, first="Max", last="Muster"):
        person = Person.objects.create(first_name=first, last_name=last)
        player = Player.objects.create(person=person, pass_number=str(jersey))
        return Playerlist.objects.create(team=team, player=player, jersey_number=jersey)

    def make_gameday(
        self,
        *,
        day,
        status=Gameday.STATUS_PUBLISHED,
        name="Spieltag",
        author=None,
        league=None,
        season=None,
    ):
        return Gameday.objects.create(
            name=name,
            season=season or self.season,
            league=league or self.league,
            date=day,
            start=time(10, 0),
            author=author or self.user,
            status=status,
        )

    def make_game(self, gameday, *, scheduled=time(10, 0), field=1, finished=True):
        return Gameinfo.objects.create(
            gameday=gameday,
            scheduled=scheduled,
            field=field,
            officials=self.team,
            stage="Liga",
            standing="Gruppe 1",
            status=(
                Gameinfo.STATUS_COMPLETED if finished else Gameinfo.STATUS_PUBLISHED
            ),
        )

    def add_result(self, game, team, *, is_home, fh=None, sh=None, pa=None):
        return Gameresult.objects.create(
            gameinfo=game,
            team=team,
            isHome=is_home,
            fh=fh,
            sh=sh,
            pa=pa,
        )

    def add_match(self, game, home, away, home_score=None, away_score=None):
        finished = home_score is not None and away_score is not None
        self.add_result(
            game,
            home,
            is_home=True,
            fh=home_score if finished else None,
            sh=0 if finished else None,
            pa=away_score if finished else None,
        )
        self.add_result(
            game,
            away,
            is_home=False,
            fh=away_score if finished else None,
            sh=0 if finished else None,
            pa=home_score if finished else None,
        )


class TeamRosterTests(DataAccessBase):
    def test_own_team_roster_returns_bounded_names(self):
        self.make_player(self.team, 7, "Max", "Muster")
        self.make_player(self.team, 9, "Erika", "Beispiel")

        data = data_access.team_roster(self.user)

        assert data["view"] == data_access.VIEW_TEAM
        assert data["summary"].startswith("Test Team")
        assert len(data["rows"]) == 2
        assert "Max Muster" in data["rows"][0]["value"]
        assert "#7" in data["rows"][0]["label"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_roster_without_manager_permission_shows_no_roster_rows(self):
        member = User.objects.create_user(username="member", password="pw")
        UserProfile.objects.create(user=member, team=self.team)
        self.make_player(self.team, 7, "Max", "Muster")

        data = data_access.team_roster(member)

        assert data["summary"].startswith("Test Team")
        assert data["rows"] == []

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_roster_without_jersey_is_still_deterministic(self):
        person = Person.objects.create(first_name="Max", last_name="Muster")
        player = Player.objects.create(person=person, pass_number="11")
        Playerlist.objects.create(team=self.team, player=player, jersey_number=None)

        data = data_access.team_roster(self.user)

        assert data["rows"][0]["value"] == "Max Muster"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_user_without_a_team_gets_no_roster(self):
        outsider = User.objects.create_user(username="outsider", password="pw")

        assert data_access.team_roster(outsider) is None

    def test_anonymous_and_missing_users_get_no_private_data(self):
        assert data_access.team_roster(AnonymousUser()) is None
        assert data_access.team_roster(None) is None
        assert data_access.next_gameday(None) is None
        assert data_access.games_and_results(None) is None
        assert data_access.standings(None) is None

    def test_roster_query_count_does_not_scale_with_rows(self):
        self.make_player(self.team, 1)
        with self.assertNumQueries(4):
            data_access.team_roster(self.user)
        for jersey in range(2, 26):
            self.make_player(self.team, jersey)
        with self.assertNumQueries(4):
            data_access.team_roster(self.user)

    def test_roster_includes_league_and_season_when_a_membership_exists(self):
        self.make_player(self.team, 7)

        data = data_access.team_roster(self.user)

        assert "Testliga" in data["summary"]
        assert "2026" in data["summary"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_team_without_a_membership_still_gets_a_roster_summary(self):
        team = Team.objects.create(
            name="free-agent", description="Ohne Liga", location="Teststadt"
        )
        user = User.objects.create_user(username="free-agent", password="pw")
        UserProfile.objects.create(user=user, team=team)
        self.make_player(team, 7)

        data = data_access.team_roster(user)

        assert data["summary"] == "Ohne Liga"
        assert data["rows"][0]["value"] == "Max Muster"


class NextGamedayTests(DataAccessBase):
    def test_returns_the_next_published_gameday_for_the_users_team(self):
        today = date(2026, 5, 1)
        gameday = self.make_gameday(day=today + timedelta(days=2), name="Spieltag 2")
        game = self.make_game(gameday, scheduled=time(14, 30), field=2)
        self.add_match(game, self.team, self.other_team)

        data = data_access.next_gameday(self.user, today=today)

        assert data["view"] == data_access.VIEW_NEXT_GAMEDAY
        assert "Spieltag 2" in data["summary"]
        assert "14:30" in data["rows"][0]["label"]
        assert "Anderes Team" in data["rows"][0]["value"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_drafts_are_hidden_from_broad_questions(self):
        today = date(2026, 5, 1)
        author = User.objects.create_user(username="author", password="pw")
        self.make_gameday(day=today, status=Gameday.STATUS_DRAFT, author=author)

        assert data_access.next_gameday(self.user, today=today) is None

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_the_author_and_staff_see_their_own_draft(self):
        today = date(2026, 5, 1)
        draft = self.make_gameday(
            day=today, status=Gameday.STATUS_DRAFT, author=self.user
        )
        self.add_match(self.make_game(draft), self.team, self.other_team)

        assert data_access.next_gameday(self.user, today=today) is not None

        staff = User.objects.create_user(username="staff", password="pw", is_staff=True)
        UserProfile.objects.create(user=staff, team=self.team)

        assert data_access.next_gameday(staff, today=today) is not None

    # query-assertion-exempt: behavior test of the (league, season) pairing.
    def test_league_and_season_are_matched_as_a_pair(self):
        today = date(2026, 5, 1)
        last_season = Season.objects.create(name="2025")
        old_league = League.objects.create(name="Alte Liga")
        old_membership = SeasonLeagueTeam.objects.create(
            season=last_season, league=old_league
        )
        old_membership.teams.add(self.team)
        # The old league plays this season too, but the team is not in it.
        wrong = self.make_gameday(
            day=today + timedelta(days=1), name="Falsche Liga", league=old_league
        )
        self.add_match(self.make_game(wrong), self.team, self.other_team)
        right = self.make_gameday(day=today + timedelta(days=5), name="Richtige Liga")
        self.add_match(self.make_game(right), self.team, self.other_team)

        assert "Richtige Liga" in data_access.next_gameday(self.user, today)["summary"]
        assert (
            "Richtige Liga"
            in data_access.games_and_results(self.user, today)["summary"]
        )

    # query-assertion-exempt: behavior test of the team filter.
    def test_a_gameday_the_team_does_not_play_on_is_not_its_next(self):
        today = date(2026, 5, 1)
        third = Team.objects.create(name="third", description="Drittes Team")
        self.membership.teams.add(third)
        without_us = self.make_gameday(day=today + timedelta(days=1), name="Ohne uns")
        self.add_match(self.make_game(without_us), third, self.other_team)
        ours = self.make_gameday(day=today + timedelta(days=3), name="Mit uns")
        self.add_match(self.make_game(ours), self.team, self.other_team)

        assert "Mit uns" in data_access.next_gameday(self.user, today)["summary"]

    def test_no_upcoming_gameday_returns_none(self):
        assert data_access.next_gameday(self.user, today=date(2026, 5, 1)) is None

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_user_without_memberships_gets_no_gameday(self):
        team = Team.objects.create(
            name="no-league", description="Ohne Liga", location="Teststadt"
        )
        user = User.objects.create_user(username="no-league", password="pw")
        UserProfile.objects.create(user=user, team=team)

        assert data_access.next_gameday(user, today=date(2026, 5, 1)) is None

    def test_next_gameday_query_count_does_not_scale_with_games(self):
        today = date(2026, 5, 1)
        small_gameday = self.make_gameday(day=today + timedelta(days=1))
        self.add_match(self.make_game(small_gameday), self.team, self.other_team)
        with self.assertNumQueries(6):
            data_access.next_gameday(self.user, today=today)

        large_gameday = self.make_gameday(day=today + timedelta(days=2))
        for field in range(1, 21):
            game = self.make_game(large_gameday, field=field)
            self.add_match(game, self.team, self.other_team)
        with self.assertNumQueries(6):
            data_access.next_gameday(self.user, today=today)

    def test_game_without_an_opponent_is_labelled_deterministically(self):
        today = date(2026, 5, 1)
        gameday = self.make_gameday(day=today)
        game = self.make_game(gameday)
        self.add_result(game, self.team, is_home=True, fh=7, sh=0, pa=0)

        data = data_access.next_gameday(self.user, today=today)

        assert data["rows"][0]["value"] == "gegen ?"


class GamesAndResultsTests(DataAccessBase):
    def test_future_gameday_lists_games_in_the_authorized_scope(self):
        today = date(2026, 5, 1)
        gameday = self.make_gameday(day=today + timedelta(days=1))
        game = self.make_game(gameday, finished=False)
        self.add_match(game, self.team, self.other_team)

        data = data_access.games_and_results(self.user, today=today)

        assert data["view"] == data_access.VIEW_GAMES
        assert "Test Team vs Anderes Team" in data["rows"][0]["value"]

    def test_finished_games_include_the_score(self):
        today = date(2026, 5, 1)
        gameday = self.make_gameday(
            day=today - timedelta(days=1), status=Gameday.STATUS_COMPLETED
        )
        game = self.make_game(gameday)
        self.add_match(game, self.team, self.other_team, home_score=20, away_score=14)

        data = data_access.games_and_results(self.user, today=today)

        assert "Test Team 20:14 Anderes Team" in data["rows"][0]["value"]

    def test_missing_scores_render_as_a_fixture_not_a_result(self):
        today = date(2026, 5, 1)
        gameday = self.make_gameday(day=today)
        game = self.make_game(gameday, finished=False)
        self.add_match(game, self.team, self.other_team)

        data = data_access.games_and_results(self.user, today=today)

        assert "vs" in data["rows"][0]["value"]

    def test_missing_home_or_away_result_is_rendered_safely(self):
        today = date(2026, 5, 1)
        gameday = self.make_gameday(day=today)
        game = self.make_game(gameday)
        self.add_result(game, self.team, is_home=True, fh=7, sh=0, pa=0)

        data = data_access.games_and_results(self.user, today=today)

        assert "Test Team vs ?" in data["rows"][0]["value"]

    def test_missing_home_result_is_rendered_safely(self):
        today = date(2026, 5, 1)
        gameday = self.make_gameday(day=today)
        game = self.make_game(gameday)
        self.add_result(game, self.team, is_home=False, fh=3, sh=0, pa=7)

        data = data_access.games_and_results(self.user, today=today)

        assert "? vs Test Team" in data["rows"][0]["value"]

    def test_no_gameday_in_scope_returns_none(self):
        assert data_access.games_and_results(self.user, today=date(2026, 5, 1)) is None

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_no_memberships_returns_none(self):
        team = Team.objects.create(
            name="alone", description="Allein", location="Teststadt"
        )
        user = User.objects.create_user(username="alone", password="pw")
        UserProfile.objects.create(user=user, team=team)

        assert data_access.games_and_results(user, today=date(2026, 5, 1)) is None

    def test_games_query_count_does_not_scale_with_games(self):
        today = date(2026, 5, 1)
        first = self.make_gameday(day=today)
        self.add_match(self.make_game(first, field=1), self.team, self.other_team)
        with self.assertNumQueries(6):
            data_access.games_and_results(self.user, today=today)

        second = self.make_gameday(day=today + timedelta(days=1))
        for field in range(2, 22):
            game = self.make_game(second, field=field)
            self.add_match(game, self.team, self.other_team)
        with self.assertNumQueries(6):
            data_access.games_and_results(self.user, today=today)

    def test_empty_gameday_returns_an_empty_row_list(self):
        today = date(2026, 5, 1)
        self.make_gameday(day=today)

        data = data_access.games_and_results(self.user, today=today)

        assert data["rows"] == []


class StandingsTests(DataAccessBase):
    def setUp(self):
        super().setUp()
        self.ruleset = LeagueRuleset.objects.create(name="Testregeln")
        diff_step, _ = TieBreakStep.objects.get_or_create(
            key="overall_point_diff", defaults={"label": "Punktedifferenz"}
        )
        name_step, _ = TieBreakStep.objects.get_or_create(
            key="name_ascending", defaults={"label": "Teamname (A->Z)"}
        )
        LeagueRulesetTieBreak.objects.create(
            ruleset=self.ruleset,
            step=diff_step,
            order=1,
            sort_order="descending",
        )
        LeagueRulesetTieBreak.objects.create(
            ruleset=self.ruleset,
            step=name_step,
            order=2,
            sort_order="ascending",
        )
        self.config = LeagueSeasonConfig.objects.create(
            league=self.league, season=self.season, ruleset=self.ruleset
        )
        self.config.leagues_for_league_points.add(self.league)

    def finish_match(self, home, away, home_score, away_score):
        gameday = self.make_gameday(
            day=date(2026, 4, 1), status=Gameday.STATUS_COMPLETED
        )
        game = self.make_game(gameday)
        self.add_match(game, home, away, home_score, away_score)

    def test_standings_use_the_league_table_service(self):
        self.finish_match(self.team, self.other_team, 20, 14)

        data = data_access.standings(self.user)

        assert data["view"] == data_access.VIEW_STANDINGS
        assert "Testliga" in data["summary"]
        assert len(data["rows"]) == 2
        assert data["rows"][0]["label"].startswith("1. ")

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_explicit_league_and_season_must_be_authorized(self):
        other_league = League.objects.create(name="Fremdliga")
        other_season = Season.objects.create(name="2025")

        assert (
            data_access.standings(
                self.user,
                league_slug=other_league.slug,
                season_slug=other_season.slug,
            )
            is None
        )
        assert (
            data_access.standings(
                self.user,
                league_slug=self.league.slug,
                season_slug=self.season.slug,
            )
            is not None
        )

    def test_missing_config_returns_none(self):
        self.config.delete()

        assert data_access.standings(self.user) is None

    def test_config_without_a_ruleset_returns_none(self):
        self.config.ruleset = None
        self.config.save(update_fields=["ruleset"])

        assert data_access.standings(self.user) is None

    def test_empty_table_gets_an_explanatory_summary(self):
        self.config.leagues_for_league_points.clear()

        data = data_access.standings(self.user)

        assert data["rows"] == []
        assert "noch keine Tabelle" in data["summary"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_no_memberships_returns_none(self):
        team = Team.objects.create(
            name="solo", description="Solo", location="Teststadt"
        )
        user = User.objects.create_user(username="solo", password="pw")
        UserProfile.objects.create(user=user, team=team)

        assert data_access.standings(user) is None

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_rows_are_capped_at_twenty(self):
        teams = []
        for index in range(25):
            team = Team.objects.create(
                name="team-{}".format(index),
                description="Team {:02d}".format(index),
                location="Teststadt",
            )
            self.membership.teams.add(team)
            teams.append(team)

        data = data_access.standings(self.user)

        assert len(data["rows"]) == data_access.MAX_ROWS

    def test_standings_query_count_does_not_scale_with_teams(self):
        with self.assertNumQueries(13):
            data_access.standings(self.user)

        for index in range(25):
            team = Team.objects.create(
                name="more-{}".format(index),
                description="Mehr {:02d}".format(index),
                location="Teststadt",
            )
            self.membership.teams.add(team)
        with self.assertNumQueries(13):
            data_access.standings(self.user)


class ViewSelectionTests(TestCase):
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_fixed_keywords_select_app_owned_views(self):
        assert (
            data_access.select_view("zeig mir die tabelle")
            == data_access.VIEW_STANDINGS
        )
        assert (
            data_access.select_view("naechster spieltag")
            == data_access.VIEW_NEXT_GAMEDAY
        )
        assert data_access.select_view("ergebnisse heute") == data_access.VIEW_GAMES
        assert data_access.select_view("mein team kader") == data_access.VIEW_TEAM

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_inflected_play_verbs_select_the_games_view(self):
        for question in ("wann spielt mein team", "wo spielen wir", "spielst du"):
            assert data_access.select_view(question) == data_access.VIEW_GAMES
        assert data_access.select_view("unsere spieler") == data_access.VIEW_TEAM

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_unknown_question_matches_no_view(self):
        assert data_access.select_view("wie ist das wetter") is None
        assert data_access.select_view(None) is None

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_answer_for_query_returns_none_for_unsupported_questions(self):
        assert data_access.answer_for_query(None, "wetter") is None

    @override_settings(CHAT_AGENT_ENABLED=True)
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_unavailable_answer_offers_deterministic_help(self):
        answer = data_access.unavailable_answer(None, "unbekannte datenfrage")

        assert answer["intent"] == "app_data"
        assert answer["action"] == "not_available"
        assert answer["reply"]
        assert isinstance(answer["suggestions"], list)


@override_settings(
    CHAT_AGENT_ENABLED=True,
    OPENCODE_BASE_URL=BASE,
    OPENCODE_API_KEY="key",
    OPENCODE_AGENT="leaguesphere-chat",
    OPENCODE_MODEL_ALLOWLIST=["opencode/free-opencode"],
)
class WorkerDataIntentTests(DataAccessBase):
    def make_conversation_job(self, text, owner):
        conversation = ChatConversation.objects.create(
            owner=owner,
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        message = ChatMessage.objects.create(
            conversation=conversation, role="user", text=text
        )
        return ChatJob.objects.create(
            message=message,
            state=ChatJob.State.QUEUED,
            expires_at=timezone.now() + timedelta(minutes=15),
        )

    def test_worker_answers_app_data_without_calling_a_wording_model(self):
        self.make_player(self.team, 7)
        job = self.make_conversation_job("zeig mir meine spieler", self.user)

        with (
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"intent": "app_data", "query": "mein team kader"}',
            ) as classifier,
            patch("league_manager.chat_agent.worker.prompt_with_session") as wording,
        ):
            from league_manager.chat_agent.worker import process_chat_jobs

            process_chat_jobs()

        job.refresh_from_db()
        assert job.state == ChatJob.State.DONE
        assert classifier.call_count == 1
        assert not wording.called
        answer = job.message.conversation.messages.get(role="assistant").response
        assert answer["intent"] == "app_data"
        assert answer["action"] == "data"
        assert answer["data"]["view"] == data_access.VIEW_TEAM
        assert "Max Muster" in answer["reply"]

    def test_worker_falls_back_to_help_for_an_unsupported_data_view(self):
        job = self.make_conversation_job("welche farbe hat der himmel", self.user)

        with patch(
            "league_manager.chat_agent.worker.prompt",
            return_value='{"intent": "app_data", "query": "himmelsfarbe"}',
        ):
            from league_manager.chat_agent.worker import process_chat_jobs

            process_chat_jobs()

        job.refresh_from_db()
        assert job.state == ChatJob.State.DONE
        answer = job.message.conversation.messages.get(role="assistant").response
        assert answer["action"] == "not_available"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_anonymous_app_data_still_requires_sign_in(self):
        conversation = ChatConversation.objects.create(
            anonymous_owner="owner",
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        message = ChatMessage.objects.create(
            conversation=conversation, role="user", text="mein team"
        )
        job = ChatJob.objects.create(message=message, state=ChatJob.State.QUEUED)

        with patch(
            "league_manager.chat_agent.worker.prompt",
            return_value='{"intent": "app_data", "query": "mein team"}',
        ):
            from league_manager.chat_agent.worker import process_chat_jobs

            process_chat_jobs()

        job.refresh_from_db()
        answer = job.message.conversation.messages.get(role="assistant").response
        assert answer["action"] == "sign_in"

    def test_worker_routes_bug_reports_to_the_guided_report_answer(self):
        job = self.make_conversation_job("das ist ein problem", self.user)

        with patch(
            "league_manager.chat_agent.worker.prompt",
            return_value='{"intent": "bug_or_feature", "query": "problem"}',
        ):
            from league_manager.chat_agent.worker import process_chat_jobs

            process_chat_jobs()

        job.refresh_from_db()
        answer = job.message.conversation.messages.get(role="assistant").response
        assert answer["action"] == "report"

    def test_worker_handles_other_allowed_intents_deterministically(self):
        job = self.make_conversation_job("hallo", self.user)

        with patch(
            "league_manager.chat_agent.worker.prompt",
            return_value='{"intent": "unprocessable", "query": "hallo"}',
        ):
            from league_manager.chat_agent.worker import process_chat_jobs

            process_chat_jobs()

        job.refresh_from_db()
        answer = job.message.conversation.messages.get(role="assistant").response
        assert answer["action"] == "sign_in"

    def test_unconfigured_worker_still_answers_authenticated_app_data(self):
        self.make_player(self.team, 7)
        job = self.make_conversation_job("mein team", self.user)

        with override_settings(OPENCODE_BASE_URL="", OPENCODE_API_KEY=""):
            from league_manager.chat_agent.worker import process_chat_jobs

            process_chat_jobs()

        job.refresh_from_db()
        assert job.state == ChatJob.State.DONE
        answer = job.message.conversation.messages.get(role="assistant").response
        assert answer["action"] == "data"
        assert answer["data"]["view"] == data_access.VIEW_TEAM


@override_settings(CHAT_AGENT_ENABLED=True)
class RouterDataIntentTests(DataAccessBase):
    def test_authenticated_app_data_routes_to_the_data_layer(self):
        from league_manager.chat_agent.router import route_message

        self.make_player(self.team, 7)

        answer = route_message("mein team kader", user=self.user)

        assert answer["action"] == "data"
        assert answer["data"]["view"] == data_access.VIEW_TEAM

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_authenticated_app_data_without_a_view_gets_the_fallback(self):
        from league_manager.chat_agent.router import route_message

        outsider = User.objects.create_user(username="outsider", password="pw")

        answer = route_message("mein team kader", user=outsider)

        assert answer["action"] == "not_available"

    def test_anonymous_app_data_requires_sign_in(self):
        from league_manager.chat_agent.router import route_message

        answer = route_message("mein team score heute", user=AnonymousUser())

        assert answer["action"] == "sign_in"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_degraded_message_uses_the_data_layer_for_authenticated_users(self):
        self.client.force_login(self.user)
        self.make_player(self.team, 7)
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )

        with override_settings(OPENCODE_BASE_URL="", OPENCODE_API_KEY=""):
            response = self.client.post(
                reverse("chat-message-list", args=[conversation.pk]),
                data=json.dumps({"message": "mein team"}),
                content_type="application/json",
            )

        assert response.status_code == 202
        assert response.json()["action"] == "data"
