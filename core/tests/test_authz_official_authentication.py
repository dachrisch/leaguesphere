"""``core.authz.drf.OfficialAuthentication`` delegates to the registered
authenticator (R3-4): views below ``access`` admit a Moodle-only referee."""

from types import SimpleNamespace

import pytest

from core.authz import drf
from core.authz.drf import OfficialAuthentication, register_official_authentication


class _Admits:
    def authenticate(self, request):
        return ("user", SimpleNamespace(official_id=7))

    def authenticate_header(self, request):
        return "Session"


@pytest.fixture
def restore():
    held = drf._official_authentication
    yield
    register_official_authentication(held)


@pytest.mark.query_assertion_exempt("pure delegation, no database")
def test_unregistered_it_authenticates_nobody(restore):
    register_official_authentication(None)
    auth = OfficialAuthentication()
    assert auth.authenticate(object()) is None
    assert auth.authenticate_header(object()) is None


@pytest.mark.query_assertion_exempt("pure delegation, no database")
def test_registered_it_hands_over(restore):
    register_official_authentication(_Admits)
    auth = OfficialAuthentication()
    assert auth.authenticate(object())[1].official_id == 7
    assert auth.authenticate_header(object()) == "Session"


@pytest.mark.query_assertion_exempt("app registry only, no database")
def test_access_registers_the_moodle_session_authenticator():
    from access.authentication import OfficialSessionAuthentication

    assert drf._official_authentication is OfficialSessionAuthentication
