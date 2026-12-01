"""Client for the shared opencode V2 server at code.lehel.xyz.

Verified contract (servyy-container adding-opencode-bot skill, reference/api-contract.md):
X-Api-Key auth through the Traefik authgate; POST /api/session with an explicit
model object; POST /api/session/:id/prompt with {"text": ...}; poll
GET /api/session/:id/message?limit=50&order=desc and read the newest assistant
entry's content[].type == "text"; interrupt + DELETE on failed attempts.

The app owns all facts and permissions. The model receives plain text only and
never gets tools, credentials, database access or search.
"""

import json
import time
from contextlib import suppress

import requests
from django.conf import settings

MODELS_PATH = "/api/model"
SESSION_PATH = "/api/session"
MESSAGE_LIMIT = 50


class ModelUnavailable(RuntimeError):
    """No active, enabled, cost-0 model could be selected."""


class PromptTimeout(RuntimeError):
    """The session did not produce a reply in time."""


def configured():
    return bool(
        getattr(settings, "OPENCODE_BASE_URL", "")
        and getattr(settings, "OPENCODE_API_KEY", "")
    )


def _base():
    return settings.OPENCODE_BASE_URL.rstrip("/")


def _headers():
    return {
        "X-Api-Key": settings.OPENCODE_API_KEY,
        "Content-Type": "application/json",
    }


def _as_list(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("data", "models", "results", "entries"):
            if isinstance(payload.get(key), list):
                return payload[key]
    return []


def pick_free_model(payload):
    """Choose an active, enabled, cost-0 model, preferring the opencode provider."""
    free = []
    for model in _as_list(payload):
        if not isinstance(model, dict):
            continue
        if model.get("status") not in (None, "active"):
            continue
        if model.get("enabled") is False:
            continue
        cost = model.get("cost")
        if not isinstance(cost, list) or not cost:
            continue
        expensive = any(
            isinstance(entry, dict)
            and (entry.get("input", 0) != 0 or entry.get("output", 0) != 0)
            for entry in cost
        )
        if expensive:
            continue
        model_id = model.get("id")
        provider = model.get("providerID")
        if not model_id or not provider:
            continue
        free.append({"id": model_id, "providerID": provider})
    for model in free:
        if model["providerID"] == "opencode":
            return model
    if free:
        return free[0]
    raise ModelUnavailable("no active cost-0 model available")


def fetch_models():
    response = requests.get(_base() + MODELS_PATH, headers=_headers(), timeout=10)
    response.raise_for_status()
    return response.json()


def create_session(model):
    response = requests.post(
        _base() + SESSION_PATH,
        json={
            "model": {
                "id": model["id"],
                "providerID": model["providerID"],
            }
        },
        headers=_headers(),
        timeout=30,
    )
    response.raise_for_status()
    return response.json()["data"]["id"]


def extract_first_json_object(text):
    """Extract the first balanced JSON object, ignoring braces inside strings."""
    depth = 0
    start = None
    in_string = False
    escaped = False
    for index, char in enumerate(text or ""):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            if depth == 0:
                start = index
            depth += 1
        elif char == "}" and depth:
            depth -= 1
            if depth == 0 and start is not None:
                return json.loads(text[start : index + 1])
    raise ValueError("no JSON object in model reply")


def _cleanup(session_id):
    """Abandoned sessions keep running and consume quota: always clean up."""
    with suppress(requests.RequestException):
        requests.post(
            "{}/{}/interrupt".format(_base(), SESSION_PATH.strip("/"), session_id),
            headers=_headers(),
            timeout=30,
        )
    with suppress(requests.RequestException):
        requests.delete(
            "{}/{}/{}".format(_base(), SESSION_PATH.strip("/"), session_id),
            headers=_headers(),
            timeout=30,
        )


def _entry_text(entry):
    return " ".join(
        part.get("text", "")
        for part in entry.get("content", [])
        if part.get("type") == "text"
    ).strip()


def prompt_with_session(
    text, model=None, poll_interval=1, timeout=120, session_id=None
):
    """Prompt a session and return (reply, session_id) for continuation."""
    created = session_id is None
    if created:
        model = model or pick_free_model(fetch_models())
        session_id = create_session(model)
    session_url = "{}/{}".format(_base(), SESSION_PATH.strip("/"))
    try:
        response = requests.post(
            "{}/{}/prompt".format(session_url, session_id),
            json={"text": text},
            headers=_headers(),
            timeout=30,
        )
        response.raise_for_status()

        deadline = time.monotonic() + timeout
        while True:
            try:
                poll = requests.get(
                    "{}/{}/message".format(session_url, session_id),
                    params={"limit": MESSAGE_LIMIT, "order": "desc"},
                    headers=_headers(),
                    timeout=30,
                )
                poll.raise_for_status()
            except requests.RequestException:
                # TLS hiccups happen on code.lehel.xyz; retry until the deadline
                # instead of dropping an otherwise healthy session.
                if time.monotonic() >= deadline:
                    raise PromptTimeout("reply timed out")
                time.sleep(poll_interval)
                continue
            for entry in _as_list(poll.json()):
                if entry.get("type") != "assistant":
                    continue
                finish = entry.get("finish")
                if not finish or finish == "tool-calls":
                    continue
                reply = _entry_text(entry)
                if finish == "error":
                    raise RuntimeError(reply or "model error")
                if reply:
                    return reply, session_id
            if time.monotonic() >= deadline:
                raise PromptTimeout("reply timed out")
            time.sleep(poll_interval)
    except (PromptTimeout, RuntimeError, requests.RequestException):
        if created:
            _cleanup(session_id)
        raise


def prompt(text, model=None, poll_interval=1, timeout=120):
    """Send one prompt in a new session and return its newest assistant text."""
    reply, _session_id = prompt_with_session(
        text, model=model, poll_interval=poll_interval, timeout=timeout
    )
    return reply
