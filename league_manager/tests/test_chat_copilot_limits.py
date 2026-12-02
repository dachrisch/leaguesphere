import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from league_manager.chat_agent import limits
from league_manager.chat_agent.models import ChatConversation, ChatJob, ChatMessage
from league_manager.chat_agent.retention import purge_expired
from league_manager.chat_agent.router import route_message

CLIENT_A = {"HTTP_X_FORWARDED_FOR": "203.0.113.7, 172.18.0.2"}
CLIENT_B = {"HTTP_X_FORWARDED_FOR": "198.51.100.9, 172.18.0.2"}


@override_settings(CHAT_AGENT_ENABLED=True, OPENCODE_BASE_URL="", OPENCODE_API_KEY="")
class AnonymousLimitTests(TestCase):
    def post_json(self, url, payload=None, **extra):
        return self.client.post(
            url,
            data=json.dumps(payload or {}),
            content_type="application/json",
            **extra,
        )

    def new_conversation(self, **extra):
        self.client.cookies.clear()
        return self.post_json(reverse("chat-conversation-list"), **extra)

    def send(self, conversation_id, client):
        return self.post_json(
            reverse("chat-message-list", args=[conversation_id]),
            {"message": "Hallo"},
            **client,
        )

    @override_settings(CHAT_MESSAGE_LIMIT=2, CHAT_CONVERSATION_LIMIT=50)
    # query-assertion-exempt: behavior test of the limit across conversations.
    def test_dropping_the_cookie_does_not_reset_the_message_limit(self):
        codes = []
        for _ in range(3):
            conversation_id = self.new_conversation(**CLIENT_A).json()[
                "conversation_id"
            ]
            codes.append(self.send(conversation_id, CLIENT_A).status_code)

        assert codes == [202, 202, 429]

    @override_settings(CHAT_MESSAGE_LIMIT=1, CHAT_CONVERSATION_LIMIT=50)
    # query-assertion-exempt: behavior test of the per-address key.
    def test_another_address_has_its_own_limit(self):
        first = self.new_conversation(**CLIENT_A).json()["conversation_id"]
        self.send(first, CLIENT_A)
        second = self.new_conversation(**CLIENT_B).json()["conversation_id"]

        assert self.send(second, CLIENT_B).status_code == 202

    @override_settings(CHAT_CONVERSATION_LIMIT=2)
    # query-assertion-exempt: behavior test of the conversation limit.
    def test_new_conversations_are_limited_per_address(self):
        codes = [self.new_conversation(**CLIENT_A).status_code for _ in range(3)]

        assert codes == [201, 201, 429]
        assert ChatConversation.objects.count() == 2

    @override_settings(
        CHAT_MESSAGE_LIMIT=50, CHAT_CONVERSATION_LIMIT=50, CHAT_ANONYMOUS_BUDGET=1
    )
    # query-assertion-exempt: behavior test of the global anonymous budget.
    def test_global_anonymous_budget_backs_up_the_address_limit(self):
        first = self.new_conversation(**CLIENT_A).json()["conversation_id"]
        self.send(first, CLIENT_A)
        second = self.new_conversation(**CLIENT_B).json()["conversation_id"]

        assert self.send(second, CLIENT_B).status_code == 429

    # query-assertion-exempt: behavior test; the address is never stored in clear.
    def test_conversation_stores_a_hashed_client_key(self):
        self.new_conversation(**CLIENT_A)

        key = ChatConversation.objects.get().client_key
        assert key
        assert "203.0.113.7" not in key


class ClientAddressTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    # query-assertion-exempt: pure function, no database access.
    def test_takes_the_entry_the_trusted_proxy_added(self):
        request = self.factory.get(
            "/", HTTP_X_FORWARDED_FOR="10.0.0.1, 203.0.113.7, 172.18.0.2"
        )

        assert limits.client_address(request) == "203.0.113.7"

    # query-assertion-exempt: pure function, no database access.
    def test_falls_back_to_the_peer_address(self):
        request = self.factory.get("/", REMOTE_ADDR="192.0.2.4")

        assert limits.client_address(request) == "192.0.2.4"

    # query-assertion-exempt: pure function, no database access.
    def test_no_address_gives_an_empty_key(self):
        request = self.factory.get("/")
        request.META.pop("REMOTE_ADDR", None)

        assert limits.client_key(request) == ""


class RetentionTests(TestCase):
    def conversation(self, expires_at):
        conversation = ChatConversation.objects.create(expires_at=expires_at)
        message = ChatMessage.objects.create(
            conversation=conversation, role="user", text="persönliche Frage"
        )
        ChatJob.objects.create(message=message)
        return conversation

    # query-assertion-exempt: behavior test of the purge.
    def test_purge_deletes_expired_conversations_with_messages_and_jobs(self):
        now = timezone.now()
        old = self.conversation(now - timedelta(days=2))
        fresh = self.conversation(now + timedelta(minutes=10))

        purge_expired(now=now)

        assert not ChatConversation.objects.filter(pk=old.pk).exists()
        assert ChatConversation.objects.filter(pk=fresh.pk).exists()
        assert ChatMessage.objects.count() == 1
        assert ChatJob.objects.count() == 1

    # query-assertion-exempt: behavior test of the grace period.
    def test_purge_keeps_conversations_inside_the_grace_period(self):
        self.conversation(timezone.now() - timedelta(hours=1))

        call_command("chat_copilot_purge")

        assert ChatConversation.objects.count() == 1


class SignedInBugRoutingTests(TestCase):
    # query-assertion-exempt: behavior test of the routing reply.
    def test_signed_in_user_is_not_asked_to_sign_in(self):
        user = get_user_model().objects.create_user(username="u", password="pw")

        answer = route_message("Ich habe ein Problem mit dem Login", user=user)

        assert answer["intent"] == "bug_or_feature"
        assert answer["action"] == "suggestions"
        assert answer["login_url"] is None
