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


MODEL = {"id": "free-opencode", "providerID": "opencode"}


def _entry(entry_type, finish, text=None):
    content = [] if text is None else [{"type": "text", "text": text}]
    return {"type": entry_type, "finish": finish, "content": content}


class FreeModelSelectionTests(SimpleTestCase):
    def test_picks_active_enabled_cost_zero_model_in_preference_order(self):
        from league_manager.chat_agent.opencode_client import pick_free_model

        payload = {
            "data": [
                {
                    "id": "paid",
                    "providerID": "opencode",
                    "status": "active",
                    "enabled": True,
                    "cost": [{"input": 1, "output": 1}],
                },
                {
                    "id": "free-other",
                    "providerID": "openrouter",
                    "status": "active",
                    "enabled": True,
                    "cost": [{"input": 0, "output": 0}],
                },
                {
                    "id": "free-opencode",
                    "providerID": "opencode",
                    "status": "active",
                    "enabled": True,
                    "cost": [{"input": 0, "output": 0}],
                },
                {
                    "id": "retired",
                    "providerID": "opencode",
                    "status": "deprecated",
                    "enabled": True,
                    "cost": [{"input": 0, "output": 0}],
                },
                {
                    "id": "disabled",
                    "providerID": "opencode",
                    "status": "active",
                    "enabled": False,
                    "cost": [{"input": 0, "output": 0}],
                },
            ]
        }

        assert pick_free_model(payload) == MODEL

    def test_falls_back_to_any_provider_free_model(self):
        from league_manager.chat_agent.opencode_client import pick_free_model

        payload = {
            "data": [
                {
                    "id": "free-other",
                    "providerID": "openrouter",
                    "cost": [{"input": 0, "output": 0}],
                }
            ]
        }

        assert pick_free_model(payload) == {
            "id": "free-other",
            "providerID": "openrouter",
        }


class PromptContractTests(SimpleTestCase):
    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_prompt_uses_session_api_and_newest_assistant_text(self):
        from league_manager.chat_agent.opencode_client import prompt

        with (
            patch(
                "league_manager.chat_agent.opencode_client.create_session",
                return_value="ses_1",
            ) as create,
            patch("league_manager.chat_agent.opencode_client.requests.post") as post,
            patch("league_manager.chat_agent.opencode_client.requests.get") as get,
        ):
            post.return_value.json.return_value = {}
            get.return_value.json.return_value = {
                "data": [
                    _entry("system", "stop"),
                    _entry("assistant", "stop", "newest"),
                    _entry("assistant", "stop", "older"),
                ]
            }
            result = prompt("question", model=MODEL, poll_interval=0)

        assert result == "newest"
        assert create.call_args.args[0] == MODEL
        assert post.call_args.args[0] == BASE + "/api/session/ses_1/prompt"
        assert post.call_args.kwargs["json"] == {"text": "question"}
        assert get.call_args.args[0] == BASE + "/api/session/ses_1/message"

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_tool_calls_result_is_not_done_and_cleans_up_on_timeout(self):
        from league_manager.chat_agent.opencode_client import PromptTimeout, prompt

        with (
            patch(
                "league_manager.chat_agent.opencode_client.create_session",
                return_value="ses_1",
            ),
            patch("league_manager.chat_agent.opencode_client.requests.post") as post,
            patch("league_manager.chat_agent.opencode_client.requests.get") as get,
            patch(
                "league_manager.chat_agent.opencode_client.requests.delete"
            ) as delete,
        ):
            post.return_value.json.return_value = {}
            get.return_value.json.return_value = {
                "data": [_entry("assistant", "tool-calls", "partial")]
            }
            try:
                prompt("question", model=MODEL, poll_interval=0, timeout=0)
            except PromptTimeout:
                pass
            else:
                raise AssertionError("expected PromptTimeout")

        assert post.call_count == 2
        assert delete.call_args.args[0] == BASE + "/api/session/ses_1"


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


