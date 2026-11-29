import json
from datetime import timedelta
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from league_manager.chat_agent.models import ChatJob

BASE = "https://opencode.example"


class JsonExtractionTests(SimpleTestCase):
    def test_extract_first_json_object_is_string_aware(self):
        from league_manager.chat_agent.opencode_client import extract_first_json_object

        text = 'intro {"intent": "help", "note": "brace } inside"} trailing'

        assert extract_first_json_object(text) == {
            "intent": "help",
            "note": "brace } inside",
        }


class FreeModelSelectionTests(SimpleTestCase):
    def test_picks_active_cost_zero_model_instead_of_a_pinned_name(self):
        from league_manager.chat_agent.opencode_client import pick_free_model

        payload = {
            "data": [
                {"id": "paid", "active": True, "cost": 1},
                {"id": "free", "active": True, "cost": 0},
                {"id": "retired", "active": False, "cost": 0},
            ]
        }

        assert pick_free_model(payload) == "free"


class PromptContractTests(SimpleTestCase):
    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_prompt_uses_v2_body_and_newest_assistant_entry(self):
        from league_manager.chat_agent.opencode_client import prompt

        post_response = Mock()
        post_response.json.return_value = {"jobId": "j1"}
        poll_response = Mock()
        poll_response.json.return_value = {
            "entries": [
                {"role": "system", "text": "ignore me", "finish": "stop"},
                {"role": "assistant", "text": "newest", "finish": "stop"},
                {"role": "assistant", "text": "older", "finish": "stop"},
            ]
        }

        with (
            patch(
                "league_manager.chat_agent.opencode_client.requests.post",
                return_value=post_response,
            ) as post_call,
            patch(
                "league_manager.chat_agent.opencode_client.requests.get",
                return_value=poll_response,
            ),
        ):
            result = prompt("question", model="free", poll_interval=0)

        assert result == "newest"
        assert post_call.call_args.kwargs["json"]["text"] == "question"
        assert post_call.call_args.kwargs["json"]["model"] == "free"

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_tool_calls_result_is_not_done_and_cleans_up_on_timeout(self):
        from league_manager.chat_agent.opencode_client import prompt

        post_response = Mock()
        post_response.json.return_value = {"jobId": "j1"}
        poll_response = Mock()
        poll_response.json.return_value = {
            "entries": [
                {"role": "assistant", "text": "partial", "finish": "tool-calls"}
            ]
        }

        with (
            patch(
                "league_manager.chat_agent.opencode_client.requests.post",
                return_value=post_response,
            ),
            patch(
                "league_manager.chat_agent.opencode_client.requests.get",
                return_value=poll_response,
            ),
            patch(
                "league_manager.chat_agent.opencode_client.requests.delete"
            ) as delete_call,
            patch(
                "league_manager.chat_agent.opencode_client.requests.post",
                return_value=post_response,
            ),
        ):
            from league_manager.chat_agent.opencode_client import PromptTimeout

            try:
                prompt("question", model="free", poll_interval=0, timeout=0)
            except PromptTimeout:
                pass
            else:
                raise AssertionError("expected PromptTimeout")

        assert delete_call.called


