import json

from django.test import TestCase, override_settings
from django.urls import reverse

from league_manager.help.registry import HELP_TOPICS


class ChatAgentRoutingTests(TestCase):
    def test_app_data_question_routes_to_sign_in(self):
        from league_manager.chat_agent.router import route_message

        result = route_message("What was our team score in yesterday's game?")

        assert result["intent"] == "app_data"
        assert result["action"] == "sign_in"

    def test_bug_or_feature_request_routes_to_sign_in(self):
        from league_manager.chat_agent.router import route_message

        result = route_message("I found a bug: the schedule won't save")

        assert result["intent"] == "bug_or_feature"
        assert result["action"] == "sign_in"

    def test_known_help_question_uses_deterministic_topic_fast_path(self):
        from league_manager.chat_agent.router import route_message

        result = route_message("How do I record results?")

        assert result["intent"] == "help"
        assert result["action"] == "fast_path"
        assert result["topic_slug"] == "ergebnisse-erfassen"

    def test_ambiguous_help_question_uses_suggestions_without_model_configuration(self):
        from league_manager.chat_agent.router import route_message

        with override_settings(
            OPENCODE_BASE_URL="", OPENCODE_API_KEY="", CHAT_AGENT_ENABLED=True
        ):
            result = route_message("Can you help me get started?")

        assert result["action"] == "suggestions"
        assert result["suggestions"]
        assert all(item["slug"] != "dbaccess" for item in result["suggestions"])

    def test_suggestions_only_use_public_help_topics(self):
        from league_manager.chat_agent.help_tools import search_help_topics

        results = search_help_topics("access database", user=None)

        assert all(
            not topic.staff_only
            for topic in HELP_TOPICS
            if topic.slug in {result["slug"] for result in results}
        )
        assert "dbaccess" not in {result["slug"] for result in results}

    def test_title_match_ranks_the_dedicated_topic_first(self):
        from league_manager.chat_agent.help_tools import search_help_topics

        assert search_help_topics("Scorecard", user=None)[0]["slug"] == "spieltag-v2"
        assert (
            search_help_topics("Was ist die Scorecard", user=None)[0]["slug"]
            == "spieltag-v2"
        )

    def test_aliases_and_typos_find_the_dedicated_topic(self):
        from league_manager.chat_agent.help_tools import search_help_topics

        assert search_help_topics("scrorecard", user=None)[0]["slug"] == "spieltag-v2"
        assert search_help_topics("Livetikker", user=None)[0]["slug"] == "liveticker"

    def test_retrieval_limit_is_respected(self):
        from league_manager.chat_agent.help_tools import search_help_topics

        results = search_help_topics("Spiel Ergebnisse Liga", user=None, limit=2)

        assert len(results) <= 2


class AnonymousChatEndpointTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()

    @override_settings(
        CHAT_AGENT_ENABLED=True, OPENCODE_BASE_URL="", OPENCODE_API_KEY=""
    )
    def test_anonymous_chat_returns_suggestions_and_signed_owner_cookie(self):
        # Probe, middleware config, conversation insert, job insert.
        with self.assertNumQueries(4):
            response = self.client.post(
                reverse("chat-agent-chat"),
                data=json.dumps({"message": "Can you help me get started?"}),
                content_type="application/json",
                REMOTE_ADDR="192.0.2.8",
            )

        assert response.status_code == 202
        payload = response.json()
        assert payload["stage"] == "done"
        assert payload["reply"]
        assert payload["suggestions"]
        assert "chat_agent_owner" in response.cookies
        assert response.cookies["chat_agent_owner"]["httponly"]
        assert response.cookies["chat_agent_owner"]["samesite"] == "Lax"

    @override_settings(
        CHAT_AGENT_ENABLED=True, OPENCODE_BASE_URL="", OPENCODE_API_KEY=""
    )
    def test_existing_owner_cookie_reuses_anonymous_job_owner(self):
        from league_manager.chat_agent.models import ChatJob

        url = reverse("chat-agent-chat")
        body = json.dumps({"message": "How do I record results?"})
        first = self.client.post(url, data=body, content_type="application/json")
        owner_cookie = first.cookies["chat_agent_owner"].value
        self.client.cookies["chat_agent_owner"] = owner_cookie
        second = self.client.post(url, data=body, content_type="application/json")

        first_job = ChatJob.objects.get(pk=first.json()["job_id"])
        second_job = ChatJob.objects.get(pk=second.json()["job_id"])
        assert first_job.anonymous_owner == second_job.anonymous_owner

    @override_settings(
        CHAT_AGENT_ENABLED=True, OPENCODE_BASE_URL="", OPENCODE_API_KEY=""
    )
    def test_anonymous_data_question_is_not_looked_up_and_preserves_draft(self):
        response = self.client.post(
            reverse("chat-agent-chat"),
            data=json.dumps({"message": "What was our team score yesterday?"}),
            content_type="application/json",
            REMOTE_ADDR="192.0.2.9",
        )

        payload = response.json()
        assert payload["intent"] == "app_data"
        assert payload["reply"] == "Bitte melde dich an, um fortzufahren."
        assert payload["login_url"].startswith("/login/")
        assert response.cookies["chat_agent_draft"].value

    @override_settings(CHAT_AGENT_ENABLED=False)
    def test_disabled_feature_returns_unavailable_without_creating_job(self):
        response = self.client.post(
            reverse("chat-agent-chat"),
            data=json.dumps({"message": "How do I record results?"}),
            content_type="application/json",
        )

        assert response.status_code == 503
        assert response.json() == {"error": "chat_unavailable"}

    @override_settings(
        CHAT_AGENT_ENABLED=True, OPENCODE_BASE_URL="", OPENCODE_API_KEY=""
    )
    def test_message_length_is_capped(self):
        response = self.client.post(
            reverse("chat-agent-chat"),
            data=json.dumps({"message": "x" * 4001}),
            content_type="application/json",
        )

        assert response.status_code == 400
        assert response.json() == {"error": "message_too_long"}

    @override_settings(
        CHAT_AGENT_ENABLED=True, OPENCODE_BASE_URL="", OPENCODE_API_KEY=""
    )
    def test_invalid_json_is_rejected(self):
        response = self.client.post(
            reverse("chat-agent-chat"), data="{", content_type="application/json"
        )

        assert response.status_code == 400
        assert response.json() == {"error": "invalid_json"}

    @override_settings(
        CHAT_AGENT_ENABLED=True, OPENCODE_BASE_URL="", OPENCODE_API_KEY=""
    )
    def test_missing_or_blank_message_is_rejected(self):
        for data in ({}, {"message": "  "}):
            response = self.client.post(
                reverse("chat-agent-chat"),
                data=json.dumps(data),
                content_type="application/json",
            )
            assert response.status_code == 400
            assert response.json() == {"error": "invalid_message"}

    @override_settings(
        CHAT_AGENT_ENABLED=True, OPENCODE_BASE_URL="", OPENCODE_API_KEY=""
    )
    def test_anonymous_rate_limit_is_enforced(self):
        from django.core.cache import cache

        cache.set("chat-agent:anon:192.0.2.10", 20, timeout=900)
        response = self.client.post(
            reverse("chat-agent-chat"),
            data=json.dumps({"message": "How do I record results?"}),
            content_type="application/json",
            REMOTE_ADDR="192.0.2.10",
        )

        assert response.status_code == 429
        assert response.json() == {"error": "rate_limited"}

    @override_settings(
        CHAT_AGENT_ENABLED=True, OPENCODE_BASE_URL="", OPENCODE_API_KEY=""
    )
    def test_authenticated_job_is_owned_by_user_not_anonymous_cookie(self):
        from django.contrib.auth import get_user_model
        from league_manager.chat_agent.models import ChatJob
        from league_manager.chat_agent.router import OWNER_COOKIE

        user = get_user_model().objects.create_user(username="chat-user", password="pw")
        self.client.force_login(user)
        response = self.client.post(
            reverse("chat-agent-chat"),
            data=json.dumps({"message": "How do I record results?"}),
            content_type="application/json",
        )

        job = ChatJob.objects.get(pk=response.json()["job_id"])
        assert job.owner == user
        assert job.anonymous_owner == ""
        assert OWNER_COOKIE not in response.cookies


class HelpPageChatPanelTests(TestCase):
    def test_help_index_exposes_chat_panel_and_csrf_token(self):
        response = self.client.get(reverse("help-index"))

        self.assertContains(response, 'id="help-chat"')
        self.assertContains(response, 'data-poll-url-template="/api/chat-agent/0/"')
        self.assertContains(
            response,
            'data-conversation-url-template="/api/chat-agent/conversations/0/"',
        )
        self.assertContains(response, "chat_agent.js?v=4")
        self.assertContains(response, 'name="csrfmiddlewaretoken"')

    def test_launcher_is_available_outside_the_help_section(self):
        response = self.client.get(reverse("login"))

        self.assertContains(response, 'id="help-chat"')

    def test_launcher_is_hidden_for_externally_embedded_pages(self):
        response = self.client.get("{}?isExtern=1".format(reverse("help-index")))

        self.assertNotContains(response, 'id="help-chat"')
