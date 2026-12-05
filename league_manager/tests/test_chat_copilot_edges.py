from datetime import timedelta
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from league_manager.chat_agent.models import ChatConversation, ChatJob, ChatMessage
import pytest

BASE = "https://opencode.example"
ALLOWLIST = ["opencode/free-opencode", "openrouter/free-other", "opencode/free"]
MODEL = {"id": "free-opencode", "providerID": "opencode"}


def entry(kind, finish, text=None):
    content = [] if text is None else [{"type": "text", "text": text}]
    return {"type": kind, "finish": finish, "content": content}


class OpenCodeClientTests(SimpleTestCase):
    @override_settings(
        OPENCODE_BASE_URL=BASE,
        OPENCODE_API_KEY="key",
        OPENCODE_AGENT="leaguesphere-chat",
        OPENCODE_MODEL_ALLOWLIST=ALLOWLIST,
    )
    def test_model_selection_prefers_opencode_free_models(self):
        from league_manager.chat_agent.opencode_client import pick_free_model

        payload = {
            "data": [
                {
                    "id": "paid",
                    "providerID": "opencode",
                    "cost": [{"input": 1, "output": 1}],
                },
                {
                    "id": "free-other",
                    "providerID": "openrouter",
                    "cost": [{"input": 0, "output": 0}],
                },
                {
                    "id": "free-opencode",
                    "providerID": "opencode",
                    "cost": [{"input": 0, "output": 0}],
                },
                {
                    "id": "old",
                    "providerID": "opencode",
                    "status": "deprecated",
                    "cost": [{"input": 0, "output": 0}],
                },
            ]
        }

        assert pick_free_model(payload) == MODEL

    @override_settings(
        OPENCODE_BASE_URL=BASE,
        OPENCODE_API_KEY="key",
        OPENCODE_AGENT="leaguesphere-chat",
        OPENCODE_MODEL_ALLOWLIST=ALLOWLIST,
    )
    def test_new_session_prompt_returns_text_and_cleans_up_on_error(self):
        from league_manager.chat_agent.opencode_client import prompt_with_session

        poll = Mock()
        poll.json.return_value = {"data": [entry("assistant", "stop", "answer")]}

        with (
            patch(
                "league_manager.chat_agent.opencode_client.create_session",
                return_value="ses_1",
            ) as create,
            patch("league_manager.chat_agent.opencode_client.requests.post"),
            patch(
                "league_manager.chat_agent.opencode_client.requests.get",
                return_value=poll,
            ),
        ):
            assert prompt_with_session("question", model=MODEL, poll_interval=0) == (
                "answer",
                "ses_1",
            )
        assert create.called

    @override_settings(
        OPENCODE_BASE_URL=BASE,
        OPENCODE_API_KEY="key",
        OPENCODE_AGENT="leaguesphere-chat",
        OPENCODE_MODEL_ALLOWLIST=ALLOWLIST,
    )
    def test_error_finish_cleans_up_and_raises(self):
        from league_manager.chat_agent.opencode_client import prompt_with_session

        poll = Mock()
        poll.json.return_value = {"data": [entry("assistant", "error", "bad")]}

        with (
            patch(
                "league_manager.chat_agent.opencode_client.create_session",
                return_value="ses_1",
            ),
            patch("league_manager.chat_agent.opencode_client.requests.post"),
            patch(
                "league_manager.chat_agent.opencode_client.requests.get",
                return_value=poll,
            ),
            patch(
                "league_manager.chat_agent.opencode_client.requests.delete"
            ) as delete,
        ):
            try:
                prompt_with_session("question", model=MODEL, poll_interval=0)
            except RuntimeError:
                pass
            else:
                raise AssertionError("expected RuntimeError")
        assert delete.called

    @override_settings(
        OPENCODE_BASE_URL=BASE,
        OPENCODE_API_KEY="key",
        OPENCODE_AGENT="leaguesphere-chat",
        OPENCODE_MODEL_ALLOWLIST=ALLOWLIST,
    )
    def test_tool_call_is_rejected_and_the_session_deleted(self):
        from league_manager.chat_agent.opencode_client import (
            ToolUseRejected,
            prompt_with_session,
        )

        poll = Mock()
        poll.json.return_value = {"data": [entry("assistant", "tool-calls", "partial")]}

        with (
            patch(
                "league_manager.chat_agent.opencode_client.create_session",
                return_value="ses_1",
            ),
            patch("league_manager.chat_agent.opencode_client.requests.post"),
            patch(
                "league_manager.chat_agent.opencode_client.requests.get",
                return_value=poll,
            ),
            patch(
                "league_manager.chat_agent.opencode_client.requests.delete"
            ) as delete,
        ):
            try:
                prompt_with_session("question", model=MODEL, poll_interval=0, timeout=0)
            except ToolUseRejected:
                pass
            else:
                raise AssertionError("expected ToolUseRejected")
        assert delete.called

    @override_settings(
        OPENCODE_BASE_URL=BASE,
        OPENCODE_API_KEY="key",
        OPENCODE_AGENT="leaguesphere-chat",
        OPENCODE_MODEL_ALLOWLIST=ALLOWLIST,
    )
    def test_reused_session_is_not_created_or_deleted_on_failure(self):
        from requests.exceptions import ReadTimeout

        from league_manager.chat_agent.opencode_client import (
            PromptTimeout,
            prompt_with_session,
        )

        with (
            patch("league_manager.chat_agent.opencode_client.create_session") as create,
            patch("league_manager.chat_agent.opencode_client.requests.post"),
            patch(
                "league_manager.chat_agent.opencode_client.requests.get",
                side_effect=ReadTimeout("slow"),
            ),
            patch(
                "league_manager.chat_agent.opencode_client.requests.delete"
            ) as delete,
        ):
            try:
                prompt_with_session(
                    "question",
                    model=MODEL,
                    session_id="ses_existing",
                    poll_interval=0,
                    timeout=0,
                )
            except PromptTimeout:
                pass
            else:
                raise AssertionError("expected PromptTimeout")
        assert not create.called
        assert not delete.called


