import json
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from league_manager.chat_agent.models import ChatRun

TOKEN = "ghp_test_token"


@override_settings(
    CHAT_AGENT_ENABLED=True,
    GITHUB_TOKEN=TOKEN,
    OPENCODE_BASE_URL="",
    OPENCODE_API_KEY="",
)
class TicketFlowTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="reporter", password="pw"
        )
        self.client.force_login(self.user)

    def _draft(self, **overrides):
        payload = {
            "category": "bug",
            "title": "Schedule will not save",
            "body": "Contact me at reporter@example.org",
        }
        payload.update(overrides)
        return self.client.post(
            reverse("chat-agent-ticket-draft"),
            data=json.dumps(payload),
            content_type="application/json",
        )

    def test_draft_requires_authentication(self):
        self.client.logout()

        response = self._draft()

        assert response.status_code == 403
        assert ChatRun.objects.count() == 0

    def test_draft_validates_category_and_length(self):
        assert self._draft(category="spam").status_code == 400
        assert self._draft(title="").status_code == 400
        assert self._draft(body="x" * 5000).status_code == 400
        assert ChatRun.objects.count() == 0

    def test_draft_Redacts_personal_data_before_public_issue(self):
        response = self._draft()

        assert response.status_code == 201
        data = response.json()
        assert "reporter@example.org" not in data["body"]
        assert data["warning"]
        run = ChatRun.objects.get()
        assert run.state == "draft"
        assert run.owner == self.user
        assert run.payload["body"] == data["body"]

    @patch("league_manager.chat_agent.github_client.requests.post")
    def test_confirm_writes_issue_once_and_records_run(self, post):
        post.return_value = Mock(
            json=lambda: {
                "html_url": "https://github.com/dachrisch/leaguesphere/issues/42",
                "number": 42,
            }
        )
        draft = self._draft().json()

        first = self.client.post(
            reverse("chat-agent-ticket-confirm", args=[draft["draft_id"]])
        )
        second = self.client.post(
            reverse("chat-agent-ticket-confirm", args=[draft["draft_id"]])
        )

        assert first.status_code == 200
        assert second.status_code == 200
        assert first.json()["issue_number"] == "42"
        assert post.call_count == 1
        run = ChatRun.objects.get()
        assert run.state == "committed"
        assert run.issue_number == "42"
        assert run.result["issue_url"].endswith("/issues/42")

    @patch("league_manager.chat_agent.github_client.requests.patch")
    @patch("league_manager.chat_agent.github_client.requests.post")
    def test_undo_closes_issue_and_logs_reversal(self, post, patch_issue):
        post.return_value = Mock(
            json=lambda: {"html_url": "https://github.com/issues/42", "number": 42}
        )
        patch_issue.return_value = Mock(json=lambda: {"state": "closed"})
        draft = self._draft().json()
        self.client.post(reverse("chat-agent-ticket-confirm", args=[draft["draft_id"]]))

        response = self.client.post(
            reverse("chat-agent-ticket-undo", args=[draft["draft_id"]])
        )

        assert response.status_code == 200
        run = ChatRun.objects.get()
        assert run.state == "undone"
        assert run.result["reversal"] == "issue closed"
        assert patch_issue.call_count == 1

    def test_another_user_cannot_confirm_a_draft(self):
        draft = self._draft().json()
        self.client.logout()
        self.client.force_login(
            get_user_model().objects.create_user(username="other", password="pw")
        )

        response = self.client.post(
            reverse("chat-agent-ticket-confirm", args=[draft["draft_id"]])
        )

        assert response.status_code == 404
        assert ChatRun.objects.get().state == "draft"

    @override_settings(GITHUB_TOKEN="")
    def test_missing_github_token_disables_ticket_writes(self):
        draft = self._draft().json()

        response = self.client.post(
            reverse("chat-agent-ticket-confirm", args=[draft["draft_id"]])
        )

        assert response.status_code == 503
        assert ChatRun.objects.get().state == "draft"

    @override_settings(CHAT_AGENT_ENABLED=False)
    def test_feature_flag_disables_all_ticket_endpoints(self):
        assert self._draft().status_code == 503
        assert (
            self.client.post(reverse("chat-agent-ticket-confirm", args=[1])).status_code
            == 503
        )
        assert (
            self.client.post(reverse("chat-agent-ticket-undo", args=[1])).status_code
            == 503
        )

    def test_user_rate_limit_blocks_further_drafts(self):
        from django.core.cache import cache

        cache.set("chat-agent:ticket:{}".format(self.user.pk), 10, 900)
        response = self._draft()

        assert response.status_code == 429
        cache.delete("chat-agent:ticket:{}".format(self.user.pk))

    def test_confirm_and_undo_require_authentication(self):
        self.client.logout()

        assert (
            self.client.post(reverse("chat-agent-ticket-confirm", args=[1])).status_code
            == 403
        )
        assert (
            self.client.post(reverse("chat-agent-ticket-undo", args=[1])).status_code
            == 403
        )

    def test_invalid_states_are_rejected(self):
        failed = ChatRun.objects.create(
            owner=self.user,
            tool="ticket.create_draft",
            action="bug",
            payload={"title": "x", "body": "x"},
            state=ChatRun.State.FAILED,
        )

        assert (
            self.client.post(
                reverse("chat-agent-ticket-confirm", args=[failed.pk])
            ).status_code
            == 409
        )
        assert (
            self.client.post(
                reverse("chat-agent-ticket-undo", args=[failed.pk])
            ).status_code
            == 409
        )
        assert (
            self.client.post(reverse("chat-agent-ticket-undo", args=[9999])).status_code
            == 404
        )

    @patch("league_manager.chat_agent.github_client.requests.patch")
    @patch("league_manager.chat_agent.github_client.requests.post")
    def test_undo_is_idempotent(self, post, patch_issue):
        post.return_value = Mock(
            json=lambda: {"html_url": "https://github.com/issues/7", "number": 7}
        )
        patch_issue.return_value = Mock(json=lambda: {"state": "closed"})
        draft = self._draft().json()
        self.client.post(reverse("chat-agent-ticket-confirm", args=[draft["draft_id"]]))

        first = self.client.post(
            reverse("chat-agent-ticket-undo", args=[draft["draft_id"]])
        )
        second = self.client.post(
            reverse("chat-agent-ticket-undo", args=[draft["draft_id"]])
        )

        assert first.status_code == second.status_code == 200
        assert patch_issue.call_count == 1
        assert ChatRun.objects.get().state == ChatRun.State.UNDONE

    @patch("league_manager.chat_agent.github_client.requests.post")
    def test_undo_without_token_is_unavailable(self, post):
        post.return_value = Mock(
            json=lambda: {"html_url": "https://github.com/issues/8", "number": 8}
        )
        draft = self._draft().json()
        self.client.post(reverse("chat-agent-ticket-confirm", args=[draft["draft_id"]]))

        with patch(
            "league_manager.chat_agent.views.github_client.configured",
            return_value=False,
        ):
            response = self.client.post(
                reverse("chat-agent-ticket-undo", args=[draft["draft_id"]])
            )

        assert response.status_code == 503
        assert ChatRun.objects.get().state == ChatRun.State.COMMITTED


class ToolAllowlistTests(TestCase):
    def test_only_allowlisted_tools_are_exposed(self):
        from league_manager.chat_agent.mcp_tools import (
            ALLOWED_TOOLS,
            validate_tool_call,
        )

        assert ALLOWED_TOOLS == {
            "help.search",
            "data.lookup",
            "ticket.create_draft",
            "ticket.commit",
            "ticket.undo",
        }
        assert validate_tool_call("help.search", {"query": "x"}) is True
        assert validate_tool_call("shell.exec", {"command": "rm"}) is False
