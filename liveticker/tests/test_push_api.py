"""F2.1: the fan-push models and the anonymous push API."""

import base64
import hashlib

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from unittest.mock import patch
from django.urls import reverse
from rest_framework.throttling import ScopedRateThrottle

from gamedays.tests.setup_factories.factories import (
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from liveticker.api.urls import (
    API_LIVETICKER_PUSH_CONFIG,
    API_LIVETICKER_PUSH_SUBSCRIPTIONS,
    API_LIVETICKER_PUSH_UNSUBSCRIBE,
)
from liveticker.models import PushOutbox, PushSubscription, PushSubscriptionTeam
from liveticker.service.push_endpoint import validate_push_endpoint


def b64(fill: int, length: int) -> str:
    return base64.urlsafe_b64encode(bytes([fill]) * length).rstrip(b"=").decode()


P256DH = b64(1, 65)
AUTH = b64(2, 16)
ENDPOINT = "https://fcm.googleapis.com/subscription/abc123"


def throttle_rate(rate):
    """Patch the rate the throttle class already bound at import time."""
    rates = dict(settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"])
    rates["liveticker_push"] = rate
    return patch.object(ScopedRateThrottle, "THROTTLE_RATES", rates)


class PushFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.league = LeagueFactory(name="Testliga")
        cls.season = SeasonFactory(name="2026")
        cls.team = TeamFactory(name="BBS")
        cls.other = TeamFactory(name="VAN")
        SeasonLeagueTeamFactory(
            season=cls.season, league=cls.league, teams=[cls.team, cls.other]
        )

    def setUp(self):
        cache.clear()
        # Warm the middleware caches (maintenance config) so the counts below
        # measure the endpoint, not the first request of each test.
        self.client.get(reverse(API_LIVETICKER_PUSH_CONFIG))

    def subscribe_body(self, **overrides):
        body = {
            "endpoint": ENDPOINT,
            "keys": {"p256dh": P256DH, "auth": AUTH},
            "team_ids": [self.team.pk],
        }
        body.update(overrides)
        return body

    def subscribe(self, **overrides):
        return self.client.post(
            reverse(API_LIVETICKER_PUSH_SUBSCRIPTIONS),
            data=self.subscribe_body(**overrides),
            content_type="application/json",
        )

    def unsubscribe(self, endpoint=ENDPOINT):
        return self.client.post(
            reverse(API_LIVETICKER_PUSH_UNSUBSCRIBE),
            data={"endpoint": endpoint},
            content_type="application/json",
        )


class TestPushModels(PushFixture):
    def test_a_subscription_has_no_identity_columns(self):
        names = {field.name for field in PushSubscription._meta.get_fields()}
        forbidden = {"user", "ip", "ip_address", "user_agent", "player"}

        assert names & forbidden == set()
        # The whole point of the table: a capability, preferences, teams.
        assert {
            "endpoint",
            "p256dh",
            "auth",
            "notify_kickoff",
            "notify_touchdown",
            "notify_final",
        } <= names

    def test_the_endpoint_is_unique_and_team_links_are_unique(self):
        with self.assertNumQueries(2):
            subscription = PushSubscription.objects.create(
                endpoint=ENDPOINT, p256dh=P256DH, auth=AUTH
            )
            PushSubscriptionTeam.objects.create(
                subscription=subscription, team=self.team
            )

        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PushSubscription.objects.create(
                    endpoint=ENDPOINT, p256dh=P256DH, auth=AUTH
                )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PushSubscriptionTeam.objects.create(
                    subscription=subscription, team=self.team
                )

    def test_the_endpoint_hash_is_the_sha256_of_a_long_endpoint(self):
        long_endpoint = "https://fcm.googleapis.com/" + "x" * 970

        with self.assertNumQueries(1):
            subscription = PushSubscription.objects.create(
                endpoint=long_endpoint, p256dh=P256DH, auth=AUTH
            )

        assert (
            subscription.endpoint_hash
            == hashlib.sha256(long_endpoint.encode()).hexdigest()
        )
        assert len(subscription.endpoint_hash) == 64
        assert subscription.endpoint == long_endpoint

    def test_a_partial_save_keeps_the_hash_in_step(self):
        subscription = PushSubscription.objects.create(
            endpoint=ENDPOINT, p256dh=P256DH, auth=AUTH
        )
        other = "https://fcm.googleapis.com/other"

        with self.assertNumQueries(1):
            subscription.endpoint = other
            subscription.save(update_fields=["endpoint"])

        subscription.refresh_from_db()
        assert subscription.endpoint == other
        assert subscription.endpoint_hash == hashlib.sha256(other.encode()).hexdigest()

    def test_the_outbox_dedupe_key_is_unique(self):
        from django.db import IntegrityError, transaction

        with self.assertNumQueries(1):
            PushOutbox.objects.create(dedupe_key="game:1:kickoff", kind="kickoff")

        with self.assertRaises(IntegrityError):
            with self.assertNumQueries(3):
                with transaction.atomic():
                    PushOutbox.objects.create(
                        dedupe_key="game:1:kickoff", kind="kickoff"
                    )


class TestPushConfig(PushFixture):
    def test_the_feature_is_off_by_default_and_hides_the_key(self):
        with self.assertNumQueries(0):
            response = self.client.get(reverse(API_LIVETICKER_PUSH_CONFIG))

        assert response.status_code == 200
        assert response.json() == {"enabled": False, "vapid_public_key": ""}

    @override_settings(
        LIVETICKER_PUSH_ENABLED=True, LIVETICKER_VAPID_PUBLIC_KEY="public-key"
    )
    def test_an_enabled_deployment_exposes_the_vapid_public_key(self):
        with self.assertNumQueries(0):
            response = self.client.get(reverse(API_LIVETICKER_PUSH_CONFIG))

        assert response.json() == {
            "enabled": True,
            "vapid_public_key": "public-key",
        }


@override_settings(LIVETICKER_PUSH_ENABLED=True)
class TestSubscribe(PushFixture):
    def test_it_stores_the_subscription_and_the_team(self):
        with self.assertNumQueries(10):
            response = self.subscribe()

        assert response.status_code == 200
        payload = response.json()
        assert payload["team_ids"] == [self.team.pk]
        assert payload["preferences"] == {
            "kickoff": True,
            "touchdown": True,
            "final": True,
        }
        subscription = PushSubscription.objects.get(endpoint=ENDPOINT)
        assert str(subscription.pk) == payload["id"]
        assert subscription.p256dh == P256DH
        assert subscription.auth == AUTH
        assert list(subscription.team_links.values_list("team_id", flat=True)) == [
            self.team.pk
        ]

    def test_a_resubscribe_upserts_by_endpoint(self):
        self.subscribe()

        with self.assertNumQueries(8):
            response = self.subscribe(
                preferences={"kickoff": False, "touchdown": True, "final": False}
            )

        assert response.status_code == 200
        assert PushSubscription.objects.count() == 1
        subscription = PushSubscription.objects.get()
        assert subscription.notify_kickoff is False
        assert subscription.notify_final is False
        assert subscription.notify_touchdown is True

    def test_a_resubscribe_replaces_the_followed_teams(self):
        self.subscribe()

        with self.assertNumQueries(8):
            response = self.subscribe(team_ids=[self.other.pk])

        assert response.json()["team_ids"] == [self.other.pk]
        assert list(PushSubscriptionTeam.objects.values_list("team_id", flat=True)) == [
            self.other.pk
        ]

    def test_a_long_endpoint_upserts_and_unsubscribes(self):
        long_endpoint = "https://fcm.googleapis.com/" + "y" * 970

        with self.assertNumQueries(10):
            first = self.subscribe(endpoint=long_endpoint)
        with self.assertNumQueries(8):
            second = self.subscribe(endpoint=long_endpoint)

        assert first.status_code == second.status_code == 200
        assert PushSubscription.objects.count() == 1
        assert PushSubscription.objects.get().endpoint == long_endpoint

        with self.assertNumQueries(3):
            assert self.unsubscribe(endpoint=long_endpoint).status_code == 204
        assert PushSubscription.objects.count() == 0

    def test_a_pair_created_meanwhile_does_not_raise(self):
        from liveticker.api.push_views import _sync_teams

        subscription = PushSubscription.objects.create(
            endpoint=ENDPOINT, p256dh=P256DH, auth=AUTH
        )
        PushSubscriptionTeam.objects.create(subscription=subscription, team=self.team)

        with self.assertNumQueries(2):
            _sync_teams(subscription, [self.team.pk])

        assert PushSubscriptionTeam.objects.count() == 1

    def test_duplicate_team_ids_collapse(self):
        with self.assertNumQueries(10):
            response = self.subscribe(team_ids=[self.team.pk, self.team.pk])

        assert response.json()["team_ids"] == [self.team.pk]

    def test_the_endpoint_must_be_https(self):
        for bad in ("http://push.example.com/x", "not-a-url"):
            with self.assertNumQueries(2):
                response = self.subscribe(endpoint=bad)
            assert response.status_code == 400
            assert "endpoint" in response.json()

    def test_the_endpoint_host_must_be_a_known_push_service(self):
        with self.assertNumQueries(2):
            response = self.subscribe(endpoint="https://evil.example.net/x")

        assert response.status_code == 400
        assert "endpoint" in response.json()

    def test_an_ip_endpoint_or_an_explicit_port_is_rejected(self):
        for bad in ("https://127.0.0.1/x", "https://fcm.googleapis.com:8443/x"):
            with self.assertNumQueries(2):
                response = self.subscribe(endpoint=bad)
            assert response.status_code == 400
            assert "endpoint" in response.json()

    def test_the_keys_are_validated_by_their_decoded_size(self):
        with self.assertNumQueries(2):
            short = self.subscribe(keys={"p256dh": b64(1, 32), "auth": AUTH})
        assert short.status_code == 400
        assert "p256dh" in short.json()["keys"]

        with self.assertNumQueries(2):
            garbage = self.subscribe(keys={"p256dh": "!!!", "auth": AUTH})
        assert garbage.status_code == 400

        with self.assertNumQueries(2):
            bad_auth = self.subscribe(keys={"p256dh": P256DH, "auth": b64(2, 32)})
        assert bad_auth.status_code == 400
        assert "auth" in bad_auth.json()["keys"]

    def test_at_most_fifty_teams(self):
        many = [self.team.pk] * 51

        with self.assertNumQueries(0):
            response = self.subscribe(team_ids=many)

        assert response.status_code == 400

    def test_unknown_teams_are_rejected(self):
        with self.assertNumQueries(1):
            response = self.subscribe(team_ids=[999999])

        assert response.status_code == 400
        assert "unknown team ids" in str(response.json())

    def test_placeholder_teams_are_rejected(self):
        placeholder = TeamFactory(name="Gewinner HF1")

        with self.assertNumQueries(2):
            response = self.subscribe(team_ids=[placeholder.pk])

        assert response.status_code == 400
        assert "Gewinner HF1" in str(response.json())

    def test_the_endpoint_and_keys_never_reach_a_log(self):
        # Our own logger stays silent: the endpoint and keys are the device's
        # capability and must never be logged (Django's SQL debug log is a
        # different logger and out of our hands).
        with self.assertNoLogs("liveticker", level="DEBUG"):
            with self.assertNumQueries(10):
                self.subscribe()


@override_settings(LIVETICKER_PUSH_ENABLED=True)
class TestUnsubscribe(PushFixture):
    def test_it_removes_the_subscription_and_is_idempotent(self):
        self.subscribe()

        with self.assertNumQueries(3):
            response = self.unsubscribe()

        assert response.status_code == 204
        assert PushSubscription.objects.count() == 0

        with self.assertNumQueries(1):
            again = self.unsubscribe()
        assert again.status_code == 204

    def test_an_unknown_endpoint_is_silent(self):
        with self.assertNumQueries(1):
            response = self.unsubscribe(endpoint="https://fcm.googleapis.com/nope")

        assert response.status_code == 204

    def test_the_endpoint_is_required(self):
        with self.assertNumQueries(0):
            response = self.client.post(
                reverse(API_LIVETICKER_PUSH_UNSUBSCRIBE),
                data={},
                content_type="application/json",
            )

        assert response.status_code == 400


class TestPushDisabledWrites(PushFixture):
    """While the flag is off the write endpoints are unavailable, not accepted.

    The config endpoint already tells a client that push is off; accepting a
    subscription anyway would store rows no sender ever reads.
    """

    def test_subscribe_is_unavailable(self):
        with self.assertNumQueries(0):
            response = self.subscribe()

        assert response.status_code == 503
        assert PushSubscription.objects.count() == 0

    def test_unsubscribe_is_unavailable(self):
        subscription = PushSubscription.objects.create(
            endpoint=ENDPOINT, p256dh=P256DH, auth=AUTH
        )

        with self.assertNumQueries(0):
            response = self.unsubscribe()

        assert response.status_code == 503
        assert PushSubscription.objects.filter(pk=subscription.pk).exists()


class TestPushEndpointAllowlist(SimpleTestCase):
    """The endpoint decides where a device's key is sent: allowlist it."""

    def test_the_vendor_push_services_are_allowed(self):
        for endpoint in (
            "https://fcm.googleapis.com/fcm/send/abc",
            "https://updates.push.services.mozilla.com/wpush/v2/abc",
            "https://web.push.apple.com/abc",
            "https://wns2-par02p.notify.windows.com/abc",
        ):
            assert validate_push_endpoint(endpoint) == endpoint

    def test_a_foreign_or_lookalike_host_is_rejected(self):
        for bad in (
            "https://push.example.com/x",
            "https://fcm.googleapis.com.evil.example/x",
            "https://evil-fcm.googleapis.com/x",
        ):
            with self.assertRaises(ValidationError):
                validate_push_endpoint(bad)

    def test_an_ip_literal_is_rejected(self):
        for bad in ("https://127.0.0.1/x", "https://[::1]/x"):
            with self.assertRaises(ValidationError):
                validate_push_endpoint(bad)

    def test_an_explicit_port_is_rejected(self):
        for bad in (
            "https://fcm.googleapis.com:443/x",
            "https://fcm.googleapis.com:8443/x",
        ):
            with self.assertRaises(ValidationError):
                validate_push_endpoint(bad)

    def test_the_allowlist_is_configurable(self):
        with override_settings(LIVETICKER_PUSH_ALLOWED_HOSTS=["example.com"]):
            assert validate_push_endpoint("https://push.example.com/x")
            with self.assertRaises(ValidationError):
                validate_push_endpoint("https://fcm.googleapis.com/x")


class TestPushThrottle(PushFixture):
    @throttle_rate("2/hour")
    def test_the_push_scope_is_throttled(self):
        url = reverse(API_LIVETICKER_PUSH_CONFIG)
        headers = {"HTTP_X_FORWARDED_FOR": "10.0.0.1"}

        with self.assertNumQueries(0):
            assert self.client.get(url, **headers).status_code == 200
            assert self.client.get(url, **headers).status_code == 200
            assert self.client.get(url, **headers).status_code == 429

    @throttle_rate("2/hour")
    def test_a_spoofed_forwarded_for_cannot_dodge_the_throttle(self):
        # With NUM_PROXIES=1 DRF uses the last X-Forwarded-For entry, i.e. the
        # address our own proxy appended. A client changing the leftmost
        # (spoofed) entries shares the same bucket.
        url = reverse(API_LIVETICKER_PUSH_CONFIG)

        with self.assertNumQueries(0):
            assert (
                self.client.get(
                    url, HTTP_X_FORWARDED_FOR="1.1.1.1, 10.0.0.2"
                ).status_code
                == 200
            )
            assert (
                self.client.get(
                    url, HTTP_X_FORWARDED_FOR="2.2.2.2, 10.0.0.2"
                ).status_code
                == 200
            )
            assert (
                self.client.get(
                    url, HTTP_X_FORWARDED_FOR="3.3.3.3, 10.0.0.2"
                ).status_code
                == 429
            )