class ClassificationSanitisingTests(TestCase):
    def _job(self):
        return ChatJob.objects.create(
            message="whats the scrorecard",
            stage=ChatJob.Stage.CLASSIFY,
            anonymous_owner="owner-token",
            expires_at=timezone.now() + timedelta(minutes=15),
        )

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_classifier_query_drives_topic_selection(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = self._job()
        topics = [
            {
                "slug": "spieltag-v2",
                "title": "Scorecard v2",
                "summary": "Erfassung am Feld",
                "url": "/help/spieltag-v2/",
            },
            {
                "slug": "ergebnisse-erfassen",
                "title": "Ergebnisse erfassen",
                "summary": "Ergebnisse eintragen",
                "url": "/help/ergebnisse-erfassen/",
            },
            {
                "slug": "whats-new-2026",
                "title": "Was ist neu 2026",
                "summary": "Neuerungen",
                "url": "/help/whats-new-2026/",
            },
        ]

        with (
            patch(
                "league_manager.chat_agent.worker.select_topics",
                side_effect=lambda query, limit: topics[:limit],
            ) as select,
            patch(
                "league_manager.chat_agent.worker.prompt",
                side_effect=[
                    '{"intent": "help", "query": "Scorecard"}',
                    '{"reply": "Antwort", "topic_slug": "spieltag-v2"}',
                ],
            ) as model_call,
        ):
            process_chat_jobs()

        select.assert_called_once_with("Scorecard", 2)
        assert '"query"' in model_call.call_args_list[0].args[0]
        wording_prompt = model_call.call_args_list[1].args[0]
        assert "spieltag-v2" in wording_prompt
        assert "ergebnisse-erfassen" in wording_prompt
        assert "whats-new-2026" not in wording_prompt
        job.refresh_from_db()
        assert job.stage == ChatJob.Stage.DONE
        assert job.response["query"] == "Scorecard"
        assert job.response["topic_slugs"] == ["spieltag-v2", "ergebnisse-erfassen"]

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_invalid_sanitized_query_falls_back_to_the_original_question(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = self._job()
        topics = [
            {
                "slug": "getting-started",
                "title": "Erste Schritte",
                "summary": "",
                "url": "/help/getting-started/",
            }
        ]

        with (
            patch(
                "league_manager.chat_agent.worker.select_topics", return_value=topics
            ) as select,
            patch(
                "league_manager.chat_agent.worker.prompt",
                side_effect=[
                    '{"intent": "help", "query": ""}',
                    '{"reply": "Antwort", "topic_slug": "getting-started"}',
                ],
            ),
        ):
            process_chat_jobs()

        select.assert_called_once_with("whats the scrorecard", 2)

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_overlong_sanitized_query_falls_back(self):
        from league_manager.chat_agent.worker import process_chat_jobs

        job = self._job()
        topics = [
            {
                "slug": "getting-started",
                "title": "Erste Schritte",
                "summary": "",
                "url": "/help/getting-started/",
            }
        ]

        with (
            patch(
                "league_manager.chat_agent.worker.select_topics", return_value=topics
            ) as select,
            patch(
                "league_manager.chat_agent.worker.prompt",
                side_effect=[
                    '{"intent": "help", "query": "' + ("x" * 500) + '"}',
                    '{"reply": "Antwort", "topic_slug": "getting-started"}',
                ],
            ),
        ):
            process_chat_jobs()

        select.assert_called_once_with("whats the scrorecard", 2)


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
    def test_create_session_sends_explicit_model_object(self):
        from league_manager.chat_agent.opencode_client import create_session

        with patch("league_manager.chat_agent.opencode_client.requests.post") as post:
            post.return_value.json.return_value = {"data": {"id": "ses_9"}}
            assert create_session(MODEL) == "ses_9"

        assert post.call_args.args[0] == BASE + "/api/session"
        assert post.call_args.kwargs["json"] == {"model": MODEL}

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_error_finish_raises_and_cleans_up(self):
        from league_manager.chat_agent.opencode_client import prompt

        with (
            patch(
                "league_manager.chat_agent.opencode_client.create_session",
                return_value="ses_1",
            ),
            patch("league_manager.chat_agent.opencode_client.requests.post"),
            patch("league_manager.chat_agent.opencode_client.requests.get") as get,
            patch(
                "league_manager.chat_agent.opencode_client.requests.delete"
            ) as delete,
        ):
            get.return_value.json.return_value = {
                "data": [_entry("assistant", "error", "Model unavailable")]
            }
            try:
                prompt("question", model=MODEL, poll_interval=0)
            except RuntimeError as error:
                assert "Model unavailable" in str(error)
            else:
                raise AssertionError("expected RuntimeError")

        assert delete.called

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_poll_retries_a_transient_read_timeout(self):
        from requests.exceptions import ReadTimeout

        from league_manager.chat_agent.opencode_client import prompt

        ok = Mock()
        ok.json.return_value = {"data": [_entry("assistant", "stop", "done")]}

        with (
            patch(
                "league_manager.chat_agent.opencode_client.create_session",
                return_value="ses_1",
            ),
            patch("league_manager.chat_agent.opencode_client.requests.post"),
            patch(
                "league_manager.chat_agent.opencode_client.requests.get",
                side_effect=[ReadTimeout("slow"), ok],
            ),
        ):
            assert (
                prompt("question", model=MODEL, poll_interval=0, timeout=10) == "done"
            )

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_poll_timeout_exception_stops_the_job(self):
        from requests.exceptions import ReadTimeout

        from league_manager.chat_agent.opencode_client import PromptTimeout, prompt

        with (
            patch(
                "league_manager.chat_agent.opencode_client.create_session",
                return_value="ses_1",
            ),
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
                prompt("question", model=MODEL, poll_interval=0, timeout=0)
            except PromptTimeout:
                pass
            else:
                raise AssertionError("expected PromptTimeout")

        assert delete.called

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_reused_session_returns_reply_without_creating_a_session(self):
        from league_manager.chat_agent.opencode_client import prompt_with_session

        poll = Mock()
        poll.json.return_value = {"data": [_entry("assistant", "stop", "follow-up")]}

        with (
            patch("league_manager.chat_agent.opencode_client.create_session") as create,
            patch("league_manager.chat_agent.opencode_client.requests.post"),
            patch(
                "league_manager.chat_agent.opencode_client.requests.get",
                return_value=poll,
            ),
        ):
            reply, session_id = prompt_with_session(
                "question", model=MODEL, session_id="ses_existing", poll_interval=0
            )

        assert (reply, session_id) == ("follow-up", "ses_existing")
        assert not create.called

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_reused_session_is_not_deleted_on_failure(self):
        from league_manager.chat_agent.opencode_client import (
            PromptTimeout,
            prompt_with_session,
        )

        with (
            patch("league_manager.chat_agent.opencode_client.create_session") as create,
            patch("league_manager.chat_agent.opencode_client.requests.post"),
            patch("league_manager.chat_agent.opencode_client.requests.get") as get,
            patch(
                "league_manager.chat_agent.opencode_client.requests.delete"
            ) as delete,
        ):
            get.return_value.json.return_value = {
                "data": [_entry("assistant", "tool-calls", "partial")]
            }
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

    @override_settings(OPENCODE_BASE_URL=BASE, OPENCODE_API_KEY="key")
    def test_empty_assistant_text_continues_polling(self):
        from league_manager.chat_agent.opencode_client import prompt

        empty = Mock()
        empty.json.return_value = {"data": [_entry("assistant", "stop", None)]}
        filled = Mock()
        filled.json.return_value = {"data": [_entry("assistant", "stop", "done")]}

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
            assert (
                prompt("question", model=MODEL, poll_interval=0, timeout=10) == "done"
            )


class WorkerEdgeTests(TestCase):
    def test_worker_does_not_hold_a_transaction_while_calling_the_model(self):
        from django.db import connection

        from league_manager.chat_agent.worker import process_chat_jobs

        self._job()
        observed = []
        before = len(connection.savepoint_ids)

        def inspect(job):
            observed.append(len(connection.savepoint_ids))

        with patch("league_manager.chat_agent.worker.process_job", side_effect=inspect):
            process_chat_jobs()

        assert observed == [before]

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
                return_value='{"intent": "app_data"}',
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
            {
                "id": "retired",
                "status": "deprecated",
                "cost": [{"input": 0, "output": 0}],
            },
            {"id": "paid", "cost": [{"input": 1, "output": 1}]},
            {"id": "no-cost", "providerID": "opencode"},
            {"cost": [{"input": 0, "output": 0}]},
            {
                "id": "free",
                "providerID": "opencode",
                "cost": [{"input": 0, "output": 0}],
            },
        ]
        assert pick_free_model(payload) == {"id": "free", "providerID": "opencode"}

        try:
            pick_free_model(
                ["not a model", {"id": "paid", "cost": [{"input": 2, "output": 2}]}]
            )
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
