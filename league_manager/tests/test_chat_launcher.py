from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from league_manager.constants import LEAGUE_MANAGER_MAINTENANCE
import pytest


@override_settings(CHAT_AGENT_ENABLED=True)
class ChatLauncherTemplateTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="chat-launcher", password="pw"
        )
        self.client.force_login(self.user)
        self.url = reverse(LEAGUE_MANAGER_MAINTENANCE)

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_launcher_is_present_on_a_normal_page(self):
        response = self.client.get(self.url)

        assert response.status_code == 200
        self.assertContains(response, 'id="help-chat"')
        self.assertContains(
            response,
            'data-message-url-template="/api/chat/conversations/0/messages/"',
        )
        self.assertContains(response, "league_manager/js/chat_agent.js?v=11")

    @override_settings(GITHUB_TOKEN="test-token")
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_launcher_exposes_ticket_endpoints_when_enabled(self):
        response = self.client.get(self.url)

        assert response.status_code == 200
        self.assertContains(response, 'data-ticket-enabled="1"')
        self.assertContains(
            response, 'data-ticket-draft-url="/api/chat/ticket-drafts/"'
        )
        self.assertContains(
            response,
            'data-ticket-confirm-template="/api/chat/ticket-drafts/0/confirm/"',
        )
        self.assertContains(
            response, 'data-ticket-undo-template="/api/chat/ticket-runs/0/undo/"'
        )

    @override_settings(GITHUB_TOKEN="")
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_launcher_marks_tickets_disabled_without_a_token(self):
        response = self.client.get(self.url)

        self.assertContains(response, 'data-ticket-enabled="0"')

    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_launcher_is_absent_for_external_embeds(self):
        response = self.client.get(self.url, {"isExtern": "1"})

        assert response.status_code == 200
        self.assertNotContains(response, 'id="help-chat"')
        self.assertNotContains(response, "chat_agent.js")

    @override_settings(CHAT_AGENT_ENABLED=False)
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_launcher_is_absent_when_the_copilot_is_disabled(self):
        response = self.client.get(self.url)

        assert response.status_code == 200
        self.assertNotContains(response, 'id="help-chat"')
        self.assertNotContains(response, "chat_agent.js")


class ChatEnabledContextProcessorTests(TestCase):
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_chat_enabled_reflects_the_setting(self):
        from league_manager.context_processors import chat_enabled

        with override_settings(CHAT_AGENT_ENABLED=True):
            assert chat_enabled(None) == {"chat_enabled": True}
        with override_settings(CHAT_AGENT_ENABLED=False):
            assert chat_enabled(None) == {"chat_enabled": False}


class ChatTicketEnabledContextProcessorTests(TestCase):
    # query-assertion-exempt: behavior test; query budgets are asserted elsewhere.
    def test_chat_ticket_enabled_requires_the_switch_and_a_token(self):
        from league_manager.context_processors import chat_ticket_enabled

        with override_settings(CHAT_AGENT_ENABLED=True, GITHUB_TOKEN="token"):
            assert chat_ticket_enabled(None) == {"chat_ticket_enabled": True}
        with override_settings(CHAT_AGENT_ENABLED=True, GITHUB_TOKEN=""):
            assert chat_ticket_enabled(None) == {"chat_ticket_enabled": False}
        with override_settings(CHAT_AGENT_ENABLED=False, GITHUB_TOKEN="token"):
            assert chat_ticket_enabled(None) == {"chat_ticket_enabled": False}
