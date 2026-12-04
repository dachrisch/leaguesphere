import json
from datetime import timedelta
from unittest.mock import Mock, patch

import requests
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from league_manager.chat_agent import github_client, retention, tickets
from league_manager.chat_agent.models import (
    ChatConversation,
    ChatRun,
    ChatTicketSearch,
)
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
BOT = "leaguesphere-bot"


def github_response(payload, status=200):
    return Mock(status_code=status, json=lambda: payload)


def issue_payload(number=42, title="Schedule will not save"):
    return {
        "number": number,
        "title": title,
        "html_url": ISSUE_URL,
        "state": "open",
    }


def created_by(run, number, author=BOT, marker=None):
    """A search hit for the issue ``run`` created: its marker, by ``author``."""
    return {
        **issue_payload(number),
        "body": "text <!-- {} -->".format(marker or tickets._run_marker(run)),
        "user": {"login": author},
    }


def github_get(items, login=BOT):
    """Answer the token's /user lookup, the issues list and the search."""

    def answer(url, **kwargs):
        if url == github_client.USER_URL:
            return github_response({"login": login})
        if url == github_client.issues_url():
            return github_response(items)
        return github_response({"items": items})

    return answer


@override_settings(
    CHAT_AGENT_ENABLED=True,
    CHAT_GITHUB_ISSUES_TOKEN=TOKEN,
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
        github_client._logins.clear()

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
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_flow_is_disabled_without_the_feature_flag(self):
        assert self.draft().status_code == 503
        assert self.client.get(reverse(DUPLICATES_URL, args=[1])).status_code == 503
        assert self.post_json(reverse(CONFIRM_URL, args=[1])).status_code == 503
        assert self.post_json(reverse(UNDO_URL, args=[1])).status_code == 503
        assert ChatRun.objects.count() == 0

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_anonymous_gets_sign_in_guidance_and_no_draft(self):
        self.client.logout()

        response = self.draft()

        assert response.status_code == 403
        body = response.json()
        assert body["error"] == "authentication_required"
        assert body["guidance"]
        assert body["login_url"].startswith("/login/")
        assert ChatRun.objects.count() == 0

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_anonymous_cannot_confirm_search_or_undo(self):
        self.client.logout()

        assert self.client.get(reverse(DUPLICATES_URL, args=[1])).status_code == 403
        assert self.post_json(reverse(CONFIRM_URL, args=[1])).status_code == 403
        assert self.post_json(reverse(UNDO_URL, args=[1])).status_code == 403

    @override_settings(CHAT_GITHUB_ISSUES_TOKEN="")
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_draft_is_unavailable_without_a_github_token(self):
        response = self.draft()

        assert response.status_code == 503
        assert response.json()["error"] == "ticket_unavailable"
        assert ChatRun.objects.count() == 0

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_config_reports_ticket_support(self):
        response = self.client.get(reverse("chat-config"))

        assert response.status_code == 200
        assert response.json()["ticket"] == {
            "enabled": True,
            "requires_sign_in": True,
        }

    @override_settings(CHAT_GITHUB_ISSUES_TOKEN="")
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_config_disables_tickets_without_a_token(self):
        response = self.client.get(reverse("chat-config"))

        assert response.json()["ticket"]["enabled"] is False


class TicketDraftTests(TicketFlowTestCase):
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_rejects_invalid_json_and_non_object_payloads(self):
        assert self.post_json(reverse(DRAFT_URL), raw="not-json").status_code == 400
        assert self.post_json(reverse(DRAFT_URL), raw="[]").status_code == 400
        assert ChatRun.objects.count() == 0

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_rejects_unknown_category(self):
        response = self.draft(category="spam")

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_category"
        assert ChatRun.objects.count() == 0

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_rejects_invalid_titles(self):
        for title in (None, "", "   ", 42, "x" * 201):
            response = self.draft(title=title)
            assert response.status_code == 400, title
            assert response.json()["error"] == "invalid_title"

        assert ChatRun.objects.count() == 0

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_rejects_invalid_bodies(self):
        for body in (None, "", "   ", 42, "x" * 4001):
            response = self.draft(body=body)
            assert response.status_code == 400, body
            assert response.json()["error"] == "invalid_body"

        assert ChatRun.objects.count() == 0

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_rejects_invalid_context(self):
        for context in ([], {"unknown": "value"}, {"page": 42}, {"page": "x" * 101}):
            response = self.draft(context=context)
            assert response.status_code == 400, context
            assert response.json()["error"] == "invalid_context"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_includes_only_bounded_context_in_the_body(self):
        response = self.draft(
            context={"page": "/help/", "league": "Bezirksliga", "season": "2026"}
        )

        assert response.status_code == 201
        body = response.json()["body"]
        assert "Seite: /help/" in body
        assert "Liga: Bezirksliga" in body
        assert "Saison: 2026" in body

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_normalizes_whitespace_before_storing(self):
        response = self.draft(
            title="  Schedule   will not   save  ",
            body="First line  \r\n\r\n\r\nSecond   line\twith tabs",
        )

        data = response.json()
        assert data["title"] == "Schedule will not save"
        assert data["body"] == "First line\n\nSecond line with tabs"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_keeps_short_digit_groups_that_are_not_phone_numbers(self):
        data = self.draft_data(body="Version 12.34 and code 12.3456 stay.")

        assert data["body"] == "Version 12.34 and code 12.3456 stay."
        assert not any("entfernt" in warning for warning in data["warnings"])

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_ignores_empty_context_values(self):
        data = self.draft_data(context={"page": "   ", "league": None})

        assert "Seite:" not in data["body"]
        assert "Liga:" not in data["body"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_rejects_context_that_pushes_the_body_over_the_limit(self):
        response = self.draft(
            body="x" * 3900,
            context={"page": "y" * 100, "league": "z" * 100, "season": "s" * 100},
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_body"
        assert ChatRun.objects.count() == 0

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_links_an_owned_conversation(self):
        conversation = ChatConversation.objects.create(
            owner=self.user,
            context_key="general",
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        data = self.draft_data(conversation_id=conversation.pk)

        assert ChatRun.objects.get(pk=data["draft_id"]).conversation == conversation

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_cannot_edit_a_committed_draft(self):
        run = self.committed()

        response = self.draft(draft_id=run.pk, body="Changed")

        assert response.status_code == 409
        assert run.payload["body"] != "Changed"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_cannot_edit_another_users_draft(self):
        other = get_user_model().objects.create_user(username="other", password="pw")
        run = self.make_run(owner=other)

        assert self.draft(draft_id=run.pk).status_code == 404

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_rejects_an_invalid_draft_id(self):
        response = self.draft(draft_id="abc")

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_draft"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_markdown_that_reaches_other_people_is_neutralized(self):
        data = self.draft_data(
            title="Ping @maintainer",
            body="See ![x](https://evil.example/p.png) and https://evil.example/login",
        )

        assert "@\u200bmaintainer" in data["title"]
        assert "evil.example/p.png" not in data["body"]
        assert "[Bild entfernt]" in data["body"]
        assert "`https://evil.example/login`" in data["body"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_relative_links_and_raw_html_are_neutralized(self):
        data = self.draft_data(
            title="Siehe www.evil.example",
            body="[hier](//evil.example/login) <img src=x> www.evil.example/a",
        )

        assert "`www.evil.example`" in data["title"]
        assert "&lt;" not in data["title"]
        assert "`//evil.example/login)`" in data["body"]
        assert "<img" not in data["body"]
        assert "&lt;img src=x>" in data["body"]
        assert "`www.evil.example/a`" in data["body"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_context_values_are_redacted_and_neutralized(self):
        data = self.draft_data(
            context={
                "page": "@octocat ![x](https://evil.example/p.png)",
                "league": "max@example.org <b>",
            }
        )

        assert "@\u200boctocat" in data["body"]
        assert "evil.example/p.png" not in data["body"]
        assert "max@example.org" not in data["body"]
        assert "&lt;b>" in data["body"]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_daily_draft_quota_is_enforced(self):
        for _ in range(5):
            self.make_run()

        response = self.draft()

        assert response.status_code == 429
        assert response.json()["error"] == "rate_limited"
        assert ChatRun.objects.count() == 5


class TicketDuplicateTests(TicketFlowTestCase):
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_repeat_search_for_the_same_draft_is_served_from_the_run(self):
        run = self.make_run()
        payload = {"items": [issue_payload(7)]}
        url = reverse(DUPLICATES_URL, args=[run.pk])
        with patch(GET, return_value=github_response(payload)) as get:
            first = self.client.get(url)
            second = self.client.get(url)

        assert get.call_count == 1
        assert first.json()["matches"] == second.json()["matches"]
        assert ChatTicketSearch.objects.count() == 1

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_hourly_search_limit_skips_github_but_lets_the_user_proceed(self):
        run = self.make_run()
        for _ in range(2):
            ChatTicketSearch.objects.create(owner=self.user)

        with (
            self.settings(CHAT_TICKET_SEARCH_HOURLY_LIMIT=2),
            patch(GET) as get,
        ):
            response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 429
        assert response.json()["error"] == "search_limited"
        assert response.json()["can_proceed"] is True
        get.assert_not_called()

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_purge_drops_old_search_records(self):
        old = ChatTicketSearch.objects.create(owner=self.user)
        ChatTicketSearch.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(days=2)
        )
        ChatTicketSearch.objects.create(owner=self.user)

        retention.purge_expired()

        assert ChatTicketSearch.objects.count() == 1

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_purge_drops_stale_unpublished_drafts_only(self):
        stale = timezone.now() - timedelta(days=2)
        draft = self.make_run()
        failed = self.make_run(state=ChatRun.State.FAILED, result={"uncertain": False})
        uncertain = self.make_run(
            state=ChatRun.State.FAILED, result={"uncertain": True}
        )
        committed = self.make_run(state=ChatRun.State.COMMITTED, issue_number="1")
        ChatRun.objects.update(updated_at=stale)
        fresh = self.make_run()

        retention.purge_expired()

        remaining = set(ChatRun.objects.values_list("pk", flat=True))
        assert remaining == {uncertain.pk, committed.pk, fresh.pk}
        assert draft.pk not in remaining
        assert failed.pk not in remaining

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_rejects_a_malformed_github_search_response(self):
        run = self.make_run()
        with patch(GET, return_value=github_response({"items": "nope"})):
            response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 502
        assert response.json()["error"] == "search_failed"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_maps_a_github_rejection_to_a_search_warning(self):
        run = self.make_run()
        with patch(GET, return_value=github_response({"message": "nope"}, status=403)):
            response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 502
        assert response.json()["can_proceed"] is True

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_maps_a_temporary_github_failure_to_a_search_warning(self):
        run = self.make_run()
        with patch(GET, return_value=github_response({"message": "nope"}, status=503)):
            response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 502
        assert response.json()["error"] == "search_failed"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_returns_at_most_five_matches(self):
        run = self.make_run()
        items = [issue_payload(number, "Match") for number in range(1, 8)]
        with patch(GET, return_value=github_response({"items": items})):
            response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 200
        assert len(response.json()["matches"]) == 5

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_rejects_an_unparseable_github_body(self):
        run = self.make_run()
        broken = Mock(status_code=200, json=Mock(side_effect=ValueError("no json")))
        with patch(GET, return_value=broken):
            response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 502

    @override_settings(CHAT_GITHUB_ISSUES_TOKEN="")
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_requires_a_github_token(self):
        run = self.make_run()

        response = self.client.get(reverse(DUPLICATES_URL, args=[run.pk]))

        assert response.status_code == 503
        assert response.json()["error"] == "ticket_unavailable"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_is_owner_scoped(self):
        other = get_user_model().objects.create_user(username="other", password="pw")
        run = self.make_run(owner=other)

        assert (
            self.client.get(reverse(DUPLICATES_URL, args=[run.pk])).status_code == 404
        )

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_requires_a_draft_state(self):
        run = self.make_run(state=ChatRun.State.UNDONE)

        assert (
            self.client.get(reverse(DUPLICATES_URL, args=[run.pk])).status_code == 409
        )

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_replay_is_idempotent(self):
        draft = self.draft_data()
        with patch(POST, return_value=github_response(issue_payload())) as post:
            first = self.confirm(draft)
            second = self.confirm(draft)

        assert first.status_code == 201
        assert second.status_code == 200
        assert post.call_count == 1
        assert second.json()["issue_number"] == "42"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_replay_with_a_different_hash_is_rejected(self):
        draft = self.draft_data()
        with patch(POST, return_value=github_response(issue_payload())):
            self.confirm(draft)

        response = self.confirm(draft, payload_hash="different")

        assert response.status_code == 400
        assert response.json()["error"] == "payload_mismatch"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_a_confirmation_still_in_flight_is_not_repeated(self):
        draft = self.draft_data()
        ChatRun.objects.filter(pk=draft["draft_id"]).update(
            state=ChatRun.State.CONFIRMING,
            result={"uncertain": True},
            confirmed_at=timezone.now(),
        )

        with patch(GET) as get, patch(POST) as post:
            response = self.confirm(draft)

        assert response.status_code == 409
        assert response.json()["error"] == "in_progress"
        get.assert_not_called()
        post.assert_not_called()

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_resumes_a_confirmation_that_was_left_in_progress(self):
        run = self.make_run(
            state=ChatRun.State.CONFIRMING,
            result={"uncertain": True},
            confirmed_at=timezone.now() - timedelta(minutes=10),
            confirmed_by=self.user,
        )
        with (
            patch(GET, side_effect=github_get([created_by(run, 66)])),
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_requires_a_github_token(self):
        draft = self.draft_data()

        with self.settings(CHAT_GITHUB_ISSUES_TOKEN=""), patch(POST) as post:
            response = self.confirm(draft)

        assert response.status_code == 503
        assert ChatRun.objects.get(pk=draft["draft_id"]).state == ChatRun.State.DRAFT
        post.assert_not_called()

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_retry_after_an_uncertain_failure_reconciles_before_creating(self):
        draft = self.draft_data()
        with patch(POST, side_effect=requests.ConnectionError("timeout")):
            first = self.confirm(draft)

        assert first.status_code == 502
        assert first.json()["error"] == "github_uncertain"
        assert ChatRun.objects.get(pk=draft["draft_id"]).state == ChatRun.State.FAILED

        run = ChatRun.objects.get(pk=draft["draft_id"])
        with (
            patch(POST, return_value=github_response(issue_payload(number=77))) as post,
            patch(GET, side_effect=github_get([created_by(run, 77)])) as get,
        ):
            second = self.confirm(draft)

        listing = get.call_args_list[-1]
        assert listing.args[0] == github_client.issues_url()
        assert listing.kwargs["params"]["creator"] == BOT

        assert second.status_code == 200
        assert second.json()["issue_number"] == "77"
        post.assert_not_called()
        assert (
            ChatRun.objects.get(pk=draft["draft_id"]).state == ChatRun.State.COMMITTED
        )

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_retry_creates_when_reconciliation_finds_nothing(self):
        draft = self.draft_data()
        with patch(POST, side_effect=requests.ConnectionError("timeout")):
            self.confirm(draft)

        with (
            patch(POST, return_value=github_response(issue_payload(number=78))) as post,
            patch(
                GET,
                side_effect=github_get(
                    ["garbage", issue_payload(number=79, title="Different title")]
                ),
            ),
        ):
            second = self.confirm(draft)

        assert second.status_code == 201
        assert second.json()["issue_number"] == "78"
        assert post.call_count == 1

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_reconcile_ignores_a_same_title_issue_without_the_marker(self):
        draft = self.draft_data()
        with patch(POST, side_effect=requests.ConnectionError("timeout")):
            self.confirm(draft)
        run = ChatRun.objects.get(pk=draft["draft_id"])
        lookalikes = [
            # Someone else's issue with this title and a guessed marker.
            created_by(run, 90, marker="ls-chat-run-000000000000000000000000"),
            # The real marker, quoted by another account.
            created_by(run, 91, author="someone-else"),
            # The real marker, but the hit has no author.
            {**created_by(run, 92), "user": None},
            # The real marker in a pull request by the bot: not an issue.
            {**created_by(run, 95), "pull_request": {"url": "x"}},
        ]

        with (
            patch(POST, return_value=github_response(issue_payload(number=93))) as post,
            patch(GET, side_effect=github_get(lookalikes)),
        ):
            second = self.confirm(draft)

        assert second.status_code == 201
        assert second.json()["issue_number"] == "93"
        assert post.call_count == 1

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_reconcile_fails_safe_when_the_token_login_is_unknown(self):
        draft = self.draft_data()
        with patch(POST, side_effect=requests.ConnectionError("timeout")):
            self.confirm(draft)
        run = ChatRun.objects.get(pk=draft["draft_id"])

        with (
            patch(POST) as post,
            patch(GET, side_effect=github_get([created_by(run, 94)], login=None)),
        ):
            second = self.confirm(draft)

        assert second.status_code == 502
        assert second.json()["error"] == "github_reconcile_failed"
        post.assert_not_called()

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_reconcile_fails_safe_on_a_malformed_issue_list(self):
        draft = self.draft_data()
        with patch(POST, side_effect=requests.ConnectionError("timeout")):
            self.confirm(draft)

        def answer(url, **kwargs):
            if url == github_client.USER_URL:
                return github_response({"login": BOT})
            return github_response({"items": []})

        with patch(POST) as post, patch(GET, side_effect=answer):
            second = self.confirm(draft)

        assert second.status_code == 502
        assert second.json()["error"] == "github_reconcile_failed"
        post.assert_not_called()

    @override_settings(CHAT_TICKET_CONFIRM_DAILY_LIMIT=1)
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_retrying_the_own_confirmation_does_not_count_twice(self):
        draft = self.draft_data()
        with patch(POST, side_effect=requests.ConnectionError("timeout")):
            self.confirm(draft)

        with (
            patch(POST, return_value=github_response(issue_payload(number=80))),
            patch(GET, side_effect=github_get([])),
        ):
            second = self.confirm(draft)

        assert second.status_code == 201
        assert second.json()["issue_number"] == "80"

    @override_settings(CHAT_GITHUB_ISSUES_REPOSITORY="ls-bot/issue-sandbox")
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_issues_go_to_the_configured_repository(self):
        created = {
            **issue_payload(),
            "html_url": "https://github.com/ls-bot/issue-sandbox/issues/42",
        }
        draft = self.draft_data()
        with patch(POST, return_value=github_response(created, 201)) as post:
            response = self.confirm(draft)

        assert response.status_code == 201
        assert post.call_args.args[0] == (
            "https://api.github.com/repos/ls-bot/issue-sandbox/issues"
        )

    @override_settings(CHAT_GITHUB_ISSUES_REPOSITORY="")
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_an_empty_repository_setting_falls_back_to_the_default(self):
        assert github_client.repository() == github_client.DEFAULT_REPOSITORY

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_token_login_is_asked_once(self):
        with patch(GET, side_effect=github_get([])) as get:
            assert github_client.token_login() == BOT
            assert github_client.token_login() == BOT

        assert get.call_count == 1

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_a_draft_awaiting_reconcile_cannot_be_edited(self):
        draft = self.draft_data()
        with patch(POST, side_effect=requests.ConnectionError("timeout")):
            self.confirm(draft)

        response = self.draft(draft_id=draft["draft_id"], body="Edited")

        assert response.status_code == 409
        assert response.json()["error"] == "reconcile_pending"
        assert ChatRun.objects.get(pk=draft["draft_id"]).result["uncertain"] is True

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_published_body_is_quoted_and_carries_an_opaque_footer(self):
        draft = self.draft_data(body="Line one\n\nLine two")
        with patch(POST, return_value=github_response(issue_payload())) as post:
            self.confirm(draft)

        run = ChatRun.objects.get(pk=draft["draft_id"])
        body = post.call_args.kwargs["json"]["body"]
        assert body.startswith(tickets.ISSUE_HEADER)
        assert "> Line one\n>\n> Line two" in body
        assert tickets._run_marker(run) in body
        assert "reporter" not in body
        assert str(self.user.pk) not in body.split("Meldung")[-1].split("<!--")[0]

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_global_daily_confirmation_cap_is_enforced(self):
        other = get_user_model().objects.create_user(username="other", password="pw")
        for _ in range(2):
            self.make_run(
                owner=other,
                state=ChatRun.State.COMMITTED,
                confirmed_at=timezone.now(),
                issue_number="1",
            )
        draft = self.draft_data()

        with self.settings(CHAT_TICKET_GLOBAL_DAILY_LIMIT=2), patch(POST) as post:
            response = self.confirm(draft)

        assert response.status_code == 429
        post.assert_not_called()

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_rejects_a_malformed_github_create_response(self):
        draft = self.draft_data()
        with patch(POST, return_value=github_response({"html_url": ISSUE_URL})):
            response = self.confirm(draft)

        assert response.status_code == 502
        assert response.json()["uncertain"] is True
        assert ChatRun.objects.get(pk=draft["draft_id"]).state == ChatRun.State.FAILED

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_rejects_a_github_create_response_with_a_foreign_url(self):
        draft = self.draft_data()
        payload = {"number": 5, "html_url": "https://evil.example/issues/5"}
        with patch(POST, return_value=github_response(payload)):
            response = self.confirm(draft)

        assert response.status_code == 502
        assert response.json()["uncertain"] is True
        assert ChatRun.objects.get(pk=draft["draft_id"]).issue_number == ""

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_rejects_invalid_json(self):
        draft = self.draft_data()

        response = self.post_json(
            reverse(CONFIRM_URL, args=[draft["draft_id"]]), raw="not-json"
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_json"


class TicketUndoTests(TicketFlowTestCase):
    def setUp(self):
        super().setUp()
        # The undo comment; committed() patches POST itself while it creates.
        self.comment = patch(POST, return_value=github_response({"id": 1})).start()
        self.addCleanup(patch.stopall)

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_closes_the_issue_and_records_the_audit_trail(self):
        run = self.committed()
        with patch(PATCH, return_value=github_response({"state": "closed"})) as patch_:
            response = self.post_json(
                reverse(UNDO_URL, args=[run.pk]), {"reason": "  Wrong   report "}
            )

        assert response.status_code == 200
        sent = patch_.call_args.kwargs["json"]
        assert sent == {"state": "closed", "state_reason": "not_planned"}
        assert self.comment.call_args.args[0].endswith("/issues/42/comments")
        assert self.comment.call_args.kwargs["json"]["body"] == tickets.UNDO_COMMENT
        run.refresh_from_db()
        assert run.state == ChatRun.State.UNDONE
        assert run.undone_by == self.user
        assert run.undo_reason == "Wrong report"
        assert run.undone_at is not None
        assert run.result["undo"]["state"] == "closed"
        assert response.json()["state"] == "undone"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_redacts_personal_data_from_the_undo_reason(self):
        run = self.committed()

        with patch(PATCH, return_value=github_response({"state": "closed"})):
            self.post_json(
                reverse(UNDO_URL, args=[run.pk]),
                {"reason": "contact reporter@example.org"},
            )

        run.refresh_from_db()
        assert "reporter@example.org" not in run.undo_reason

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_is_idempotent(self):
        run = self.committed()
        with patch(PATCH, return_value=github_response({"state": "closed"})) as patch_:
            first = self.post_json(reverse(UNDO_URL, args=[run.pk]))
            second = self.post_json(reverse(UNDO_URL, args=[run.pk]))

        assert first.status_code == 200
        assert second.status_code == 200
        assert patch_.call_count == 1

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_requires_a_committed_run(self):
        run = self.make_run()

        assert self.post_json(reverse(UNDO_URL, args=[run.pk])).status_code == 409

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_is_owner_scoped(self):
        other = get_user_model().objects.create_user(username="other", password="pw")
        run = self.make_run(
            owner=other,
            state=ChatRun.State.COMMITTED,
            confirmed_at=timezone.now(),
            confirmed_by=other,
        )

        assert self.post_json(reverse(UNDO_URL, args=[run.pk])).status_code == 404

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_requires_a_github_token(self):
        run = self.committed()

        with self.settings(CHAT_GITHUB_ISSUES_TOKEN=""):
            response = self.post_json(reverse(UNDO_URL, args=[run.pk]))

        assert response.status_code == 503
        assert ChatRun.objects.get(pk=run.pk).state == ChatRun.State.COMMITTED

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_undo_window_expires(self):
        run = self.committed()
        run.confirmed_at = timezone.now() - timedelta(minutes=11)
        run.save(update_fields=["confirmed_at"])

        with patch(PATCH) as patch_:
            response = self.post_json(reverse(UNDO_URL, args=[run.pk]))

        assert response.status_code == 409
        assert response.json()["error"] == "undo_window_expired"
        patch_.assert_not_called()

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_requires_a_confirmation_timestamp(self):
        run = self.make_run(state=ChatRun.State.COMMITTED)

        response = self.post_json(reverse(UNDO_URL, args=[run.pk]))

        assert response.status_code == 409
        assert response.json()["error"] == "undo_window_expired"

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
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

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_maps_a_deterministic_close_failure(self):
        run = self.committed()
        with patch(PATCH, return_value=github_response({"message": "nope"}, 403)):
            response = self.post_json(reverse(UNDO_URL, args=[run.pk]))

        assert response.status_code == 502
        assert response.json()["uncertain"] is False
        assert ChatRun.objects.get(pk=run.pk).state == ChatRun.State.COMMITTED

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_rejects_a_malformed_close_response(self):
        run = self.committed()
        with patch(PATCH, return_value=github_response("nope")):
            response = self.post_json(reverse(UNDO_URL, args=[run.pk]))

        assert response.status_code == 502
        assert response.json()["uncertain"] is True

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_rejects_invalid_json_and_reason(self):
        run = self.committed()
        url = reverse(UNDO_URL, args=[run.pk])

        assert self.post_json(url, raw="not-json").status_code == 400
        assert self.post_json(url, {"reason": 42}).status_code == 400
        assert self.post_json(url, {"reason": "x" * 501}).status_code == 400
        assert ChatRun.objects.get(pk=run.pk).state == ChatRun.State.COMMITTED
