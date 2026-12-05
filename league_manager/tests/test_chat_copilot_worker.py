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
            ) as decision,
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
                    '{"reply": "Antwort", "topic_slug": "spieltag-v2"}',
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
                    '{"reply": "Antwort", "topic_slug": "spieltag-v2"}',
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
                    '{"reply": "Antwort", "topic_slug": "spieltag-v2"}',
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
                "slug": "ergebnisse-erfassen",
                "title": "Ergebnisse erfassen",
                "summary": "Touchdown und Spielzüge",
                "url": "/help/ergebnisse-erfassen/",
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
                return_value='{"reply": "Antwort", "topic_slug": "ligatabellen"}',
            ),
        ):
            process_chat_jobs()

        job.refresh_from_db()
        answer = (
            job.message.conversation.messages.filter(role="assistant").last().response
        )
        assert job.state == ChatJob.State.DONE
        assert answer["topic_slug"] == "ergebnisse-erfassen"
        assert answer["suggestions"][0]["slug"] == "ergebnisse-erfassen"
        assert any(
            item.get("url") == "/help/spieltag-v2/" for item in answer["suggestions"]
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
                    '{"reply": "Antwort", "topic_slug": "spieltag-v2"}',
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
            "slug": "ergebnisse-erfassen",
            "title": "Ergebnisse erfassen",
            "summary": "Ergebnisse eintragen",
            "url": "/help/ergebnisse-erfassen/",
        }
        scorecard = {
            "slug": "spieltag-v2",
            "title": "Scorecard v2",
            "summary": "Erfassung am Feld",
            "url": "/help/spieltag-v2/",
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
        assert "/help/ergebnisse-erfassen/" in urls
        assert "/help/spieltag-v2/" in urls

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_help_answer_links_no_extra_topic_when_none_is_named(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = make_job("Wie erfasse ich Ergebnisse?")
        chosen = {
            "slug": "ergebnisse-erfassen",
            "title": "Ergebnisse erfassen",
            "summary": "Ergebnisse eintragen",
            "url": "/help/ergebnisse-erfassen/",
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
        assert [item["slug"] for item in answer["suggestions"]] == [
            "ergebnisse-erfassen"
        ]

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
    def test_signed_in_problem_reports_without_a_login_prompt(self):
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

        assert not decision.called
        answer = job.message.conversation.messages.get(role="assistant").response
        assert answer["action"] == "report"
        assert answer["login_url"] is None
        assert "Problem melden" in answer["reply"]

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
                    '{"reply": "", "topic_slug": "spieltag-v2"}',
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
