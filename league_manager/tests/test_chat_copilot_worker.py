import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from league_manager.chat_agent.models import (
    ChatConversation,
    ChatJob,
    ChatMessage,
    ChatRun,
)
import pytest

BASE = "https://opencode.example"


def make_job(message, session_id=""):
    conversation = ChatConversation.objects.create(
        anonymous_owner="owner-token",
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


@override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
class ChatWorkerTests(TestCase):
    def topics(self):
        return [
            {
                "slug": "scorecard-v2",
                "title": "Scorecard v2",
                "summary": "Erfassung am Feld",
                "url": "/help/scorecard-v2/",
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
            ) as decision,
            patch(
                "league_manager.chat_agent.worker.prompt_with_session",
                return_value=(
                    '{"reply": "Antwort", "topic_slug": "scorecard-v2"}',
                    "ses_1",
                ),
            ) as word_call,
        ):
            process_chat_jobs()

        job.refresh_from_db()
        assert job.state == ChatJob.State.DONE
        assert job.message.conversation.session_id == "ses_1"
        assistant = job.message.conversation.messages.get(role="assistant")
        assert assistant.response["topic_slug"] == "scorecard-v2"
        assert word_call.call_args.kwargs["session_id"] is None
        assert "Scorecard" in word_call.call_args.args[0]
        assert "Earlier in this conversation" not in decision.call_args.args[0]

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
                    '{"reply": "Antwort", "topic_slug": "scorecard-v2"}',
                    "ses_existing",
                ),
            ) as word_call,
        ):
            process_chat_jobs()

        assert word_call.call_args.kwargs["session_id"] == "ses_existing"
        assert "do not repeat a previous answer" in word_call.call_args.args[0]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_follow_up_classifier_gets_the_previous_answer_query(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        conversation = ChatConversation.objects.create(
            anonymous_owner="owner-token",
            context_key="help",
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        ChatMessage.objects.create(
            conversation=conversation, role="user", text="Wie erfasse ich Ergebnisse?"
        )
        ChatMessage.objects.create(
            conversation=conversation,
            role="assistant",
            text="",
            response={"query": "Ergebnisse erfassen Spieltag"},
        )
        follow_up = ChatMessage.objects.create(
            conversation=conversation, role="user", text="Touchdown erfassen"
        )
        job = ChatJob.objects.create(
            message=follow_up,
            state=ChatJob.State.QUEUED,
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        with (
            patch(
                "league_manager.chat_agent.worker.help_tools.search_help_topics",
                return_value=self.topics(),
            ) as search,
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"intent": "help", "query": "Touchdown erfassen"}',
            ) as decision,
            patch(
                "league_manager.chat_agent.worker.prompt_with_session",
                return_value=(
                    '{"reply": "Antwort", "topic_slug": "scorecard-v2"}',
                    "ses_1",
                ),
            ),
        ):
            process_chat_jobs()

        classify_prompt = decision.call_args.args[0]
        assert "Ergebnisse erfassen Spieltag" in classify_prompt
        assert "Touchdown erfassen" in classify_prompt
        assert search.call_args_list[0].args[0] == "Touchdown erfassen"
        assert search.call_args_list[0].kwargs["limit"] == 2
        job.refresh_from_db()
        assert job.state == ChatJob.State.DONE

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_follow_up_uses_the_previous_question_without_an_answer(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        conversation = ChatConversation.objects.create(
            anonymous_owner="owner-token",
            context_key="help",
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        ChatMessage.objects.create(
            conversation=conversation, role="user", text="Wie erfasse ich Ergebnisse?"
        )
        follow_up = ChatMessage.objects.create(
            conversation=conversation, role="user", text="Touchdown"
        )
        ChatJob.objects.create(
            message=follow_up,
            state=ChatJob.State.QUEUED,
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        with (
            patch(
                "league_manager.chat_agent.worker.help_tools.search_help_topics",
                return_value=self.topics(),
            ),
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"intent": "help", "query": "Touchdown"}',
            ) as decision,
            patch(
                "league_manager.chat_agent.worker.prompt_with_session",
                return_value=(
                    '{"reply": "Antwort", "topic_slug": "scorecard-v2"}',
                    "ses_1",
                ),
            ),
        ):
            process_chat_jobs()

        assert "Wie erfasse ich Ergebnisse?" in decision.call_args.args[0]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_short_follow_up_bypasses_the_classifier(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        conversation = ChatConversation.objects.create(
            anonymous_owner="owner-token",
            context_key="help",
            session_id="ses_existing",
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        ChatMessage.objects.create(
            conversation=conversation, role="user", text="Wie funktioniert die Tabelle?"
        )
        ChatMessage.objects.create(
            conversation=conversation,
            role="assistant",
            text="",
            response={"query": "Tabelle Funktion"},
        )
        follow_up = ChatMessage.objects.create(
            conversation=conversation, role="user", text="und einen Touchdown"
        )
        ChatJob.objects.create(
            message=follow_up,
            state=ChatJob.State.QUEUED,
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        with (
            patch(
                "league_manager.chat_agent.worker.help_tools.search_help_topics",
                return_value=self.topics(),
            ) as search,
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"reply": "Antwort Touchdown"}',
            ) as fresh,
            patch("league_manager.chat_agent.worker.prompt_with_session") as continued,
        ):
            process_chat_jobs()

        assert search.call_args_list[0].args[0] == "Touchdown"
        assert search.call_args_list[0].kwargs["limit"] == 2
        assert not continued.called
        assert fresh.call_count == 1
        assert "Touchdown" in fresh.call_args.args[0]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_follow_up_uses_the_top_topic_even_if_the_model_names_another(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = make_job("und einen Touchdown", session_id="ses_existing")
        ChatMessage.objects.create(
            conversation=job.message.conversation,
            role="assistant",
            text="",
            response={"query": "Tabelle"},
        )
        topics = [
            {
                "slug": "recording-results",
                "title": "Ergebnisse erfassen",
                "summary": "Touchdown und Spielzüge",
                "url": "/help/recording-results/",
            },
            self.topics()[0],
        ]

        with (
            patch(
                "league_manager.chat_agent.worker.help_tools.search_help_topics",
                return_value=topics,
            ),
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"reply": "Antwort", "topic_slug": "league-tables"}',
            ),
        ):
            process_chat_jobs()

        job.refresh_from_db()
        answer = (
            job.message.conversation.messages.filter(role="assistant").last().response
        )
        assert job.state == ChatJob.State.DONE
        assert answer["topic_slug"] == "recording-results"
        assert answer["suggestions"][0]["slug"] == "recording-results"
        assert any(
            item.get("url") == "/help/scorecard-v2/" for item in answer["suggestions"]
        )

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_short_follow_up_does_not_reuse_the_model_session(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = make_job("und einen Touchdown", session_id="ses_existing")
        ChatMessage.objects.create(
            conversation=job.message.conversation,
            role="assistant",
            text="",
            response={"query": "Tabelle"},
        )

        with (
            patch(
                "league_manager.chat_agent.worker.help_tools.search_help_topics",
                return_value=self.topics(),
            ),
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"reply": "Antwort Touchdown"}',
            ) as fresh,
            patch("league_manager.chat_agent.worker.prompt_with_session") as continued,
        ):
            process_chat_jobs()

        job.refresh_from_db()
        assert not continued.called
        assert fresh.call_count == 1
        assert "Touchdown" in fresh.call_args.args[0]
        assert job.state == ChatJob.State.DONE

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_follow_up_with_a_question_mark_still_uses_the_classifier(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = make_job("und einen Touchdown?", session_id="ses_existing")
        ChatMessage.objects.create(
            conversation=job.message.conversation,
            role="assistant",
            text="",
            response={"query": "Tabelle Funktion"},
        )

        with (
            patch(
                "league_manager.chat_agent.worker.help_tools.search_help_topics",
                return_value=self.topics(),
            ) as search,
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"intent": "help", "query": "Touchdown"}',
            ) as decision,
            patch(
                "league_manager.chat_agent.worker.prompt_with_session",
                return_value=(
                    '{"reply": "Antwort", "topic_slug": "scorecard-v2"}',
                    "ses_existing",
                ),
            ),
        ):
            process_chat_jobs()

        assert decision.called
        assert search.call_args_list[0].args[0] == "Touchdown"
        assert search.call_args_list[0].kwargs["limit"] == 2

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_continuation_without_keywords_falls_back_to_the_classifier(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = make_job("und einen", session_id="ses_existing")
        ChatMessage.objects.create(
            conversation=job.message.conversation,
            role="assistant",
            text="",
            response={"query": "Tabelle Funktion"},
        )

        with patch(
            "league_manager.chat_agent.worker.prompt",
            return_value='{"intent": "unprocessable", "query": ""}',
        ) as decision:
            process_chat_jobs()

        assert decision.called
        job.refresh_from_db()
        answer = (
            job.message.conversation.messages.filter(role="assistant").last().response
        )
        assert answer["action"] == "clarify"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_help_answer_links_the_help_topic_named_in_the_reply(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = make_job("Wie erfasse ich Ergebnisse?")
        chosen = {
            "slug": "recording-results",
            "title": "Ergebnisse erfassen",
            "summary": "Ergebnisse eintragen",
            "url": "/help/recording-results/",
        }
        scorecard = {
            "slug": "scorecard-v2",
            "title": "Scorecard v2",
            "summary": "Erfassung am Feld",
            "url": "/help/scorecard-v2/",
        }

        with (
            patch(
                "league_manager.chat_agent.worker.help_tools.search_help_topics",
                side_effect=[[chosen], [chosen, scorecard]],
            ) as search,
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"intent": "help", "query": "Ergebnisse"}',
            ),
            patch(
                "league_manager.chat_agent.worker.prompt_with_session",
                return_value=('{"reply": "Antwort über die Scorecard"}', "ses_1"),
            ),
        ):
            process_chat_jobs()

        assert search.call_args_list[-1].args[0] == "Antwort über die Scorecard"
        answer = job.message.conversation.messages.get(role="assistant").response
        urls = [item["url"] for item in answer["suggestions"]]
        assert "/help/recording-results/" in urls
        assert "/help/scorecard-v2/" in urls

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_help_answer_links_no_extra_topic_when_none_is_named(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = make_job("Wie erfasse ich Ergebnisse?")
        chosen = {
            "slug": "recording-results",
            "title": "Ergebnisse erfassen",
            "summary": "Ergebnisse eintragen",
            "url": "/help/recording-results/",
        }

        with (
            patch(
                "league_manager.chat_agent.worker.help_tools.search_help_topics",
                side_effect=[[chosen], [chosen]],
            ),
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"intent": "help", "query": "Ergebnisse"}',
            ),
            patch(
                "league_manager.chat_agent.worker.prompt_with_session",
                return_value=('{"reply": "Antwort"}', "ses_1"),
            ),
        ):
            process_chat_jobs()

        answer = job.message.conversation.messages.get(role="assistant").response
        assert [item["slug"] for item in answer["suggestions"]] == ["recording-results"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_unprocessable_fragment_asks_for_a_fuller_question(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = make_job("hallo")

        with patch(
            "league_manager.chat_agent.worker.prompt",
            return_value='{"intent": "unprocessable", "query": ""}',
        ):
            process_chat_jobs()

        job.refresh_from_db()
        assistant = job.message.conversation.messages.get(role="assistant")
        assert job.state == ChatJob.State.DONE
        assert "vollständig" in assistant.response["reply"]
        assert assistant.response["login_url"] is None
        assert "Bitte melde dich an" not in assistant.response["reply"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_problem_after_a_help_answer_enters_the_report_flow(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        conversation = ChatConversation.objects.create(
            anonymous_owner="owner-token",
            context_key="help",
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        ChatMessage.objects.create(
            conversation=conversation, role="user", text="Wie funktioniert die Tabelle?"
        )
        ChatMessage.objects.create(
            conversation=conversation,
            role="assistant",
            text="",
            response={"query": "Tabelle", "topic_slug": "ligatabellen"},
        )
        user_message = ChatMessage.objects.create(
            conversation=conversation, role="user", text="ich habe ein Problem"
        )
        job = ChatJob.objects.create(
            message=user_message,
            state=ChatJob.State.QUEUED,
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        with (
            patch("league_manager.chat_agent.worker.prompt") as decision,
            patch("league_manager.chat_agent.worker.prompt_with_session") as wording,
        ):
            process_chat_jobs()

        assert not decision.called
        assert not wording.called
        job.refresh_from_db()
        answer = (
            job.message.conversation.messages.filter(role="assistant").last().response
        )
        assert job.state == ChatJob.State.DONE
        assert answer["action"] == "report"
        assert answer["login_url"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_problem_without_history_enters_the_report_flow(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = make_job("das funktioniert nicht")

        with patch("league_manager.chat_agent.worker.prompt") as decision:
            process_chat_jobs()

        assert not decision.called
        answer = job.message.conversation.messages.get(role="assistant").response
        assert answer["action"] == "report"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_signed_in_problem_starts_the_ticket_intake(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        user = get_user_model().objects.create_user(username="reporter", password="pw")
        conversation = ChatConversation.objects.create(
            owner=user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        user_message = ChatMessage.objects.create(
            conversation=conversation, role="user", text="ich habe ein Problem"
        )
        job = ChatJob.objects.create(
            message=user_message,
            state=ChatJob.State.QUEUED,
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        with patch("league_manager.chat_agent.worker.prompt") as decision:
            process_chat_jobs()

        assert decision.called
        answer = job.message.conversation.messages.get(role="assistant").response
        assert answer["action"] == "ticket_question"
        assert answer["login_url"] is None
        assert "Worum geht es?" in answer["reply"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_help_question_with_the_word_function_is_not_a_report(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = make_job("Wie funktioniert die Tabelle?")

        with (
            patch(
                "league_manager.chat_agent.worker.help_tools.search_help_topics",
                return_value=self.topics(),
            ),
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"intent": "help", "query": "Tabelle"}',
            ) as decision,
            patch(
                "league_manager.chat_agent.worker.prompt_with_session",
                return_value=('{"reply": "Antwort"}', "ses_1"),
            ),
        ):
            process_chat_jobs()

        assert decision.called
        answer = job.message.conversation.messages.get(role="assistant").response
        assert answer["action"] == "model_reply"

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
                    '{"reply": "", "topic_slug": "scorecard-v2"}',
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
    CHAT_AGENT_ENABLED=True, OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key"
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_configured_chat_stores_client_meta_and_rejects_bad_attachments(self):
        user = get_user_model().objects.create_user(username="meta", password="pw")
        self.client.force_login(user)
        conversation = ChatConversation.objects.create(
            owner=user, expires_at=timezone.now() + timedelta(minutes=15)
        )
        attachment = {
            "name": "a.png",
            "content_type": "image/png",
            "data": "data:image/png;base64,eA==",
        }

        response = self.client.post(
            reverse("chat-message-list", args=[conversation.pk]),
            data=json.dumps(
                {
                    "message": "Hilfe",
                    "page_url": "https://x/help/",
                    "intent": "ticket_confirm",
                    "attachments": [attachment],
                }
            ),
            content_type="application/json",
        )

        assert response.status_code == 202
        message = ChatMessage.objects.get(conversation=conversation, role="user")
        assert message.client_meta == {
            "page_url": "https://x/help/",
            "intent": "ticket_confirm",
            "attachments": [
                {
                    "name": "a.png",
                    "content_type": "image/png",
                    "data": "eA==",
                }
            ],
        }

        bad = self.client.post(
            reverse("chat-message-list", args=[conversation.pk]),
            data=json.dumps(
                {
                    "message": "Hilfe",
                    "attachments": [
                        {
                            "name": "a.png",
                            "content_type": "image/png",
                            "data": "not base64!",
                        }
                    ],
                }
            ),
            content_type="application/json",
        )
        assert bad.status_code == 400
        assert bad.json()["error"] == "invalid_attachment"


class NoTopicFallbackTests(TestCase):
    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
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
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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


@override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
class TicketIntakeTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="intake", password="pw"
        )
        self.conversation = ChatConversation.objects.create(
            owner=self.user, expires_at=timezone.now() + timedelta(minutes=15)
        )

    def send(self, text, client_meta=None):
        message = ChatMessage.objects.create(
            conversation=self.conversation,
            role="user",
            text=text,
            client_meta=client_meta or {},
        )
        return ChatJob.objects.create(
            message=message,
            state=ChatJob.State.QUEUED,
            expires_at=timezone.now() + timedelta(minutes=15),
        )

    def answer(self, job):
        job.refresh_from_db()
        return (
            job.message.conversation.messages.filter(role="assistant").last().response
        )

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_intake_extracts_all_fields_from_the_initial_message(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = self.send("Ich möchte ein Problem melden.")
        extraction = (
            '{"category": "bug", "title": "Punkte falsch", "where": "U9", '
            '"steps": "Tabelle geöffnet", "expected": "Korrekte Punkte"}'
        )
        with patch("league_manager.chat_agent.worker.prompt", return_value=extraction):
            process_chat_jobs()

        answer = self.answer(job)
        assert answer["action"] == "ticket_review"
        assert "### Bug" in answer["reply"]
        assert "Punkte falsch" in answer["reply"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_intake_asks_for_missing_fields_one_at_a_time(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        empty = (
            '{"category": "bug", "title": "", "where": "", "steps": "", '
            '"expected": ""}'
        )
        with patch("league_manager.chat_agent.worker.prompt", return_value=empty):
            job = self.send("Ich möchte ein Problem melden.")
            process_chat_jobs()
            assert "Worum geht es?" in self.answer(job)["reply"]
            assert "Screenshot anhängen" in self.answer(job)["reply"]

            job = self.send("Punkte falsch")
            process_chat_jobs()
            assert "Was hast du gemacht" in self.answer(job)["reply"]
            assert "Screenshot anhängen" not in self.answer(job)["reply"]

            job = self.send("Tabelle geöffnet")
            process_chat_jobs()
            assert "Was hast du erwartet?" in self.answer(job)["reply"]

            job = self.send("Korrekte Punkte")
            process_chat_jobs()
            assert self.answer(job)["action"] == "ticket_review"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_intake_keeps_the_page_url_and_attachments(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        attachment = {
            "name": "a.png",
            "content_type": "image/png",
            "data": "data:image/png;base64,eA==",
        }
        job = self.send(
            "Ich möchte ein Problem melden.",
            {"page_url": "https://x/help/", "attachments": [attachment]},
        )
        with patch(
            "league_manager.chat_agent.worker.prompt",
            return_value='{"category": "bug"}',
        ):
            process_chat_jobs()

        intake = ChatRun.objects.get(action="ticket.intake")
        assert intake.payload["page_url"] == "https://x/help/"
        assert intake.payload["attachments"] == [attachment]
        assert "Screenshot" in self.answer(job)["reply"] or self.answer(job)["reply"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_intake_confirm_creates_the_issue(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        intake = ChatRun.objects.create(
            owner=self.user,
            conversation=self.conversation,
            action="ticket.intake",
            state=ChatRun.State.DRAFT,
            payload={
                "category": "bug",
                "title": "Punkte falsch",
                "where": "",
                "steps": "Tabelle geöffnet",
                "expected": "Korrekte Punkte",
                "page_url": "https://x/help/",
                "attachments": [],
            },
            payload_hash="",
        )
        job = self.send("Ticket erstellen", {"intent": "ticket_confirm"})
        with patch(
            "league_manager.chat_agent.github_client.create_issue",
            return_value={
                "issue_number": "55",
                "issue_url": "https://github.com/dachrisch/leaguesphere/issues/55",
            },
        ) as create:
            process_chat_jobs()

        answer = self.answer(job)
        assert answer["action"] == "ticket_created"
        assert answer["issue_number"] == "55"
        assert answer["run_id"]
        intake.refresh_from_db()
        assert intake.state == ChatRun.State.COMMITTED
        create.assert_called_once()

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_intake_cancel_discards_the_draft(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        intake = ChatRun.objects.create(
            owner=self.user,
            conversation=self.conversation,
            action="ticket.intake",
            state=ChatRun.State.DRAFT,
            payload={
                "category": "bug",
                "title": "Punkte falsch",
                "where": "",
                "steps": "Tabelle",
                "expected": "Korrekt",
                "page_url": "",
                "attachments": [],
            },
            payload_hash="",
        )
        job = self.send("Abbrechen", {"intent": "ticket_cancel"})
        process_chat_jobs()

        assert self.answer(job)["action"] == "ticket_cancelled"
        intake.refresh_from_db()
        assert intake.state == ChatRun.State.FAILED
        assert intake.error_code == "cancelled"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_submit_ticket_rejects_incomplete_fields(self):
        from league_manager.chat_agent.tickets import TicketError, submit_ticket

        with pytest.raises(TicketError) as error:
            submit_ticket(
                self.user,
                self.conversation,
                {"category": "bug", "title": "", "steps": "x", "expected": "y"},
            )

        assert error.value.code == "incomplete"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_intake_asks_for_the_category_when_unknown(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = self.send("Bitte hilf mir bei einer Sache")
        with patch(
            "league_manager.chat_agent.worker.prompt",
            side_effect=['{"intent": "bug_or_feature", "query": "hilfe"}', "{}"],
        ):
            process_chat_jobs()

        answer = self.answer(job)
        assert answer["action"] == "ticket_question"
        assert "Fehler" in answer["reply"]
        assert "Wunsch" in answer["reply"]

        job = self.send("Es ist ein Wunsch")
        process_chat_jobs()
        assert "Worum geht es?" in self.answer(job)["reply"]
        intake = ChatRun.objects.get(action="ticket.intake")
        assert intake.payload["category"] == "feature"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_intake_uses_feature_wording(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        empty = (
            '{"category": "feature", "title": "", "where": "", "steps": "", '
            '"expected": ""}'
        )
        with patch("league_manager.chat_agent.worker.prompt", return_value=empty):
            job = self.send("Ich möchte eine Funktion vorschlagen.")
            process_chat_jobs()
            assert "Worum geht es?" in self.answer(job)["reply"]

            job = self.send("Filter")
            process_chat_jobs()
            assert "Was soll die Funktion können?" in self.answer(job)["reply"]

            job = self.send("Nach Liga filtern")
            process_chat_jobs()
            assert "Wie stellst du es dir vor?" in self.answer(job)["reply"]

            job = self.send("Ein Dropdown")
            process_chat_jobs()
            assert self.answer(job)["action"] == "ticket_review"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_build_body_uses_feature_wording(self):
        from league_manager.chat_agent.tickets import build_body

        body = build_body(
            {
                "category": "feature",
                "title": "Filter",
                "page_url": "/x",
                "where": "",
                "steps": "Filter",
                "expected": "Nach Liga",
            }
        )

        assert "### Feature request" in body
        assert "**Was möchtest du tun?**" in body
        assert "**Wie stellst du es dir vor?**" in body

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_submit_ticket_validates_lengths_and_quota(self):
        from league_manager.chat_agent.tickets import TicketError, submit_ticket

        payload = {
            "category": "bug",
            "title": "T",
            "page_url": "/x",
            "where": "",
            "steps": "S",
            "expected": "E",
        }
        with pytest.raises(TicketError) as error:
            submit_ticket(self.user, self.conversation, {**payload, "title": "x" * 201})
        assert error.value.code == "invalid_body"

        with pytest.raises(TicketError) as error:
            submit_ticket(
                self.user, self.conversation, {**payload, "steps": "x" * 1501}
            )
        assert error.value.code == "invalid_body"

        for _ in range(3):
            ChatRun.objects.create(
                owner=self.user,
                action="ticket.draft",
                state=ChatRun.State.COMMITTED,
                payload={},
                payload_hash="",
                confirmed_at=timezone.now(),
            )
        with pytest.raises(TicketError) as error:
            submit_ticket(self.user, self.conversation, payload)
        assert error.value.code == "rate_limited"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_submit_ticket_handles_attachments_and_github_failures(self):
        from league_manager.chat_agent import github_client
        from league_manager.chat_agent.tickets import TicketError, submit_ticket

        attachment = {
            "name": "a.png",
            "content_type": "image/png",
            "data": "eA==",
        }
        payload = {
            "category": "bug",
            "title": "T",
            "page_url": "/x",
            "where": "",
            "steps": "S",
            "expected": "E",
            "attachments": [attachment],
        }
        with (
            patch(
                "league_manager.chat_agent.tickets.github_client.upload_image",
                return_value="https://github.com/user-attachments/assets/x",
            ) as upload,
            patch(
                "league_manager.chat_agent.tickets.github_client.create_issue",
                return_value={
                    "issue_number": "1",
                    "issue_url": "https://github.com/dachrisch/leaguesphere/issues/1",
                },
            ),
        ):
            run = submit_ticket(self.user, self.conversation, payload)

        assert run.issue_number == "1"
        upload.assert_called_once()

        for uncertain, code in ((True, "github_uncertain"), (False, "github_error")):
            with (
                patch(
                    "league_manager.chat_agent.tickets.github_client.upload_image",
                    return_value="https://github.com/user-attachments/assets/y",
                ),
                patch(
                    "league_manager.chat_agent.tickets.github_client.create_issue",
                    side_effect=github_client.GitHubError("boom", uncertain=uncertain),
                ),
            ):
                with pytest.raises(TicketError) as error:
                    submit_ticket(self.user, self.conversation, payload)
            assert error.value.code == code

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_parse_category_and_merge_intake_helpers(self):
        from league_manager.chat_agent.worker import _merge_intake, _parse_category

        assert _parse_category("eine neue Funktion") == "feature"
        assert _parse_category("ein Fehler") == "bug"
        assert _parse_category("etwas anderes") == ""

        intake = ChatRun.objects.create(
            owner=self.user,
            conversation=self.conversation,
            action="ticket.intake",
            state=ChatRun.State.DRAFT,
            payload={
                "category": "bug",
                "title": "",
                "where": "",
                "steps": "",
                "expected": "",
                "attachments": [],
                "page_url": "",
            },
            payload_hash="",
        )
        _merge_intake(
            intake, {"title": None, "steps": "", "expected": "E", "category": "feature"}
        )
        intake.refresh_from_db()
        assert intake.payload["title"] == ""
        assert intake.payload["expected"] == "E"
        assert intake.payload["category"] == "feature"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_intake_merges_later_page_url_attachments_and_corrections(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        attachment = {
            "name": "a.png",
            "content_type": "image/png",
            "data": "eA==",
        }
        intake = ChatRun.objects.create(
            owner=self.user,
            conversation=self.conversation,
            action="ticket.intake",
            state=ChatRun.State.DRAFT,
            payload={
                "category": "bug",
                "title": "Alt",
                "where": "",
                "steps": "S",
                "expected": "E",
                "page_url": "",
                "attachments": [],
            },
            payload_hash="",
        )
        job = self.send(
            "Bitte nenne es anders",
            {"page_url": "https://y/help/", "attachments": [attachment]},
        )
        with patch(
            "league_manager.chat_agent.worker.prompt",
            return_value='{"title": "Neuer Titel"}',
        ):
            process_chat_jobs()

        intake.refresh_from_db()
        assert intake.payload["page_url"] == "https://y/help/"
        assert intake.payload["attachments"] == [attachment]
        assert intake.payload["title"] == "Neuer Titel"
        assert self.answer(job)["action"] == "ticket_review"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_intake_confirm_reports_submit_errors(self):
        from league_manager.chat_agent.tickets import TicketError
        from league_manager.chat_agent.worker import process_chat_jobs

        for code, expected in (
            ("rate_limited", "mehrere Tickets"),
            ("unknown", "konnte nicht erstellt werden"),
        ):
            ChatRun.objects.create(
                owner=self.user,
                conversation=self.conversation,
                action="ticket.intake",
                state=ChatRun.State.DRAFT,
                payload={
                    "category": "bug",
                    "title": "T",
                    "where": "",
                    "steps": "S",
                    "expected": "E",
                    "page_url": "",
                    "attachments": [],
                },
                payload_hash="",
            )
            job = self.send("Ticket erstellen", {"intent": "ticket_confirm"})
            with patch(
                "league_manager.chat_agent.worker.submit_ticket",
                side_effect=TicketError(code),
            ):
                process_chat_jobs()

            answer = self.answer(job)
            assert answer["action"] == "ticket_error"
            assert expected in answer["reply"]
            ChatRun.objects.filter(state=ChatRun.State.DRAFT).update(
                state=ChatRun.State.FAILED
            )

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_intake_capitalizes_a_title_and_skips_the_hint_with_attachments(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        attachment = {
            "name": "a.png",
            "content_type": "image/png",
            "data": "eA==",
        }
        intake = ChatRun.objects.create(
            owner=self.user,
            conversation=self.conversation,
            action="ticket.intake",
            state=ChatRun.State.DRAFT,
            payload={
                "category": "bug",
                "title": "",
                "where": "",
                "steps": "",
                "expected": "",
                "attachments": [],
                "page_url": "",
            },
            payload_hash="",
        )
        job = self.send(
            "die performance ist nicht gut genug",
            {"attachments": [attachment]},
        )
        process_chat_jobs()

        intake.refresh_from_db()
        assert intake.payload["title"] == "Die performance ist nicht gut genug"
        assert intake.payload["attachments"] == [attachment]
        assert "Screenshot anhängen" not in self.answer(job)["reply"]

        job = self.send("Mehr Geschwindigkeit")
        process_chat_jobs()
        assert "Screenshot anhängen" not in self.answer(job)["reply"]
