import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from league_manager.chat_agent.models import ChatConversation, ChatJob, ChatMessage
import pytest

BASE = "https://opencode.example"
ALLOWLIST = ["opencode/free-opencode", "openrouter/free-other", "opencode/free"]


def make_job(message, session_id="", owner="worker-user"):
    if owner is not None:
        owner, _ = get_user_model().objects.get_or_create(username=owner)
    conversation = ChatConversation.objects.create(
        owner=owner,
        anonymous_owner="" if owner else "owner-token",
        context_key="help",
        session_id=session_id,
        expires_at=timezone.now() + timedelta(minutes=15),
    )
    user_message = ChatMessage.objects.create(
        conversation=conversation, role="user", text=message
    )
    return ChatJob.objects.create(
        message=user_message,
        state=ChatJob.State.QUEUED,
        expires_at=timezone.now() + timedelta(minutes=15),
    )


@override_settings(
    OPENCODE_BASE_URL=BASE,
    OPENCODE_API_KEY="key",
    OPENCODE_AGENT="leaguesphere-chat",
    OPENCODE_MODEL_ALLOWLIST=ALLOWLIST,
)
class ChatWorkerTests(TestCase):
    def topics(self):
        return [
            {
                "slug": "spieltag-v2",
                "title": "Scorecard v2",
                "summary": "Erfassung am Feld",
                "url": "/help/spieltag-v2/",
            }
        ]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_worker_answers_a_queued_job_and_saves_the_session(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = make_job("whats the scrorecard")

        with (
            patch(
                "league_manager.chat_agent.worker.help_tools.search_help_topics",
                return_value=self.topics(),
            ),
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"intent": "help", "query": "Scorecard"}',
            ),
            patch(
                "league_manager.chat_agent.worker.prompt_with_session",
                return_value=(
                    '{"reply": "Antwort", "topic_slug": "spieltag-v2"}',
                    "ses_1",
                ),
            ) as word_call,
        ):
            process_chat_jobs()

        job.refresh_from_db()
        assert job.state == ChatJob.State.DONE
        assert job.message.conversation.session_id == "ses_1"
        assistant = job.message.conversation.messages.get(role="assistant")
        assert assistant.response["topic_slug"] == "spieltag-v2"
        assert word_call.call_args.kwargs["session_id"] is None
        assert "Scorecard" in word_call.call_args.args[0]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_follow_up_reuses_the_saved_session(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = make_job("Wie erfasse ich einen Touchdown?", session_id="ses_existing")

        with (
            patch(
                "league_manager.chat_agent.worker.help_tools.search_help_topics",
                return_value=self.topics(),
            ),
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"intent": "help", "query": "Touchdown"}',
            ),
            patch(
                "league_manager.chat_agent.worker.prompt_with_session",
                return_value=(
                    '{"reply": "Antwort", "topic_slug": "spieltag-v2"}',
                    "ses_existing",
                ),
            ) as word_call,
        ):
            process_chat_jobs()

        assert word_call.call_args.kwargs["session_id"] == "ses_existing"
        assert "<user_question>" in word_call.call_args.args[0]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_invalid_model_output_marks_the_job_failed(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = make_job("Was ist die Scorecard?")

        with (
            patch(
                "league_manager.chat_agent.worker.help_tools.search_help_topics",
                return_value=self.topics(),
            ),
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"intent": "help", "query": "Scorecard"}',
            ),
            patch(
                "league_manager.chat_agent.worker.prompt_with_session",
                return_value=(
                    '{"reply": "x", "topic_slug": "erfunden"}',
                    "ses_1",
                ),
            ),
        ):
            process_chat_jobs()

        job.refresh_from_db()
        assert job.state == ChatJob.State.FAILED
        assert job.error_code == "invalid_model_output"

    @override_settings(OPENCODE_BASE_URL="", OPENCODE_API_KEY="")
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_unconfigured_worker_falls_back_to_deterministic_help(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = make_job("Wie erfasse ich Ergebnisse?")

        process_chat_jobs()

        job.refresh_from_db()
        assert job.state == ChatJob.State.DONE
        assert job.error_code == "model_unavailable"
        assistant = job.message.conversation.messages.get(role="assistant")
        assert assistant.response["suggestions"]


@override_settings(
    CHAT_AGENT_ENABLED=True,
    OPENCODE_BASE_URL=BASE,
    OPENCODE_API_KEY="key",
    OPENCODE_AGENT="leaguesphere-chat",
    OPENCODE_MODEL_ALLOWLIST=ALLOWLIST,
)
class ConfiguredMessageTests(TestCase):
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_configured_chat_queues_the_job_instead_of_answering_inline(self):
        user = get_user_model().objects.create_user(username="u", password="pw")
        self.client.force_login(user)
        conversation = ChatConversation.objects.create(
            owner=user, expires_at=timezone.now() + timedelta(minutes=15)
        )

        response = self.client.post(
            reverse("chat-message-list", args=[conversation.pk]),
            data=json.dumps({"message": "Was ist die Scorecard?"}),
            content_type="application/json",
        )

        assert response.status_code == 202
        assert response.json()["stage"] == ChatJob.State.QUEUED
        assert ChatJob.objects.get().state == ChatJob.State.QUEUED
        assert ChatMessage.objects.filter(role="assistant").count() == 0


class NoTopicFallbackTests(TestCase):
    @override_settings(
        OPENCODE_BASE_URL=BASE,
        OPENCODE_API_KEY="key",
        OPENCODE_AGENT="leaguesphere-chat",
        OPENCODE_MODEL_ALLOWLIST=ALLOWLIST,
    )
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_no_matching_topic_falls_back_deterministically(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = make_job("völlig unbekannte frage")

        with (
            patch(
                "league_manager.chat_agent.worker.help_tools.search_help_topics",
                return_value=[],
            ),
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"intent": "help", "query": "unbekannt"}',
            ) as decision,
            patch("league_manager.chat_agent.worker.prompt_with_session") as wording,
        ):
            process_chat_jobs()

        job.refresh_from_db()
        assert job.state == ChatJob.State.DONE
        assert job.error_code == "no_help_topic"
        assert not wording.called
        assert decision.call_count == 1


class ClaimTests(TestCase):
    # query-assertion-exempt: behavior test of the claim lock.
    def test_claim_marks_jobs_running_so_a_second_worker_gets_none(self):
        from league_manager.chat_agent.worker import claim_jobs

        job = make_job("Was ist die Scorecard?")

        first = claim_jobs()
        second = claim_jobs()

        assert len(first) == 1
        assert second == []
        job.refresh_from_db()
        assert job.state == ChatJob.State.RUNNING
        assert job.started_at is not None
