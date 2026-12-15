import threading
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.test import override_settings

from officials.service.moodle.moodle_api import MoodleApi
from officials.tests.fake_moodle import build_server


@pytest.fixture
def fake_url():
    server = build_server(port=0, slow_seconds=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def probe(url, *args, token="SECRET-TOKEN"):
    out = StringIO()
    with override_settings(MOODLE_URL=url, MOODLE_WSTOKEN=token):
        call_command("moodle_probe", *args, stdout=out)
    return out.getvalue()


def test_probe_reports_structure_without_personal_data(fake_url):
    out = probe(fake_url, "--course", "901")

    assert "4.5 (fake)" in out
    assert "core_enrol_get_enrolled_users" in out
    assert "901 category=3" in out
    assert "participants: 3" in out
    assert "participants without the userfields limit: 3" in out
    assert "roles returned: yes" in out
    assert "fullname" in out
    for secret in ("424201", "Geheim", "SECRET-TOKEN"):
        assert secret not in out


def test_probe_picks_a_course_when_none_is_given(fake_url):
    assert "participants:" in probe(fake_url)


def test_probe_reports_a_failing_course(fake_url):
    out = probe(fake_url, "--course", "902")
    assert "course 902: nopermissions" in out


def test_probe_stops_on_a_bad_token(fake_url):
    with pytest.raises(CommandError, match="invalidtoken"):
        probe(fake_url, token="fake-bad-token")


def test_probe_uses_the_read_only_client(fake_url, monkeypatch):
    created = []

    class RecordingApi(MoodleApi):
        def __init__(self, *args, **kwargs):
            created.append((args, kwargs))
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(
        "officials.management.commands.moodle_probe.MoodleApi", RecordingApi
    )

    probe(fake_url)

    assert created == [((), {"read_only": True})]


def test_probe_without_a_license_course_says_so(fake_url, monkeypatch):
    monkeypatch.setattr("officials.tests.fake_moodle.courses", lambda: [])

    out = probe(fake_url)

    assert "courses: 0" in out
    assert "no license course to look into" in out
