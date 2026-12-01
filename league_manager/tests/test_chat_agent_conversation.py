import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from league_manager.chat_agent.models import ChatConversation, ChatJob


@override_settings(CHAT_AGENT_ENABLED=True, OPENCODE_BASE_URL="", OPENCODE_API_KEY="")
class ConversationEndpointTests(TestCase):
    def _post(self, message, **extra):
        payload = {"message": message, "context": "/help/", **extra}
        return self.client.post(
            reverse("chat-agent-chat"),
            data=json.dumps(payload),
            content_type="application/json",
        )

    def test_chat_creates_a_conversation_for_the_first_message(self):
        response = self._post("Was ist die Scorecard?")

        assert response.status_code == 202
        conversation = ChatConversation.objects.get()
        job = ChatJob.objects.get()
        assert response.json()["conversation_id"] == conversation.pk
        assert job.conversation == conversation
        assert conversation.context_key == "/help/"
        assert conversation.state == ChatConversation.State.ACTIVE

    def test_follow_up_reuses_the_same_conversation(self):
        first = self._post("Was ist die Scorecard?").json()
        second = self._post(
            "Wie erfasse ich einen Touchdown?", conversation_id=first["conversation_id"]
        )

        assert second.status_code == 202
        assert second.json()["conversation_id"] == first["conversation_id"]
        assert ChatConversation.objects.count() == 1
        assert ChatJob.objects.count() == 2

    def test_another_user_cannot_reuse_a_conversation(self):
        first = self._post("Was ist die Scorecard?").json()
        self.client.logout()
        self.client.force_login(
            get_user_model().objects.create_user(username="other", password="pw")
        )

        response = self._post(
            "Wie erfasse ich einen Touchdown?",
            conversation_id=first["conversation_id"],
        )

        assert response.status_code == 404
        assert ChatConversation.objects.count() == 1

    def test_history_returns_only_the_owners_turns(self):
        first = self._post("Was ist die Scorecard?").json()
        conversation_id = first["conversation_id"]
        ChatJob.objects.filter(pk=first["job_id"]).update(
            stage=ChatJob.Stage.DONE,
            response={"reply": "Antwort", "topic_slug": "spieltag-v2"},
        )

        response = self.client.get(
            reverse("chat-agent-conversation", args=[conversation_id])
        )

        assert response.status_code == 200
        turns = response.json()["turns"]
        assert turns[0]["role"] == "user"
        assert turns[1]["role"] == "assistant"
        assert turns[1]["text"] == "Antwort"

    def test_conversation_endpoints_require_a_valid_owner(self):
        conversation = ChatConversation.objects.create(
            anonymous_owner="owner-token",
            context_key="/help/",
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        assert (
            self.client.get(
                reverse("chat-agent-conversation", args=[conversation.pk])
            ).status_code
            == 404
        )
        assert (
            self.client.post(
                reverse("chat-agent-conversation-close", args=[conversation.pk])
            ).status_code
            == 404
        )

    @override_settings(CHAT_AGENT_ENABLED=False)
    def test_conversation_endpoints_respect_the_feature_flag(self):
        first = self._post("Was ist die Scorecard?")

        # chat is also flagged off, so use the conversation id it would have had.
        conversation = ChatConversation.objects.create(
            anonymous_owner="owner-token",
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        assert first.status_code == 503
        assert (
            self.client.get(
                reverse("chat-agent-conversation", args=[conversation.pk])
            ).status_code
            == 503
        )
        assert (
            self.client.post(
                reverse("chat-agent-conversation-close", args=[conversation.pk])
            ).status_code
            == 503
        )

    def test_history_includes_only_finished_answers(self):
        first = self._post("Was ist die Scorecard?").json()
        conversation_id = first["conversation_id"]
        ChatJob.objects.create(
            conversation_id=conversation_id,
            anonymous_owner="owner-token",
            message="Noch eine Frage",
            stage=ChatJob.Stage.CLASSIFY,
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        response = self.client.get(
            reverse("chat-agent-conversation", args=[conversation_id])
        )

        turns = response.json()["turns"]
        assert sum(turn["role"] == "user" for turn in turns) == 2
        assert sum(turn["role"] == "assistant" for turn in turns) == 1

    def test_closing_an_already_closed_conversation_is_idempotent(self):
        first = self._post("Was ist die Scorecard?").json()
        url = reverse("chat-agent-conversation-close", args=[first["conversation_id"]])

        assert self.client.post(url).status_code == 200
        assert self.client.post(url).status_code == 200

    def test_close_ends_the_conversation(self):
        first = self._post("Was ist die Scorecard?").json()

        response = self.client.post(
            reverse("chat-agent-conversation-close", args=[first["conversation_id"]])
        )

        assert response.status_code == 200
        conversation = ChatConversation.objects.get()
        assert conversation.state == ChatConversation.State.CLOSED
        assert conversation.closed_at is not None

        follow_up = self._post(
            "Noch eine Frage", conversation_id=first["conversation_id"]
        )
        assert follow_up.status_code == 409


class ConversationWorkerTests(TestCase):
    def _job(self, message, session_id=""):
        conversation = ChatConversation.objects.create(
            anonymous_owner="owner-token",
            context_key="/gamedays/",
            session_id=session_id,
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        return ChatJob.objects.create(
            conversation=conversation,
            message=message,
            stage=ChatJob.Stage.CLASSIFY,
            anonymous_owner="owner-token",
            expires_at=timezone.now() + timedelta(minutes=15),
        )

    @override_settings(
        OPENCODE_BASE_URL="https://opencode.example", OPENCODE_API_KEY="key"
    )
    def test_follow_up_reuses_the_opencode_session(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = self._job("Wie erfasse ich einen Touchdown?", session_id="ses_existing")

        with (
            patch("league_manager.chat_agent.worker.select_topics", return_value=[]),
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"intent": "help", "query": "Touchdown"}',
            ),
            patch(
                "league_manager.chat_agent.worker.prompt_with_session",
                return_value=("Antwort", "ses_existing"),
            ) as model_call,
        ):
            process_chat_jobs()

        wording_call = model_call.call_args_list[-1]
        assert wording_call.kwargs["session_id"] == "ses_existing"
        assert "do not repeat a previous answer" in wording_call.args[0]
        assert job.conversation.session_id == "ses_existing"

    @override_settings(
        OPENCODE_BASE_URL="https://opencode.example", OPENCODE_API_KEY="key"
    )
    def test_new_session_id_is_stored_on_the_conversation(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = self._job("Wie erfasse ich einen Touchdown?")

        with (
            patch("league_manager.chat_agent.worker.select_topics", return_value=[]),
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"intent": "help", "query": "Touchdown"}',
            ),
            patch(
                "league_manager.chat_agent.worker.prompt_with_session",
                return_value=("Antwort", "ses_new"),
            ),
        ):
            process_chat_jobs()

        job.conversation.refresh_from_db()
        assert job.conversation.session_id == "ses_new"

    @override_settings(
        OPENCODE_BASE_URL="https://opencode.example", OPENCODE_API_KEY="key"
    )
    def test_signed_in_bug_report_mentions_the_ticket_button(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        user = get_user_model().objects.create_user(username="reporter", password="pw")
        conversation = ChatConversation.objects.create(
            owner=user,
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        job = ChatJob.objects.create(
            owner=user,
            conversation=conversation,
            message="Ich habe einen Fehler gefunden",
            stage=ChatJob.Stage.CLASSIFY,
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        with patch(
            "league_manager.chat_agent.worker.prompt",
            return_value='{"intent": "bug_or_feature", "query": "Fehler"}',
        ):
            process_chat_jobs()

        job.refresh_from_db()
        assert job.response["action"] == "report"
        assert "Problem melden" in job.response["reply"]
        assert job.response["login_url"] is None

    @override_settings(
        OPENCODE_BASE_URL="https://opencode.example", OPENCODE_API_KEY="key"
    )
    def test_bug_report_intent_gets_app_owned_guidance(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = self._job("Ich habe einen Fehler gefunden, wie melde ich das?")

        with patch(
            "league_manager.chat_agent.worker.prompt",
            return_value='{"intent": "bug_or_feature", "query": "Fehler melden"}',
        ) as model_call:
            process_chat_jobs()

        assert model_call.call_count == 1
        job.refresh_from_db()
        assert job.stage == ChatJob.Stage.DONE
        assert job.response["action"] == "report"
        assert "Problem melden" in job.response["reply"]