class WorkerTests(TestCase):
    def _job(self, message):
        return ChatJob.objects.create(
            message=message,
            stage=ChatJob.Stage.CLASSIFY,
            anonymous_owner="owner-token",
            expires_at=timezone.now() + timedelta(minutes=15),
        )

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_worker_words_help_answer_from_selected_topics(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = self._job("wie funktioniert der liveticker?")
        topics = [
            {
                "slug": "liveticker",
                "title": "Liveticker",
                "summary": "Live-Ergebnisse",
                "url": "/help/liveticker/",
            }
        ]

        with (
            patch(
                "league_manager.chat_agent.worker.select_topics", return_value=topics
            ),
            patch(
                "league_manager.chat_agent.worker.prompt",
                side_effect=[
                    '{"intent": "help"}',
                    '{"reply": "Antwort", "topic_slug": "liveticker"}',
                ],
            ),
        ):
            process_chat_jobs()

        job.refresh_from_db()
        assert job.stage == ChatJob.Stage.DONE
        assert job.intent == "help"
        assert job.response["reply"] == "Antwort"
        assert job.response["topic_slug"] == "liveticker"

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_invented_topic_slug_falls_back_instead_of_trusting_the_model(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = self._job("wie funktioniert der liveticker?")
        topics = [
            {
                "slug": "liveticker",
                "title": "Liveticker",
                "summary": "",
                "url": "/help/liveticker/",
            }
        ]

        with (
            patch(
                "league_manager.chat_agent.worker.select_topics", return_value=topics
            ),
            patch(
                "league_manager.chat_agent.worker.prompt",
                side_effect=[
                    '{"intent": "help"}',
                    '{"reply": "x", "topic_slug": "erfunden"}',
                ],
            ),
        ):
            process_chat_jobs()

        job.refresh_from_db()
        assert job.stage == ChatJob.Stage.FAILED
        assert job.response["error"] == "invalid_model_output"
        assert job.response["suggestions"] == topics


class ModelRoutingViewTests(TestCase):
    @override_settings(
        CHAT_AGENT_ENABLED=True, OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key"
    )
    def test_ambiguous_help_creates_job_for_the_worker_when_model_is_configured(self):
        response = self.client.post(
            reverse("chat-agent-chat"),
            data=json.dumps({"message": "wie funktioniert der liveticker?"}),
            content_type="application/json",
        )

        assert response.status_code == 202
        job = ChatJob.objects.get()
        assert job.stage == ChatJob.Stage.CLASSIFY
        assert response.json()["stage"] == ChatJob.Stage.CLASSIFY

    @override_settings(
        CHAT_AGENT_ENABLED=True, OPENCODE_BASE_URL="", OPENCODE_API_KEY=""
    )
    def test_unconfigured_model_keeps_the_deterministic_suggestions(self):
        response = self.client.post(
            reverse("chat-agent-chat"),
            data=json.dumps({"message": "wie funktioniert der liveticker?"}),
            content_type="application/json",
        )

        assert response.status_code == 202
        assert response.json()["action"] == "suggestions"
        assert ChatJob.objects.get().stage == ChatJob.Stage.DONE


class JsonExtractionEdgeTests(SimpleTestCase):
    def test_escaped_quote_and_nested_object(self):
        from league_manager.chat_agent.opencode_client import extract_first_json_object

        assert extract_first_json_object('{"a": "x\\"y", "b": {"c": 1}}') == {
            "a": 'x"y',
            "b": {"c": 1},
        }

    def test_unmatched_brace_raises(self):
        from league_manager.chat_agent.opencode_client import extract_first_json_object

        try:
            extract_first_json_object("} no object here")
        except ValueError:
            pass
        else:
            raise AssertionError("expected ValueError")


class PromptEdgeTests(SimpleTestCase):
    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_missing_job_id_raises(self):
        from league_manager.chat_agent.opencode_client import prompt

        post_response = Mock()
        post_response.json.return_value = {}

        with patch(
            "league_manager.chat_agent.opencode_client.requests.post",
            return_value=post_response,
        ):
            try:
                prompt("question", model="free")
            except ValueError:
                pass
            else:
                raise AssertionError("expected ValueError")

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_empty_assistant_text_continues_polling(self):
        from league_manager.chat_agent.opencode_client import prompt

        post_response = Mock()
        post_response.json.return_value = {"jobId": "j1"}
        empty = Mock()
        empty.json.return_value = {
            "entries": [{"role": "assistant", "text": "", "finish": "stop"}]
        }
        filled = Mock()
        filled.json.return_value = {
            "entries": [{"role": "assistant", "text": "done", "finish": "stop"}]
        }

        with (
            patch(
                "league_manager.chat_agent.opencode_client.requests.post",
                return_value=post_response,
            ),
            patch(
                "league_manager.chat_agent.opencode_client.requests.get",
                side_effect=[empty, filled],
            ),
        ):
            assert (
                prompt("question", model="free", poll_interval=0, timeout=10) == "done"
            )


class WorkerEdgeTests(TestCase):
    def _job(self):
        return ChatJob.objects.create(
            message="wie funktioniert der liveticker?",
            stage=ChatJob.Stage.CLASSIFY,
            anonymous_owner="owner-token",
            expires_at=timezone.now() + timedelta(minutes=15),
        )

    @override_settings(OPENCODE_BASE_URL="", OPENCODE_API_KEY="")
    def test_unconfigured_worker_fails_with_suggestions(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = self._job()
        topics = [
            {
                "slug": "liveticker",
                "title": "Liveticker",
                "summary": "",
                "url": "/help/liveticker/",
            }
        ]

        with patch(
            "league_manager.chat_agent.worker.select_topics", return_value=topics
        ):
            process_chat_jobs()

        job.refresh_from_db()
        assert job.stage == ChatJob.Stage.FAILED
        assert job.response["error"] == "model_unavailable"
        assert job.response["suggestions"] == topics

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_intent_outside_allowlist_fails(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = self._job()
        topics = [
            {
                "slug": "liveticker",
                "title": "Liveticker",
                "summary": "",
                "url": "/help/liveticker/",
            }
        ]

        with (
            patch(
                "league_manager.chat_agent.worker.select_topics", return_value=topics
            ),
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"intent": "delete_everything"}',
            ),
        ):
            process_chat_jobs()

        job.refresh_from_db()
        assert job.stage == ChatJob.Stage.FAILED
        assert job.response["error"] == "invalid_model_output"

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_non_help_intent_returns_sign_in_prompt(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = self._job()
        topics = [
            {
                "slug": "liveticker",
                "title": "Liveticker",
                "summary": "",
                "url": "/help/liveticker/",
            }
        ]

        with (
            patch(
                "league_manager.chat_agent.worker.select_topics", return_value=topics
            ),
            patch(
                "league_manager.chat_agent.worker.prompt",
                return_value='{"intent": "bug_or_feature"}',
            ),
        ):
            process_chat_jobs()

        job.refresh_from_db()
        assert job.stage == ChatJob.Stage.DONE
        assert job.response["action"] == "sign_in"

    def test_suggestion_result_without_error_omits_error_key(self):
        from league_manager.chat_agent.worker import _suggestion_result

        assert "error" not in _suggestion_result([])


class CatalogueShapeTests(SimpleTestCase):
    def test_as_list_accepts_list_and_unknown_dict(self):
        from league_manager.chat_agent.opencode_client import _as_list

        assert _as_list([{"id": "x"}]) == [{"id": "x"}]
        assert _as_list({"unrecognised": []}) == []
        assert _as_list(None) == []

    def test_pick_free_model_skips_invalid_and_raises_when_none(self):
        from league_manager.chat_agent.opencode_client import (
            ModelUnavailable,
            pick_free_model,
        )

        payload = [
            "not a model",
            {"id": "retired", "active": False, "cost": 0},
            {"id": "paid", "cost": 1},
            {"cost": 0},
            {"id": "free", "cost": 0},
        ]
        assert pick_free_model(payload) == "free"

        try:
            pick_free_model(["not a model", {"id": "paid", "cost": 2}])
        except ModelUnavailable:
            pass
        else:
            raise AssertionError("expected ModelUnavailable")


class WorkerCommandTests(SimpleTestCase):
    def test_command_processes_one_batch(self):
        from django.core.management import call_command

        with patch(
            "league_manager.management.commands.chat_agent_worker.process_chat_jobs",
            return_value=2,
        ) as process:
            call_command("chat_agent_worker", batch=2)

        process.assert_called_once_with(limit=2)
