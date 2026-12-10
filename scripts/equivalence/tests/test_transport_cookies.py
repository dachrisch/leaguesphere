"""The transport must hand Secure cookies back over a loopback http proxy.

The agent stage publishes its two sides on 127.0.0.1:1808x and the tunnel TLS
relay fails intermittently for python urllib, so host-side runs talk to the
proxy over plain http. Django still sees ``X-Forwarded-Proto: https`` and marks
``sessionid``/``csrftoken`` Secure; the default cookie policy then refuses to
send them and every login looks broken. Non-loopback hosts keep the default
policy.
"""

from __future__ import annotations

from http.cookiejar import Cookie
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import transport  # noqa: E402

REQUEST = transport.urllib.request.Request("http://127.0.0.1:18081/login/")


def secure_cookie():
    return Cookie(
        version=0,
        name="sessionid",
        value="abc",
        port=None,
        port_specified=False,
        domain="127.0.0.1",
        domain_specified=False,
        domain_initial_dot=False,
        path="/",
        path_specified=True,
        secure=True,
        expires=None,
        discard=True,
        comment=None,
        comment_url=None,
        rest={"HttpOnly": None},
        rfc2109=False,
    )


def test_loopback_http_session_sends_secure_cookies():
    session = transport.Session("http://127.0.0.1:18081")
    policy = session._cookies._policy
    assert policy.return_ok_secure(secure_cookie(), REQUEST) is True


def test_localhost_http_session_sends_secure_cookies():
    session = transport.Session("http://localhost:18082")
    assert session._cookies._policy.return_ok_secure(secure_cookie(), REQUEST) is True


def test_remote_http_session_keeps_the_default_policy():
    session = transport.Session("http://stage.example")
    assert not isinstance(session._cookies._policy, transport.AlwaysSecurePolicy)


def test_https_session_keeps_the_default_policy():
    session = transport.Session("https://stage.example")
    assert not isinstance(session._cookies._policy, transport.AlwaysSecurePolicy)
