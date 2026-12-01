import json
from datetime import timedelta
from unittest.mock import Mock, patch

import requests
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from league_manager.chat_agent import tickets
from league_manager.chat_agent.models import ChatConversation, ChatRun
import pytest

TOKEN = "ghp_test_token"
DRAFT_URL = "chat-ticket-draft-list"
DUPLICATES_URL = "chat-ticket-draft-duplicates"
CONFIRM_URL = "chat-ticket-draft-confirm"
UNDO_URL = "chat-ticket-run-undo"
GET = "league_manager.chat_agent.github_client.requests.get"
POST = "league_manager.chat_agent.github_client.requests.post"
PATCH = "league_manager.chat_agent.github_client.requests.patch"
ISSUE_URL = "https://github.com/dachrisch/leaguesphere/issues/42"


def github_response(payload, status=200):
    return Mock(status_code=status, json=lambda: payload)


def issue_payload(number=42, title="Schedule will not save"):
    return {
        "number": number,
        "title": title,
        "html_url": ISSUE_URL,
        "state": "open",
    }


@override_settings(
    CHAT_AGENT_ENABLED=True,
    GITHUB_TOKEN=TOKEN,
    CHAT_TICKET_DRAFT_DAILY_LIMIT=5,
    CHAT_TICKET_CONFIRM_DAILY_LIMIT=3,
    CHAT_TICKET_UNDO_WINDOW_SECONDS=600,
)
class TicketFlowTestCase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="reporter", password="pw"
        )
        self.client.force_login(self.user)

    def post_json(self, url, payload=None, raw=None):
        data = raw if raw is not None else json.dumps(payload or {})
        return self.client.post(url, data=data, content_type="application/json")

    def draft(self, **overrides):
        payload = {
            "category": "bug",
            "title": "Schedule will not save",
            "body": "The save button does nothing.",
        }
        payload.update(overrides)
        return self.post_json(reverse(DRAFT_URL), payload)

    def draft_data(self, **overrides):
        response = self.draft(**overrides)
        assert response.status_code == 201, response.content
        return response.json()

    def make_run(self, user=None, **overrides):
        values = {
            "owner": user or self.user,
            "action": tickets.ACTION_DRAFT,
            "state": ChatRun.State.DRAFT,
            "payload": {
                "category": "bug",
                "title": "Schedule will not save",
                "body": "The save button does nothing.",
                "labels": ["bug"],
            },
            "payload_hash": "stored-hash",
        }
        values.update(overrides)
        return ChatRun.objects.create(**values)

    def confirm(self, draft, **overrides):
        payload = {
            "payload_hash": draft["payload_hash"],
            "confirm": True,
        }
        payload.update(overrides)
        return self.post_json(reverse(CONFIRM_URL, args=[draft["draft_id"]]), payload)

    def committed(self, number=42):
        with patch(POST, return_value=github_response(issue_payload(number))):
            draft = self.draft_data()
            response = self.confirm(draft)
        assert response.status_code == 201, response.content
        return ChatRun.objects.get(pk=draft["draft_id"])


class TicketAvailabilityTests(TicketFlowTestCase):
    @override_settings(CHAT_AGENT_ENABLED=False)
    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_flow_is_disabled_without_the_feature_flag(self):
        assert self.draft().status_code == 503
        assert self.client.get(reverse(DUPLICATES_URL, args=[1])).status_code == 503
        assert self.post_json(reverse(CONFIRM_URL, args=[1])).status_code == 503
        assert self.post_json(reverse(UNDO_URL, args=[1])).status_code == 503
        assert ChatRun.objects.count() == 0

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_anonymous_gets_sign_in_guidance_and_no_draft(self):
        self.client.logout()

        response = self.draft()

        assert response.status_code == 403
        body = response.json()
        assert body["error"] == "authentication_required"
        assert body["guidance"]
        assert body["login_url"].startswith("/login/")
        assert ChatRun.objects.count() == 0

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_anonymous_cannot_confirm_search_or_undo(self):
        self.client.logout()

        assert self.client.get(reverse(DUPLICATES_URL, args=[1])).status_code == 403
        assert self.post_json(reverse(CONFIRM_URL, args=[1])).status_code == 403
        assert self.post_json(reverse(UNDO_URL, args=[1])).status_code == 403

    @override_settings(GITHUB_TOKEN="")
    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_draft_is_unavailable_without_a_github_token(self):
        response = self.draft()

        assert response.status_code == 503
        assert response.json()["error"] == "ticket_unavailable"
        assert ChatRun.objects.count() == 0

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_config_reports_ticket_support(self):
        response = self.client.get(reverse("chat-config"))

        assert response.status_code == 200
        assert response.json()["ticket"] == {
            "enabled": True,
            "requires_sign_in": True,
        }

    @override_settings(GITHUB_TOKEN="")
    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_config_disables_tickets_without_a_token(self):
        response = self.client.get(reverse("chat-config"))

        assert response.json()["ticket"]["enabled"] is False


