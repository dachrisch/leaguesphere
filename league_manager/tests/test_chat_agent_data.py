import json
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from gamedays.models import Gameresult, SeasonLeagueTeam, UserProfile
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
)
from league_manager.chat_agent.models import ChatJob


@override_settings(CHAT_AGENT_ENABLED=True)
class SignedInChatDataTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.user = get_user_model().objects.create_user(
            username="team-manager", password="test-password"
        )
        self.team = TeamFactory(name="team-manager", description="Blue Falcons")
        self.season = SeasonFactory(name="2026")
        self.league = LeagueFactory(name="Premier League")
        SeasonLeagueTeam.objects.create(
            season=self.season, league=self.league
        ).teams.add(self.team)
        UserProfile.objects.create(user=self.user, team=self.team)
        self.client.force_login(self.user)
        self.url = reverse("chat-agent-chat")

    def _post(self, message):
        return self.client.post(
            self.url,
            data=json.dumps({"message": message}),
            content_type="application/json",
        )

    def test_next_gameday_and_today_games_are_classified_as_app_data(self):
        from league_manager.chat_agent.router import route_message

        assert route_message("When is our next gameday?")["intent"] == "app_data"
        assert route_message("What games are on today?")["intent"] == "app_data"
        assert route_message("What results are there today?")["intent"] == "app_data"

    def test_unsupported_app_data_shape_returns_no_unrelated_data(self):
        from league_manager.chat_agent.data_lookup import lookup_app_data

        with self.assertNumQueries(0):
            result = lookup_app_data(
                self.user, "What was our score yesterday?", today=date.today()
            )
        assert result["data"] == {}

    def test_authenticated_my_team_question_returns_only_the_callers_team(self):
        other_team = TeamFactory(name="other-team", description="Red Wolves")

        response = self._post("What is my team?")

        assert response.status_code == 202
        assert response.json()["intent"] == "app_data"
        assert response.json()["action"] == "data_lookup"
        assert response.json()["data"]["team"]["name"] == self.team.description
        assert "Red Wolves" not in json.dumps(response.json())
        assert other_team.pk != self.team.pk

    def test_next_gameday_is_scoped_to_the_callers_team_membership(self):
        tomorrow = date.today() + timedelta(days=1)
        gameday = GamedayFactory(
            name="Falcons next game",
            league=self.league,
            season=self.season,
            date=tomorrow,
            status="PUBLISHED",
        )
        game = GameinfoFactory(gameday=gameday)
        Gameresult.objects.create(gameinfo=game, team=self.team, isHome=True)
        other_team = TeamFactory(name="unrelated", description="Other Team")
        other_league = LeagueFactory(name="Other League")
        other_season = SeasonFactory(name="Other Season")
        SeasonLeagueTeam.objects.create(
            season=other_season, league=other_league
        ).teams.add(other_team)
        GamedayFactory(
            name="Unrelated next game",
            league=other_league,
            season=other_season,
            date=tomorrow,
            status="PUBLISHED",
        )

        response = self._post("When is our next gameday?")

        data = response.json()["data"]
        assert data["gamedays"][0]["name"] == "Falcons next game"
        assert len(data["gamedays"]) == 1
        assert data["gamedays"][0]["url"].startswith("/gamedays/")

    def test_signed_in_app_data_job_response_is_stored_for_polling(self):
        response = self._post("What is my team?")
        job = ChatJob.objects.get(pk=response.json()["job_id"])

        assert job.owner == self.user
        assert job.response["action"] == "data_lookup"
        assert job.response["data"]["team"]["name"] == self.team.description

    def test_polling_job_requires_authenticated_owner(self):
        response = self._post("What is my team?")
        job_id = response.json()["job_id"]
        poll_url = reverse("chat-agent-job", kwargs={"job_id": job_id})

        with self.assertNumQueries(3):
            polled = self.client.get(poll_url)

        assert polled.status_code == 200
        assert polled.json()["job_id"] == job_id
        assert polled.json()["data"]["team"]["name"] == self.team.description

    def test_another_authenticated_user_cannot_poll_job(self):
        response = self._post("What is my team?")
        poll_url = reverse(
            "chat-agent-job", kwargs={"job_id": response.json()["job_id"]}
        )
        other_user = get_user_model().objects.create_user(
            username="another-user", password="test-password"
        )
        self.client.force_login(other_user)

        assert self.client.get(poll_url).status_code == 404

    def test_anonymous_owner_cookie_can_poll_its_job_only(self):
        self.client.logout()
        response = self.client.post(
            self.url,
            data=json.dumps({"message": "How do I record results?"}),
            content_type="application/json",
        )
        poll_url = reverse(
            "chat-agent-job", kwargs={"job_id": response.json()["job_id"]}
        )

        assert self.client.get(poll_url).status_code == 200

    def test_another_anonymous_cookie_cannot_poll_job(self):
        self.client.logout()
        response = self.client.post(
            self.url,
            data=json.dumps({"message": "How do I record results?"}),
            content_type="application/json",
        )
        poll_url = reverse(
            "chat-agent-job", kwargs={"job_id": response.json()["job_id"]}
        )
        self.client.cookies["chat_agent_owner"] = "different-signed-cookie"

        assert self.client.get(poll_url).status_code == 404

    def test_expired_job_is_not_retrievable(self):
        from django.utils import timezone

        response = self._post("What is my team?")
        job = ChatJob.objects.get(pk=response.json()["job_id"])
        job.expires_at = timezone.now() - timedelta(seconds=1)
        job.save(update_fields=["expires_at"])
        poll_url = reverse(
            "chat-agent-job", kwargs={"job_id": response.json()["job_id"]}
        )

        assert self.client.get(poll_url).status_code == 404

    @override_settings(CHAT_AGENT_ENABLED=False)
    def test_polling_is_unavailable_when_feature_is_disabled(self):
        from django.core import signing
        from django.utils import timezone
        from league_manager.chat_agent.router import OWNER_COOKIE

        job = ChatJob.objects.create(
            message="test",
            anonymous_owner="owned",
            stage=ChatJob.Stage.DONE,
            expires_at=timezone.now() + timedelta(days=1),
        )
        self.client.logout()
        self.client.cookies[OWNER_COOKIE] = signing.dumps(
            "owned", salt="league_manager.chat_agent.owner"
        )
        poll_url = reverse("chat-agent-job", kwargs={"job_id": job.pk})

        assert self.client.get(poll_url).status_code == 503

    def test_polling_anonymous_job_without_matching_cookie_is_not_found(self):
        self.client.logout()
        response = self.client.post(
            self.url,
            data=json.dumps({"message": "How do I record results?"}),
            content_type="application/json",
        )
        poll_url = reverse(
            "chat-agent-job", kwargs={"job_id": response.json()["job_id"]}
        )
        self.client.cookies.pop("chat_agent_owner", None)

        assert self.client.get(poll_url).status_code == 404

    def test_data_lookup_query_count_is_fixed(self):
        from league_manager.chat_agent.data_lookup import lookup_app_data

        with self.assertNumQueries(1):
            lookup_app_data(self.user, "What is my team?", today=date.today())
        with self.assertNumQueries(2):
            lookup_app_data(self.user, "When is our next gameday?", today=date.today())

    def test_empty_today_results_return_an_empty_list(self):
        from league_manager.chat_agent.data_lookup import lookup_app_data

        with self.assertNumQueries(2):
            result = lookup_app_data(
                self.user, "What games are on today?", today=date.today()
            )
        assert result["data"] == {"games": []}

    def test_today_result_without_scores_returns_null_score(self):
        from league_manager.chat_agent.data_lookup import lookup_app_data

        gameday = GamedayFactory(
            name="Unscored game",
            league=self.league,
            season=self.season,
            date=date.today(),
            status="PUBLISHED",
        )
        game = GameinfoFactory(gameday=gameday)
        Gameresult.objects.create(gameinfo=game, team=self.team, isHome=True)

        with self.assertNumQueries(2):
            result = lookup_app_data(
                self.user, "What games are on today?", today=date.today()
            )
        assert result["data"]["games"][0]["score"] is None

    def test_today_results_use_only_the_users_team_and_fixed_query_count(self):
        today = date.today()
        gameday = GamedayFactory(
            name="Today's games",
            league=self.league,
            season=self.season,
            date=today,
            status="PUBLISHED",
        )
        game = GameinfoFactory(gameday=gameday)
        Gameresult.objects.create(
            gameinfo=game, team=self.team, fh=12, sh=8, pa=14, isHome=True
        )

        with self.assertNumQueries(2):
            from league_manager.chat_agent.data_lookup import lookup_app_data

            result = lookup_app_data(self.user, "What games are on today?", today=today)

        assert result["data"]["games"] == [
            {
                "gameday": "Today's games",
                "date": today.isoformat(),
                "league": self.league.name,
                "scheduled": "10:00",
                "score": 20,
                "opponent_score": 14,
                "home": True,
                "url": f"/gamedays/gameday/{gameday.pk}/",
            }
        ]

    def test_next_gameday_lookup_is_bounded_to_three_rows(self):
        from league_manager.chat_agent.data_lookup import lookup_app_data

        for offset in range(1, 5):
            day = date.today() + timedelta(days=offset)
            gameday = GamedayFactory(
                name=f"Gameday {offset}",
                league=self.league,
                season=self.season,
                date=day,
                status="PUBLISHED",
            )
            game = GameinfoFactory(gameday=gameday)
            Gameresult.objects.create(gameinfo=game, team=self.team, isHome=True)

        with self.assertNumQueries(2):
            result = lookup_app_data(
                self.user, "When is our next gameday?", today=date.today()
            )
        assert len(result["data"]["gamedays"]) == 3

    def test_team_without_upcoming_gameday_gets_an_empty_bounded_result(self):
        from league_manager.chat_agent.data_lookup import lookup_app_data

        with self.assertNumQueries(2):
            result = lookup_app_data(
                self.user, "When is our next gameday?", today=date.today()
            )
        assert result["data"] == {"gamedays": []}
        assert "kein kommender Spieltag" in result["reply"]

    def test_user_without_team_gets_no_other_users_data(self):
        from league_manager.chat_agent.data_lookup import lookup_app_data

        user_without_team = get_user_model().objects.create_user(
            username="no-team", password="test-password"
        )
        with self.assertNumQueries(2):
            result = lookup_app_data(
                user_without_team, "When is our next gameday?", today=date.today()
            )
        assert result["data"] == {}