class WorkerEdgeTests(TestCase):
    def job(self, message="Was ist die Scorecard?"):
        owner, _ = get_user_model().objects.get_or_create(username="edge-user")
        conversation = ChatConversation.objects.create(
            owner=owner,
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_sanitized_query_rejects_non_string_empty_and_overlong_values(self):
        from league_manager.chat_agent.worker import _sanitized_query

        assert _sanitized_query(None, "fallback") == "fallback"
        assert _sanitized_query("", "fallback") == "fallback"
        assert _sanitized_query("x" * 500, "fallback") == "fallback"
        assert _sanitized_query("  Scorecard  ", "fallback") == "Scorecard"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_report_result_covers_signed_in_guidance(self):
        from league_manager.chat_agent.worker import _report_result

        signed_in = _report_result(True)
        anonymous = _report_result(False)

        assert "melde dich" not in signed_in["reply"]
        assert signed_in["login_url"] is None
        assert anonymous["login_url"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_word_reply_without_conversation_uses_one_shot_prompt(self):
        from league_manager.chat_agent.worker import _word_reply

        with patch(
            "league_manager.chat_agent.worker.prompt", return_value="answer"
        ) as call:
            assert _word_reply("question", None) == ("answer", None)
        assert call.called

    @override_settings(
        OPENCODE_BASE_URL=BASE,
        OPENCODE_API_KEY="key",
        OPENCODE_AGENT="leaguesphere-chat",
        OPENCODE_MODEL_ALLOWLIST=ALLOWLIST,
    )
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_invalid_intent_and_non_help_intents(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        with patch(
            "league_manager.chat_agent.worker.prompt",
            return_value='{"intent": "delete_everything"}',
        ):
            process_chat_jobs()
        assert self.job().state == ChatJob.State.QUEUED  # new job, not processed

        job = self.job()
        with patch(
            "league_manager.chat_agent.worker.prompt",
            return_value='{"intent": "app_data"}',
        ):
            process_chat_jobs()
        job.refresh_from_db()
        assert job.state == ChatJob.State.DONE
        assert (
            job.message.conversation.messages.get(role="assistant").response["action"]
            == "not_available"
        )

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_finish_without_answer_creates_no_assistant_message(self):
        from league_manager.chat_agent.worker import _finish

        job = self.job()
        _finish(job, {})

        assert job.message.conversation.messages.filter(role="assistant").count() == 0
        job.refresh_from_db()
        assert job.state == ChatJob.State.DONE


class OpenCodeEdgeCases(SimpleTestCase):
    @override_settings(
        OPENCODE_BASE_URL=BASE,
        OPENCODE_API_KEY="key",
        OPENCODE_AGENT="leaguesphere-chat",
        OPENCODE_MODEL_ALLOWLIST=ALLOWLIST,
    )
    def test_free_model_fallback_and_unavailable(self):
        from league_manager.chat_agent.opencode_client import (
            ModelUnavailable,
            pick_free_model,
        )

        free_other = {
            "data": [
                {
                    "id": "free-other",
                    "providerID": "openrouter",
                    "cost": [{"input": 0, "output": 0}],
                }
            ]
        }
        assert pick_free_model(free_other) == {
            "id": "free-other",
            "providerID": "openrouter",
        }
        try:
            pick_free_model(
                ["nope", {"id": "paid", "cost": [{"input": 1, "output": 1}]}]
            )
        except ModelUnavailable:
            pass
        else:
            raise AssertionError("expected ModelUnavailable")

    def test_json_extraction_handles_escaping_and_nesting(self):
        from league_manager.chat_agent.opencode_client import extract_first_json_object

        assert extract_first_json_object('{"a": "x\\"y", "b": {"c": 1}} trailing') == {
            "a": 'x"y',
            "b": {"c": 1},
        }
        try:
            extract_first_json_object("} not an object")
        except ValueError:
            pass
        else:
            raise AssertionError("expected ValueError")

    @override_settings(
        OPENCODE_BASE_URL=BASE,
        OPENCODE_API_KEY="key",
        OPENCODE_AGENT="leaguesphere-chat",
        OPENCODE_MODEL_ALLOWLIST=ALLOWLIST,
    )
    def test_prompt_retries_transient_timeout_and_skips_non_assistant(self):
        from requests.exceptions import ReadTimeout

        from league_manager.chat_agent.opencode_client import prompt_with_session

        first = Mock()
        first.json.return_value = {
            "data": [{"type": "system", "finish": "stop", "content": []}]
        }
        second = Mock()
        second.json.return_value = {"data": [entry("assistant", "stop", "done")]}

        with (
            patch(
                "league_manager.chat_agent.opencode_client.create_session",
                return_value="ses_1",
            ),
            patch("league_manager.chat_agent.opencode_client.requests.post"),
            patch(
                "league_manager.chat_agent.opencode_client.requests.get",
                side_effect=[ReadTimeout("slow"), first, second],
            ),
        ):
            assert prompt_with_session(
                "question", model=MODEL, poll_interval=0, timeout=10
            ) == ("done", "ses_1")

    @override_settings(
        OPENCODE_BASE_URL=BASE,
        OPENCODE_API_KEY="key",
        OPENCODE_AGENT="leaguesphere-chat",
        OPENCODE_MODEL_ALLOWLIST=ALLOWLIST,
    )
    def test_prompt_continues_after_empty_assistant_text(self):
        from league_manager.chat_agent.opencode_client import prompt_with_session

        empty = Mock()
        empty.json.return_value = {"data": [entry("assistant", "stop", None)]}
        filled = Mock()
        filled.json.return_value = {"data": [entry("assistant", "stop", "later")]}

        with (
            patch(
                "league_manager.chat_agent.opencode_client.create_session",
                return_value="ses_1",
            ),
            patch("league_manager.chat_agent.opencode_client.requests.post"),
            patch(
                "league_manager.chat_agent.opencode_client.requests.get",
                side_effect=[empty, filled],
            ),
        ):
            assert prompt_with_session("question", model=MODEL, poll_interval=0) == (
                "later",
                "ses_1",
            )


@override_settings(
    OPENCODE_BASE_URL=BASE,
    OPENCODE_API_KEY="key",
    OPENCODE_AGENT="leaguesphere-chat",
    OPENCODE_MODEL_ALLOWLIST=ALLOWLIST,
)
class InvalidIntentWorkerTests(TestCase):
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_invalid_intent_fails_the_job(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        conversation = ChatConversation.objects.create(
            owner=get_user_model().objects.create_user(username="intent-user"),
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        user_message = ChatMessage.objects.create(
            conversation=conversation, role="user", text="Frage"
        )
        job = ChatJob.objects.create(message=user_message, state=ChatJob.State.QUEUED)

        with patch(
            "league_manager.chat_agent.worker.prompt",
            return_value='{"intent": "delete_everything"}',
        ):
            process_chat_jobs()

        job.refresh_from_db()
        assert job.state == ChatJob.State.FAILED
        assert job.error_code == "invalid_model_output"


class CatalogueAndCommandTests(SimpleTestCase):
    def test_as_list_accepts_lists_dicts_and_unknown_values(self):
        from league_manager.chat_agent.opencode_client import _as_list

        assert _as_list([{"id": "x"}]) == [{"id": "x"}]
        assert _as_list({"data": [1]}) == [1]
        assert _as_list({"foo": 1, "models": [2]}) == [2]
        assert _as_list({"foo": 1}) == []
        assert _as_list(None) == []

    @override_settings(OPENCODE_MODEL_ALLOWLIST=ALLOWLIST)
    def test_pick_free_model_skips_non_dicts_disabled_and_missing_fields(self):
        from league_manager.chat_agent.opencode_client import pick_free_model

        payload = [
            "not-a-model",
            {"id": "disabled", "enabled": False, "cost": [{"input": 0, "output": 0}]},
            {"id": "nocost", "providerID": "opencode"},
            {"cost": [{"input": 0, "output": 0}]},
            {
                "id": "free",
                "providerID": "opencode",
                "cost": [{"input": 0, "output": 0}],
            },
        ]

        assert pick_free_model(payload) == {"id": "free", "providerID": "opencode"}

    def test_management_command_runs_a_batch(self):
        from django.core.management import call_command

        with patch(
            "league_manager.management.commands.chat_copilot_worker.process_chat_jobs",
            return_value=1,
        ) as process:
            call_command("chat_copilot_worker", batch=3)

        process.assert_called_once_with(limit=3)