class TicketDraftTests(TicketFlowTestCase):
    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_invalid_json_and_non_object_payloads(self):
        assert self.post_json(reverse(DRAFT_URL), raw="not-json").status_code == 400
        assert self.post_json(reverse(DRAFT_URL), raw="[]").status_code == 400
        assert ChatRun.objects.count() == 0

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_unknown_category(self):
        response = self.draft(category="spam")

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_category"
        assert ChatRun.objects.count() == 0

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_invalid_titles(self):
        for title in (None, "", "   ", 42, "x" * 201):
            response = self.draft(title=title)
            assert response.status_code == 400, title
            assert response.json()["error"] == "invalid_title"

        assert ChatRun.objects.count() == 0

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_invalid_bodies(self):
        for body in (None, "", "   ", 42, "x" * 4001):
            response = self.draft(body=body)
            assert response.status_code == 400, body
            assert response.json()["error"] == "invalid_body"

        assert ChatRun.objects.count() == 0

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_invalid_context(self):
        for context in ([], {"unknown": "value"}, {"page": 42}, {"page": "x" * 101}):
            response = self.draft(context=context)
            assert response.status_code == 400, context
            assert response.json()["error"] == "invalid_context"

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_includes_only_bounded_context_in_the_body(self):
        response = self.draft(
            context={"page": "/help/", "league": "Bezirksliga", "season": "2026"}
        )

        assert response.status_code == 201
        body = response.json()["body"]
        assert "Seite: /help/" in body
        assert "Liga: Bezirksliga" in body
        assert "Saison: 2026" in body

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_normalizes_whitespace_before_storing(self):
        response = self.draft(
            title="  Schedule   will not   save  ",
            body="First line  \r\n\r\n\r\nSecond   line\twith tabs",
        )

        data = response.json()
        assert data["title"] == "Schedule will not save"
        assert data["body"] == "First line\n\nSecond line with tabs"

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_redacts_email_and_phone_and_warns(self):
        response = self.draft(
            body="Mail me at reporter@example.org or call +49 30 12345678."
        )

        data = response.json()
        assert "reporter@example.org" not in data["body"]
        assert "+49 30 12345678" not in data["body"]
        assert "reporter@example.org" not in ChatRun.objects.get().payload["body"]
        assert any("personenbezogene" in warning for warning in data["warnings"])
        assert data["pii_warning"]
        assert len(data["payload_hash"]) == 64

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_keeps_short_digit_groups_that_are_not_phone_numbers(self):
        data = self.draft_data(body="Version 12.34 and code 12.3456 stay.")

        assert data["body"] == "Version 12.34 and code 12.3456 stay."
        assert not any("entfernt" in warning for warning in data["warnings"])

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_ignores_empty_context_values(self):
        data = self.draft_data(context={"page": "   ", "league": None})

        assert "Seite:" not in data["body"]
        assert "Liga:" not in data["body"]

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_context_that_pushes_the_body_over_the_limit(self):
        response = self.draft(
            body="x" * 3900,
            context={"page": "y" * 100, "league": "z" * 100, "season": "s" * 100},
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_body"
        assert ChatRun.objects.count() == 0

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_feature_requests_use_the_enhancement_label(self):
        data = self.draft_data(
            category="feature",
            title="Add a print view",
            body="A printable schedule would help.",
        )

        assert data["labels"] == ["enhancement"]
        run = ChatRun.objects.get(pk=data["draft_id"])
        assert run.payload["labels"] == ["enhancement"]
        assert data["pii_warning"]

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_links_an_owned_conversation(self):
        conversation = ChatConversation.objects.create(
            owner=self.user,
            context_key="general",
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        data = self.draft_data(conversation_id=conversation.pk)

        assert ChatRun.objects.get(pk=data["draft_id"]).conversation == conversation

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_foreign_or_unknown_conversations(self):
        other = get_user_model().objects.create_user(username="other", password="pw")
        conversation = ChatConversation.objects.create(
            owner=other,
            context_key="general",
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        assert self.draft(conversation_id=conversation.pk).status_code == 404
        assert self.draft(conversation_id=9999).status_code == 404
        invalid = self.draft(conversation_id="abc")
        assert invalid.status_code == 400
        assert invalid.json()["error"] == "invalid_conversation"

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_updates_an_existing_draft_and_changes_the_hash(self):
        draft = self.draft_data()

        response = self.draft(
            draft_id=draft["draft_id"],
            title="Schedule still will not save",
        )

        assert response.status_code == 200
        updated = response.json()
        assert updated["draft_id"] == draft["draft_id"]
        assert updated["title"] == "Schedule still will not save"
        assert updated["payload_hash"] != draft["payload_hash"]
        assert ChatRun.objects.count() == 1

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_editing_a_failed_draft_resets_confirmation_state(self):
        run = self.make_run(
            state=ChatRun.State.FAILED,
            result={"error": "github_error", "uncertain": False},
            error_code="github_error",
            confirmed_at=timezone.now(),
            confirmed_by=self.user,
        )

        response = self.draft(draft_id=run.pk, body="New details")

        assert response.status_code == 200
        run.refresh_from_db()
        assert run.state == ChatRun.State.DRAFT
        assert run.result == {}
        assert run.error_code == ""
        assert run.confirmed_at is None
        assert run.confirmed_by is None

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_cannot_edit_a_committed_draft(self):
        run = self.committed()

        response = self.draft(draft_id=run.pk, body="Changed")

        assert response.status_code == 409
        assert run.payload["body"] != "Changed"

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_cannot_edit_another_users_draft(self):
        other = get_user_model().objects.create_user(username="other", password="pw")
        run = self.make_run(owner=other)

        assert self.draft(draft_id=run.pk).status_code == 404

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_an_invalid_draft_id(self):
        response = self.draft(draft_id="abc")

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_draft"

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_daily_draft_quota_is_enforced(self):
        for _ in range(5):
            self.make_run()

        response = self.draft()

        assert response.status_code == 429
        assert response.json()["error"] == "rate_limited"
        assert ChatRun.objects.count() == 5


class TicketDuplicateTests(TicketFlowTestCase):
    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_returns_short_matches_and_a_clear_note(self):
        run = self.make_run()
        response_payload = {
            "items": [
                issue_payload(7, "Schedule will not save"),
                issue_payload(8, "Schedule will not save either"),
            ]
        }
        with patch(GET, return_value=github_response(response_payload)) as get:
            response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 200
        data = response.json()
        assert data["available"] is True
        assert [match["number"] for match in data["matches"]] == ["7", "8"]
        assert data["note"]
        query = get.call_args.kwargs["params"]["q"]
        assert "label:bug" in query
        assert "Schedule" in query

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_filters_items_that_do_not_look_like_issues(self):
        run = self.make_run()
        response_payload = {
            "items": [
                {"number": "not-a-number", "html_url": ISSUE_URL, "title": "x"},
                {"number": 9, "html_url": "https://evil.example/9", "title": "x"},
                "garbage",
                issue_payload(10, "Valid match"),
            ]
        }
        with patch(GET, return_value=github_response(response_payload)):
            response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 200
        assert [match["number"] for match in response.json()["matches"]] == ["10"]

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_discloses_search_failure_without_blocking_the_user(self):
        run = self.make_run()
        with patch(GET, side_effect=requests.ConnectionError("boom")):
            response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 502
        data = response.json()
        assert data["error"] == "search_failed"
        assert data["can_proceed"] is True
        assert data["matches"] == []
        assert data["warning"]

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_a_malformed_github_search_response(self):
        run = self.make_run()
        with patch(GET, return_value=github_response({"items": "nope"})):
            response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 502
        assert response.json()["error"] == "search_failed"

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_maps_a_github_rejection_to_a_search_warning(self):
        run = self.make_run()
        with patch(GET, return_value=github_response({"message": "nope"}, status=403)):
            response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 502
        assert response.json()["can_proceed"] is True

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_maps_a_temporary_github_failure_to_a_search_warning(self):
        run = self.make_run()
        with patch(GET, return_value=github_response({"message": "nope"}, status=503)):
            response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 502
        assert response.json()["error"] == "search_failed"

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_returns_at_most_five_matches(self):
        run = self.make_run()
        items = [issue_payload(number, "Match") for number in range(1, 8)]
        with patch(GET, return_value=github_response({"items": items})):
            response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 200
        assert len(response.json()["matches"]) == 5

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_an_unparseable_github_body(self):
        run = self.make_run()
        broken = Mock(status_code=200, json=Mock(side_effect=ValueError("no json")))
        with patch(GET, return_value=broken):
            response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 502

    @override_settings(GITHUB_TOKEN="")
    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_requires_a_github_token(self):
        run = self.make_run()

        response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 503
        assert response.json()["error"] == "ticket_unavailable"

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_is_owner_scoped(self):
        other = get_user_model().objects.create_user(username="other", password="pw")
        run = self.make_run(owner=other)

        assert (
            self.client.get(reverse(DUPLICATES_URL, args=[run.pk])).status_code == 404
        )

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_requires_a_draft_state(self):
        run = self.make_run(state=ChatRun.State.UNDONE)

        assert (
            self.client.get(reverse(DUPLICATES_URL, args=[run.pk])).status_code == 409
        )

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_falls_back_to_a_quoted_title_for_short_text(self):
        run = self.make_run(
            payload={
                "category": "bug",
                "title": "Bug",
                "body": "It",
                "labels": ["bug"],
            }
        )
        with patch(GET, return_value=github_response({"items": []})) as get:
            self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert '"Bug"' in get.call_args.kwargs["params"]["q"]


class TicketConfirmTests(TicketFlowTestCase):
    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_requires_the_exact_hash_and_explicit_confirmation(self):
        draft = self.draft_data()
        url = reverse(CONFIRM_URL, args=[draft["draft_id"]])

        for payload in (
            {},
            {"confirm": True},
            {"payload_hash": draft["payload_hash"]},
            {"payload_hash": draft["payload_hash"], "confirm": "yes"},
            {"payload_hash": 42, "confirm": True},
        ):
            response = self.post_json(url, payload)
            assert response.status_code == 400, payload
            assert response.json()["error"] == "confirmation_required"

        mismatch = self.post_json(url, {"payload_hash": "wrong-hash", "confirm": True})
        assert mismatch.status_code == 400
        assert mismatch.json()["error"] == "payload_mismatch"

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_creates_the_issue_and_records_the_audit_trail(self):
        draft = self.draft_data()
        with patch(POST, return_value=github_response(issue_payload())) as post:
            response = self.confirm(draft)

        assert response.status_code == 201
        assert post.call_args.kwargs["json"]["title"] == "Schedule will not save"
        assert post.call_args.kwargs["json"]["labels"] == ["bug"]
        run = ChatRun.objects.get(pk=draft["draft_id"])
        assert run.state == ChatRun.State.COMMITTED
        assert run.issue_number == "42"
        assert run.issue_url == ISSUE_URL
        assert run.confirmed_by == self.user
        assert run.confirmed_at is not None
        assert run.payload_hash == draft["payload_hash"]
        assert response.json()["undo_url"]

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_replay_is_idempotent(self):
        draft = self.draft_data()
        with patch(POST, return_value=github_response(issue_payload())) as post:
            first = self.confirm(draft)
            second = self.confirm(draft)

        assert first.status_code == 201
        assert second.status_code == 200
        assert post.call_count == 1
        assert second.json()["issue_number"] == "42"

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_replay_with_a_different_hash_is_rejected(self):
        draft = self.draft_data()
        with patch(POST, return_value=github_response(issue_payload())):
            self.confirm(draft)

        response = self.confirm(draft, payload_hash="different")

        assert response.status_code == 400
        assert response.json()["error"] == "payload_mismatch"

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_resumes_a_confirmation_that_was_left_in_progress(self):
        run = self.make_run(
            state=ChatRun.State.CONFIRMING,
            result={"uncertain": True},
            confirmed_at=timezone.now(),
            confirmed_by=self.user,
        )
        with (
            patch(GET, return_value=github_response({"items": [issue_payload(66)]})),
            patch(POST) as post,
        ):
            response = self.post_json(
                reverse(CONFIRM_URL, args=[run.pk]),
                {"payload_hash": "stored-hash", "confirm": True},
            )

        assert response.status_code == 200
        assert response.json()["issue_number"] == "66"
        post.assert_not_called()
        assert ChatRun.objects.get(pk=run.pk).state == ChatRun.State.COMMITTED

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_another_users_draft(self):
        other = get_user_model().objects.create_user(username="other", password="pw")
        run = self.make_run(owner=other)

        with patch(POST) as post:
            response = self.post_json(
                reverse(CONFIRM_URL, args=[run.pk]),
                {"payload_hash": "stored-hash", "confirm": True},
            )

        assert response.status_code == 404
        post.assert_not_called()

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_requires_a_github_token(self):
        draft = self.draft_data()

        with self.settings(GITHUB_TOKEN=""), patch(POST) as post:
            response = self.confirm(draft)

        assert response.status_code == 503
        assert ChatRun.objects.get(pk=draft["draft_id"]).state == ChatRun.State.DRAFT
        post.assert_not_called()

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_invalid_states(self):
        undone = self.make_run(state=ChatRun.State.UNDONE)
        confirming = self.make_run(
            state=ChatRun.State.CONFIRMING, result={"uncertain": False}
        )

        assert (
            self.post_json(
                reverse(CONFIRM_URL, args=[undone.pk]),
                {"payload_hash": "stored-hash", "confirm": True},
            ).status_code
            == 409
        )
        assert (
            self.post_json(
                reverse(CONFIRM_URL, args=[confirming.pk]),
                {"payload_hash": "stored-hash", "confirm": True},
            ).status_code
            == 409
        )

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_revalidates_the_stored_payload(self):
        base = {
            "category": "bug",
            "title": "Schedule will not save",
            "body": "The save button does nothing.",
            "labels": ["bug"],
        }
        variants = [
            [],
            {**base, "category": "spam"},
            {**base, "title": 42},
            {**base, "title": ""},
            {**base, "title": "x" * 201},
            {**base, "body": 42},
            {**base, "body": ""},
            {**base, "body": "x" * 4001},
            {**base, "labels": ["bug", "extra"]},
        ]
        for variant in variants:
            run = self.make_run(payload=variant)
            with patch(POST) as post:
                response = self.post_json(
                    reverse(CONFIRM_URL, args=[run.pk]),
                    {"payload_hash": "stored-hash", "confirm": True},
                )
            assert response.status_code == 400, variant
            assert response.json()["error"] == "invalid_payload"
            post.assert_not_called()

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_daily_confirmation_quota_is_enforced(self):
        for _ in range(3):
            self.make_run(
                state=ChatRun.State.COMMITTED,
                confirmed_at=timezone.now(),
                issue_number="1",
            )
        draft = self.draft_data()

        with patch(POST) as post:
            response = self.confirm(draft)

        assert response.status_code == 429
        post.assert_not_called()

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_handles_a_deterministic_github_failure(self):
        draft = self.draft_data()
        with patch(POST, return_value=github_response({"message": "invalid"}, 422)):
            response = self.confirm(draft)

        assert response.status_code == 502
        assert response.json()["error"] == "github_error"
        assert response.json()["uncertain"] is False
        run = ChatRun.objects.get(pk=draft["draft_id"])
        assert run.state == ChatRun.State.FAILED
        assert run.result["uncertain"] is False
        assert run.error_code == "github_error"
        assert run.issue_number == ""

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_retry_after_an_uncertain_failure_reconciles_before_creating(self):
        draft = self.draft_data()
        with patch(POST, side_effect=requests.ConnectionError("timeout")):
            first = self.confirm(draft)

        assert first.status_code == 502
        assert first.json()["error"] == "github_uncertain"
        assert ChatRun.objects.get(pk=draft["draft_id"]).state == ChatRun.State.FAILED

        with (
            patch(POST, return_value=github_response(issue_payload(number=77))) as post,
            patch(
                GET,
                return_value=github_response(
                    {"items": [issue_payload(number=77, title=draft["title"])]}
                ),
            ),
        ):
            second = self.confirm(draft)

        assert second.status_code == 200
        assert second.json()["issue_number"] == "77"
        post.assert_not_called()
        assert (
            ChatRun.objects.get(pk=draft["draft_id"]).state == ChatRun.State.COMMITTED
        )

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_retry_creates_when_reconciliation_finds_nothing(self):
        draft = self.draft_data()
        with patch(POST, side_effect=requests.ConnectionError("timeout")):
            self.confirm(draft)

        with (
            patch(POST, return_value=github_response(issue_payload(number=78))) as post,
            patch(
                GET,
                return_value=github_response(
                    {
                        "items": [
                            "garbage",
                            issue_payload(number=79, title="Different title"),
                        ]
                    }
                ),
            ),
        ):
            second = self.confirm(draft)

        assert second.status_code == 201
        assert second.json()["issue_number"] == "78"
        assert post.call_count == 1

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_retry_is_blocked_when_reconciliation_search_fails(self):
        draft = self.draft_data()
        with patch(POST, side_effect=requests.ConnectionError("timeout")) as post:
            self.confirm(draft)

        with (
            patch(POST, return_value=github_response(issue_payload())) as retry_post,
            patch(GET, side_effect=requests.ConnectionError("still down")),
        ):
            second = self.confirm(draft)

        assert second.status_code == 502
        assert second.json()["error"] == "github_reconcile_failed"
        assert retry_post.call_count == 0
        assert post.call_count == 1
        run = ChatRun.objects.get(pk=draft["draft_id"])
        assert run.state == ChatRun.State.FAILED
        assert run.result["uncertain"] is True

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_a_malformed_github_create_response(self):
        draft = self.draft_data()
        with patch(POST, return_value=github_response({"html_url": ISSUE_URL})):
            response = self.confirm(draft)

        assert response.status_code == 502
        assert response.json()["uncertain"] is True
        assert ChatRun.objects.get(pk=draft["draft_id"]).state == ChatRun.State.FAILED

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_a_github_create_response_with_a_foreign_url(self):
        draft = self.draft_data()
        payload = {"number": 5, "html_url": "https://evil.example/issues/5"}
        with patch(POST, return_value=github_response(payload)):
            response = self.confirm(draft)

        assert response.status_code == 502
        assert response.json()["uncertain"] is True
        assert ChatRun.objects.get(pk=draft["draft_id"]).issue_number == ""

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_failed_draft_can_be_edited_and_reconfirmed(self):
        draft = self.draft_data()
        with patch(POST, return_value=github_response({"message": "nope"}, 422)):
            self.confirm(draft)

        edited = self.draft(
            draft_id=draft["draft_id"], body="More precise reproduction"
        ).json()
        with patch(
            POST, return_value=github_response(issue_payload(number=80))
        ) as post:
            response = self.confirm(edited)

        assert response.status_code == 201
        assert response.json()["issue_number"] == "80"
        assert post.call_count == 1

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_invalid_json(self):
        draft = self.draft_data()

        response = self.post_json(
            reverse(CONFIRM_URL, args=[draft["draft_id"]]), raw="not-json"
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_json"


class TicketUndoTests(TicketFlowTestCase):
    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_closes_the_issue_and_records_the_audit_trail(self):
        run = self.committed()
        with patch(PATCH, return_value=github_response({"state": "closed"})) as patch_:
            response = self.post_json(
                reverse(UNDO_URL, args=[run.pk]), {"reason": "  Wrong   report "}
            )

        assert response.status_code == 200
        assert patch_.call_args.kwargs["json"]["state"] == "closed"
        run.refresh_from_db()
        assert run.state == ChatRun.State.UNDONE
        assert run.undone_by == self.user
        assert run.undo_reason == "Wrong report"
        assert run.undone_at is not None
        assert run.result["undo"]["state"] == "closed"
        assert response.json()["state"] == "undone"

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_redacts_personal_data_from_the_undo_reason(self):
        run = self.committed()

        with patch(PATCH, return_value=github_response({"state": "closed"})):
            self.post_json(
                reverse(UNDO_URL, args=[run.pk]),
                {"reason": "contact reporter@example.org"},
            )

        run.refresh_from_db()
        assert "reporter@example.org" not in run.undo_reason

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_is_idempotent(self):
        run = self.committed()
        with patch(PATCH, return_value=github_response({"state": "closed"})) as patch_:
            first = self.post_json(reverse(UNDO_URL, args=[run.pk]))
            second = self.post_json(reverse(UNDO_URL, args=[run.pk]))

        assert first.status_code == 200
        assert second.status_code == 200
        assert patch_.call_count == 1

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_requires_a_committed_run(self):
        run = self.make_run()

        assert self.post_json(reverse(UNDO_URL, args=[run.pk])).status_code == 409

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_resumes_an_undo_that_was_left_in_progress(self):
        run = self.make_run(
            state=ChatRun.State.UNDOING,
            confirmed_at=timezone.now(),
            confirmed_by=self.user,
            issue_number="42",
            issue_url=ISSUE_URL,
        )

        with patch(PATCH, return_value=github_response({"state": "closed"})) as patch_:
            response = self.post_json(reverse(UNDO_URL, args=[run.pk]))

        assert response.status_code == 200
        assert patch_.call_count == 1
        assert ChatRun.objects.get(pk=run.pk).state == ChatRun.State.UNDONE

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_is_owner_scoped(self):
        other = get_user_model().objects.create_user(username="other", password="pw")
        run = self.make_run(
            owner=other,
            state=ChatRun.State.COMMITTED,
            confirmed_at=timezone.now(),
            confirmed_by=other,
        )

        assert self.post_json(reverse(UNDO_URL, args=[run.pk])).status_code == 404

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_requires_a_github_token(self):
        run = self.committed()

        with self.settings(GITHUB_TOKEN=""):
            response = self.post_json(reverse(UNDO_URL, args=[run.pk]))

        assert response.status_code == 503
        assert ChatRun.objects.get(pk=run.pk).state == ChatRun.State.COMMITTED

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_undo_window_expires(self):
        run = self.committed()
        run.confirmed_at = timezone.now() - timedelta(minutes=11)
        run.save(update_fields=["confirmed_at"])

        with patch(PATCH) as patch_:
            response = self.post_json(reverse(UNDO_URL, args=[run.pk]))

        assert response.status_code == 409
        assert response.json()["error"] == "undo_window_expired"
        patch_.assert_not_called()

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_requires_a_confirmation_timestamp(self):
        run = self.make_run(state=ChatRun.State.COMMITTED)

        response = self.post_json(reverse(UNDO_URL, args=[run.pk]))

        assert response.status_code == 409
        assert response.json()["error"] == "undo_window_expired"

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_close_failure_preserves_committed_state_and_allows_retry(self):
        run = self.committed()
        with patch(PATCH, side_effect=requests.ConnectionError("timeout")):
            first = self.post_json(reverse(UNDO_URL, args=[run.pk]))

        assert first.status_code == 502
        assert first.json()["error"] == "github_error"
        run.refresh_from_db()
        assert run.state == ChatRun.State.COMMITTED
        assert run.result["undo"]["uncertain"] is True

        with patch(PATCH, return_value=github_response({"state": "closed"})) as patch_:
            second = self.post_json(reverse(UNDO_URL, args=[run.pk]))

        assert second.status_code == 200
        assert patch_.call_count == 1
        assert ChatRun.objects.get(pk=run.pk).state == ChatRun.State.UNDONE

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_maps_a_deterministic_close_failure(self):
        run = self.committed()
        with patch(PATCH, return_value=github_response({"message": "nope"}, 403)):
            response = self.post_json(reverse(UNDO_URL, args=[run.pk]))

        assert response.status_code == 502
        assert response.json()["uncertain"] is False
        assert ChatRun.objects.get(pk=run.pk).state == ChatRun.State.COMMITTED

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_a_malformed_close_response(self):
        run = self.committed()
        with patch(PATCH, return_value=github_response("nope")):
            response = self.post_json(reverse(UNDO_URL, args=[run.pk]))

        assert response.status_code == 502
        assert response.json()["uncertain"] is True

    @pytest.mark.query_assertion_exempt("ticket API/security behavior with stubbed GitHub I/O; query budgets are covered elsewhere.")
    def test_rejects_invalid_json_and_reason(self):
        run = self.committed()
        url = reverse(UNDO_URL, args=[run.pk])

        assert self.post_json(url, raw="not-json").status_code == 400
        assert self.post_json(url, {"reason": 42}).status_code == 400
        assert self.post_json(url, {"reason": "x" * 501}).status_code == 400
        assert ChatRun.objects.get(pk=run.pk).state == ChatRun.State.COMMITTED
