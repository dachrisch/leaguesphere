import json
import os
import subprocess
import sys
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

from league_manager.chat_agent.models import ChatConversation, ChatJob, ChatMessage
import pytest


@override_settings(CHAT_AGENT_ENABLED=True, OPENCODE_BASE_URL="", OPENCODE_API_KEY="")
class ChatFoundationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="chat-user", password="pw"
        )
        self.client.force_login(self.user)

    def post_json(self, url, payload=None, **kwargs):
        return self.client.post(
            url,
            data=json.dumps(payload or {}),
            content_type="application/json",
            **kwargs,
        )

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_config_is_available_when_enabled(self):
        response = self.client.get(reverse("chat-config"))

        assert response.status_code == 200
        assert response.json()["enabled"] is True

    @override_settings(CHAT_AGENT_ENABLED=False)
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_config_reports_disabled(self):
        response = self.client.get(reverse("chat-config"))

        assert response.status_code == 200
        assert response.json()["enabled"] is False

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_conversation_uses_server_route_context_not_client_claim(self):
        response = self.post_json(
            reverse("chat-conversation-list"),
            {"context": "/gamedays/", "context_key": "secret-scope"},
        )

        assert response.status_code == 201
        conversation = ChatConversation.objects.get()
        assert conversation.context_key == "general"
        assert "secret-scope" not in conversation.context_key

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_conversation_context_follows_the_requesting_route(self):
        self.client.get("/help/")
        response = self.post_json(
            reverse("chat-conversation-list"), {"context": "ignored"}
        )

        assert ChatConversation.objects.get().context_key == "general"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_message_creates_message_and_job_without_calling_a_model(self):
        conversation = ChatConversation.objects.create(
            owner=self.user,
            context_key="general",
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        response = self.post_json(
            reverse("chat-message-list", args=[conversation.pk]),
            {"message": "Wie erfasse ich Ergebnisse?"},
        )

        assert response.status_code == 202
        message = ChatMessage.objects.get(role="user")
        assert message.conversation == conversation
        assert message.role == "user"
        assert ChatJob.objects.get().message == message
        assert response.json()["job_id"] == ChatJob.objects.get().pk

    @override_settings(
        OPENCODE_BASE_URL="https://opencode.example", OPENCODE_API_KEY="key"
    )
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_queued_reply_is_translatable(self):
        from league_manager.chat_agent.views import create_message

        conversation = ChatConversation.objects.create(
            owner=self.user,
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        request = RequestFactory().post(
            reverse("chat-message-list", args=[conversation.pk]),
            data=json.dumps({"message": "Wie erfasse ich Ergebnisse?"}),
            content_type="application/json",
        )
        request.user = self.user

        with translation.override("en"):
            response = create_message(request, conversation.pk)

        assert json.loads(response.content)["reply"] == "Processing your question …"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_message_rejects_invalid_payload(self):
        conversation = ChatConversation.objects.create(
            owner=self.user,
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        assert (
            self.post_json(
                reverse("chat-message-list", args=[conversation.pk]), {"message": ""}
            ).status_code
            == 400
        )
        assert ChatMessage.objects.count() == 0

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_another_user_cannot_read_a_conversation(self):
        conversation = ChatConversation.objects.create(
            owner=self.user,
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        self.client.logout()
        self.client.force_login(
            get_user_model().objects.create_user(username="other", password="pw")
        )

        assert (
            self.client.get(
                reverse("chat-conversation-detail", args=[conversation.pk])
            ).status_code
            == 404
        )

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_closed_conversation_rejects_new_messages(self):
        conversation = ChatConversation.objects.create(
            owner=self.user,
            state=ChatConversation.State.CLOSED,
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        response = self.post_json(
            reverse("chat-message-list", args=[conversation.pk]),
            {"message": "Noch eine Frage"},
        )

        assert response.status_code == 409

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_job_poll_is_owner_scoped(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        message = ChatMessage.objects.create(
            conversation=conversation, role="user", text="Frage"
        )
        job = ChatJob.objects.create(message=message)
        self.client.logout()
        self.client.force_login(
            get_user_model().objects.create_user(username="other", password="pw")
        )

        assert (
            self.client.get(reverse("chat-job-detail", args=[job.pk])).status_code
            == 404
        )

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_help_answer_is_deterministic_without_model_config(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )

        response = self.post_json(
            reverse("chat-message-list", args=[conversation.pk]),
            {"message": "Wie erfasse ich Ergebnisse?"},
        )

        payload = response.json()
        assert payload["stage"] == "done"
        assert payload["reply"]
        assert all(item["slug"] != "dbaccess" for item in payload["suggestions"])

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_disabled_flag_blocks_mutations_and_reads(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        message = ChatMessage.objects.create(
            conversation=conversation, role="user", text="Frage"
        )
        job = ChatJob.objects.create(message=message)

        with override_settings(CHAT_AGENT_ENABLED=False):
            assert (
                self.client.get(
                    reverse("chat-conversation-detail", args=[conversation.pk])
                ).status_code
                == 503
            )
            assert (
                self.post_json(
                    reverse("chat-message-list", args=[conversation.pk]),
                    {"message": "Frage"},
                ).status_code
                == 503
            )
            assert (
                self.client.get(reverse("chat-job-detail", args=[job.pk])).status_code
                == 503
            )
            assert (
                self.client.post(
                    reverse("chat-conversation-close", args=[conversation.pk])
                ).status_code
                == 503
            )

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_invalid_json_and_too_long_messages_are_rejected(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        url = reverse("chat-message-list", args=[conversation.pk])

        assert (
            self.client.post(url, data="{", content_type="application/json").status_code
            == 400
        )
        assert self.post_json(url, {"message": "x" * 5000}).status_code == 400

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_user_rate_limit_is_enforced(self):
        from django.core.cache import cache

        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        cache.set("chat-rate:{}".format(self.user.pk), 30, 900)

        response = self.post_json(
            reverse("chat-message-list", args=[conversation.pk]),
            {"message": "Frage"},
        )

        assert response.status_code == 429
        cache.delete("chat-rate:{}".format(self.user.pk))

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_anonymous_conversation_gets_a_signed_owner_cookie(self):
        self.client.logout()

        response = self.post_json(reverse("chat-conversation-list"), {})

        assert response.status_code == 201
        assert "chat_owner" in response.cookies
        conversation = ChatConversation.objects.get()
        assert conversation.owner is None
        assert conversation.anonymous_owner

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_anonymous_without_cookie_cannot_read_a_conversation(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        self.client.logout()

        assert (
            self.client.get(
                reverse("chat-conversation-detail", args=[conversation.pk])
            ).status_code
            == 404
        )

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_job_detail_for_anonymous_without_cookie_is_not_found(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        message = ChatMessage.objects.create(
            conversation=conversation, role="user", text="Frage"
        )
        job = ChatJob.objects.create(message=message)
        self.client.logout()

        assert (
            self.client.get(reverse("chat-job-detail", args=[job.pk])).status_code
            == 404
        )

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_job_detail_returns_the_latest_assistant_answer(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        user_message = ChatMessage.objects.create(
            conversation=conversation, role="user", text="Frage"
        )
        assistant = ChatMessage.objects.create(
            conversation=conversation,
            role="assistant",
            text="",
            response={"reply": "Antwort"},
        )
        job = ChatJob.objects.create(message=user_message, response_message=assistant)

        response = self.client.get(reverse("chat-job-detail", args=[job.pk]))

        assert response.status_code == 200
        assert response.json()["reply"] == "Antwort"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_job_detail_handles_an_assistant_message_without_prior_answer(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        assistant = ChatMessage.objects.create(
            conversation=conversation,
            role="assistant",
            text="",
            response={"reply": "Direkt"},
        )
        job = ChatJob.objects.create(message=assistant, response_message=assistant)

        response = self.client.get(reverse("chat-job-detail", args=[job.pk]))

        assert response.json()["reply"] == "Direkt"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_close_is_idempotent(self):
        conversation = ChatConversation.objects.create(
            owner=self.user,
            state=ChatConversation.State.CLOSED,
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        response = self.client.post(
            reverse("chat-conversation-close", args=[conversation.pk])
        )

        assert response.status_code == 200
        assert response.json()["state"] == "closed"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_create_conversation_respects_the_flag(self):
        with override_settings(CHAT_AGENT_ENABLED=False):
            response = self.post_json(reverse("chat-conversation-list"), {})

        assert response.status_code == 503

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_anonymous_with_cookie_can_read_the_own_conversation(self):
        self.client.logout()
        created = self.post_json(reverse("chat-conversation-list"), {}).json()

        response = self.client.get(
            reverse("chat-conversation-detail", args=[created["conversation_id"]])
        )

        assert response.status_code == 200
        assert response.json()["conversation_id"] == created["conversation_id"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_second_anonymous_conversation_reuses_the_signed_owner(self):
        self.client.logout()
        self.post_json(reverse("chat-conversation-list"), {})
        first = ChatConversation.objects.get().anonymous_owner

        self.post_json(reverse("chat-conversation-list"), {})

        assert ChatConversation.objects.count() == 2
        assert set(
            ChatConversation.objects.values_list("anonymous_owner", flat=True)
        ) == {first}

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_conversation_detail_renders_user_and_finished_assistant_turns(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        ChatMessage.objects.create(conversation=conversation, role="user", text="Frage")
        ChatMessage.objects.create(
            conversation=conversation,
            role="assistant",
            text="",
            response={"reply": "Antwort"},
        )
        ChatMessage.objects.create(
            conversation=conversation, role="assistant", text="", response={}
        )

        response = self.client.get(
            reverse("chat-conversation-detail", args=[conversation.pk])
        )

        turns = response.json()["turns"]
        assert turns[0] == {"role": "user", "text": "Frage"}
        assert turns[1] == {
            "role": "assistant",
            "text": "Antwort",
            "suggestions": [],
            "login_url": None,
            "action": None,
            "ticket": None,
            "issue_number": None,
            "issue_url": None,
            "run_id": None,
        }
        assert len(turns) == 2

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_conversation_detail_includes_user_attachments(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        attachment = {
            "name": "a.png",
            "content_type": "image/png",
            "data": "data:image/png;base64,eA==",
        }
        ChatMessage.objects.create(
            conversation=conversation,
            role="user",
            text="Mit Bild",
            client_meta={"attachments": [attachment]},
        )

        response = self.client.get(
            reverse("chat-conversation-detail", args=[conversation.pk])
        )

        assert response.json()["turns"] == [
            {"role": "user", "text": "Mit Bild", "attachments": [attachment]}
        ]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_conversation_detail_keeps_assistant_text(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        ChatMessage.objects.create(
            conversation=conversation, role="assistant", text="Direkt", response={}
        )

        response = self.client.get(
            reverse("chat-conversation-detail", args=[conversation.pk])
        )

        assert response.json()["turns"] == [{"role": "assistant", "text": "Direkt"}]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_conversation_detail_preserves_assistant_links(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        ChatMessage.objects.create(conversation=conversation, role="user", text="Frage")
        ChatMessage.objects.create(
            conversation=conversation,
            role="assistant",
            text="",
            response={
                "reply": "Bitte anmelden.",
                "login_url": "/accounts/login/?next=/help/",
                "suggestions": [
                    {
                        "slug": "gamedays",
                        "title": "Spieltage",
                        "url": "/help/gamedays/",
                    }
                ],
            },
        )

        response = self.client.get(
            reverse("chat-conversation-detail", args=[conversation.pk])
        )

        turn = response.json()["turns"][1]
        assert turn["login_url"] == "/accounts/login/?next=/help/"
        assert turn["suggestions"] == [
            {
                "slug": "gamedays",
                "title": "Spieltage",
                "url": "/help/gamedays/",
            }
        ]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_conversation_detail_reports_a_queued_job(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        message = ChatMessage.objects.create(
            conversation=conversation, role="user", text="Frage"
        )
        job = ChatJob.objects.create(message=message, state=ChatJob.State.QUEUED)

        response = self.client.get(
            reverse("chat-conversation-detail", args=[conversation.pk])
        )

        assert response.json()["pending_job"] == {
            "job_id": job.pk,
            "state": "queued",
        }

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_conversation_detail_reports_a_running_job(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        message = ChatMessage.objects.create(
            conversation=conversation, role="user", text="Frage"
        )
        job = ChatJob.objects.create(message=message, state=ChatJob.State.RUNNING)

        response = self.client.get(
            reverse("chat-conversation-detail", args=[conversation.pk])
        )

        assert response.json()["pending_job"] == {
            "job_id": job.pk,
            "state": "running",
        }

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_conversation_detail_has_no_pending_job_when_finished(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        message = ChatMessage.objects.create(
            conversation=conversation, role="user", text="Frage"
        )
        ChatJob.objects.create(message=message, state=ChatJob.State.DONE)

        response = self.client.get(
            reverse("chat-conversation-detail", args=[conversation.pk])
        )

        assert response.json()["pending_job"] is None

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_conversation_detail_with_no_messages_returns_empty_turns(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )

        response = self.client.get(
            reverse("chat-conversation-detail", args=[conversation.pk])
        )

        assert response.json()["turns"] == []

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_message_to_unknown_conversation_is_not_found(self):
        response = self.post_json(
            reverse("chat-message-list", args=[9999]), {"message": "Frage"}
        )

        assert response.status_code == 404

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_close_unknown_conversation_is_not_found(self):
        assert (
            self.client.post(
                reverse("chat-conversation-close", args=[9999])
            ).status_code
            == 404
        )

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_job_detail_for_anonymous_with_cookie_returns_the_answer(self):
        self.client.logout()
        created = self.post_json(reverse("chat-conversation-list"), {}).json()
        message = self.post_json(
            reverse("chat-message-list", args=[created["conversation_id"]]),
            {"message": "Wie erfasse ich Ergebnisse?"},
        ).json()

        response = self.client.get(reverse("chat-job-detail", args=[message["job_id"]]))

        assert response.status_code == 200
        assert response.json()["reply"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_close_marks_conversation_closed(self):
        conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )

        response = self.client.post(
            reverse("chat-conversation-close", args=[conversation.pk])
        )

        assert response.status_code == 200
        conversation.refresh_from_db()
        assert conversation.state == ChatConversation.State.CLOSED
        assert conversation.closed_at is not None


class ChatRetrievalTests(TestCase):
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_route_message_classifies_app_data_and_bug_intents(self):
        from league_manager.chat_agent.router import route_message

        assert route_message("mein team score heute")["intent"] == "app_data"
        assert route_message("das ist ein bug")["intent"] == "bug_or_feature"
        assert route_message("was ist die scorecard")["action"] == "suggestions"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_aliases_rank_the_dedicated_topic(self):
        from league_manager.chat_agent.help_tools import search_help_topics

        assert search_help_topics("scrorecard", user=None)[0]["slug"] == "scorecard-v2"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_no_match_returns_an_empty_list(self):
        from league_manager.chat_agent.help_tools import search_help_topics

        assert search_help_topics("qqqzzz", user=None) == []

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_staff_only_topics_are_hidden_from_anonymous_users(self):
        from league_manager.chat_agent.help_tools import search_help_topics
        from django.contrib.auth import get_user_model

        staff = get_user_model().objects.create_user(
            username="staff", password="pw", is_staff=True
        )

        assert "dbaccess" not in {
            item["slug"] for item in search_help_topics("dbaccess", user=None)
        }
        assert "dbaccess" in {
            item["slug"] for item in search_help_topics("dbaccess", user=staff)
        }


class ChatModelRegistrationTests(SimpleTestCase):
    def test_chat_models_register_without_importing_chat_modules(self):
        """``pytest --nomigrations`` builds tables from the app registry only.

        A shard that collects no chat test must still know the models, or its
        database is created without the chat tables and unrelated fixtures fail
        on the foreign key.
        """
        code = (
            "import django\n"
            "django.setup()\n"
            "from django.apps import apps\n"
            "assert apps.get_model('league_manager', 'ChatConversation')\n"
        )
        env = dict(os.environ)
        env.setdefault("DJANGO_SETTINGS_MODULE", "league_manager.settings.dev")

        subprocess.run(
            [sys.executable, "-c", code], check=True, env=env, capture_output=True
        )
