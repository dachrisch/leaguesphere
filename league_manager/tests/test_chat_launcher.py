from django.contrib.auth import get_user_model

import league_manager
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
        self.assertContains(
            response,
            "league_manager/js/chat_agent.js?v={}".format(league_manager.__version__),
        )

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
