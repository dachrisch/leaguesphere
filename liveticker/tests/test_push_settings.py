"""The push deploy check: enabled without VAPID keys must fail `check`."""

from django.test import SimpleTestCase, override_settings

from liveticker.checks import push_settings


class TestPushSettingsCheck(SimpleTestCase):
    @override_settings(LIVETICKER_PUSH_ENABLED=False)
    def test_disabled_needs_no_keys(self):
        assert push_settings(None) == []

    @override_settings(
        LIVETICKER_PUSH_ENABLED=True,
        LIVETICKER_VAPID_PUBLIC_KEY="",
        LIVETICKER_VAPID_PRIVATE_KEY="",
    )
    def test_enabled_without_keys_is_an_error(self):
        errors = push_settings(None)

        assert len(errors) == 1
        assert errors[0].id == "liveticker.E001"
        assert "LIVETICKER_VAPID_PUBLIC_KEY" in errors[0].hint
        assert "LIVETICKER_VAPID_PRIVATE_KEY" in errors[0].hint

    @override_settings(
        LIVETICKER_PUSH_ENABLED=True,
        LIVETICKER_VAPID_PUBLIC_KEY="public",
        LIVETICKER_VAPID_PRIVATE_KEY="private",
    )
    def test_enabled_with_keys_is_fine(self):
        assert push_settings(None) == []
