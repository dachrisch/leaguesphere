"""Client for the shared opencode V2 server at code.lehel.xyz.

Verified contract (servyy-container adding-opencode-bot skill, reference/api-contract.md):
X-Api-Key auth through the Traefik authgate; POST /api/session with an explicit
model object; POST /api/session/:id/prompt with {"text": ...}; poll
GET /api/session/:id/message?limit=50&order=desc and read the newest assistant
entry's content[].type == "text"; interrupt + DELETE on failed attempts.

The app owns all facts and permissions. The model receives plain text only and
never gets credentials, database access or search. opencode is a coding agent
whose default agent has shell, file and web tools, so the client does not rely
on the server's defaults: every session and prompt names ``OPENCODE_AGENT``,
which the server must define with every tool and permission denied, and any
reply that carries a tool part is rejected (``ToolUseRejected``) instead of
being used. Models are limited to ``OPENCODE_MODEL_ALLOWLIST``.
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


class ToolUseRejected(RuntimeError):
    """The model tried to use a tool; the reply is discarded, fail closed."""


def configured():
    """All four settings are required: no agent lock or model list, no model."""
    return bool(
        getattr(settings, "OPENCODE_BASE_URL", "")
        and getattr(settings, "OPENCODE_API_KEY", "")
        and getattr(settings, "OPENCODE_AGENT", "")
        and _allowlist()
    )


def _allowlist():
    return {
        entry.strip()
        for entry in getattr(settings, "OPENCODE_MODEL_ALLOWLIST", ())
        if entry and entry.strip()
    }


def _agent():
    agent = getattr(settings, "OPENCODE_AGENT", "")
    if not agent:
        raise ModelUnavailable("OPENCODE_AGENT is not set")
    return agent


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
    """Choose an allowlisted, active, enabled, cost-0 model.

    Only ``provider/model`` pairs in ``OPENCODE_MODEL_ALLOWLIST`` qualify, so
    user text never reaches a provider nobody reviewed; an empty allowlist
    selects nothing. The opencode provider is preferred.
    """
    allowed = _allowlist()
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
        if "{}/{}".format(provider, model_id) not in allowed:
            continue
        free.append({"id": model_id, "providerID": provider})
    for model in free:
        if model["providerID"] == "opencode":
            return model
    if free:
        return free[0]
    raise ModelUnavailable("no allowlisted active cost-0 model available")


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
            },
            "agent": _agent(),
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


def delete_session(session_id):
    """Interrupt and delete a session. Abandoned sessions keep consuming quota."""
    if not session_id:
        return
    session_url = "{}/{}/{}".format(_base(), SESSION_PATH.strip("/"), session_id)
    with suppress(requests.RequestException):
        requests.post(session_url + "/interrupt", headers=_headers(), timeout=30)
    with suppress(requests.RequestException):
        requests.delete(session_url, headers=_headers(), timeout=30)


_cleanup = delete_session


def _entry_text(entry):
    return " ".join(
        part.get("text", "")
        for part in entry.get("content", [])
        if isinstance(part, dict) and part.get("type") == "text"
    ).strip()


def _uses_tools(entry):
    if entry.get("finish") == "tool-calls":
        return True
    return any(
        isinstance(part, dict) and "tool" in str(part.get("type", ""))
        for part in entry.get("content", [])
    )


def _assistant_entries(entries):
    """Assistant entries, newest first (the list is requested in desc order)."""
    return [
        entry
        for entry in entries
        if isinstance(entry, dict) and entry.get("type") == "assistant"
    ]


def _new_assistant_entries(entries, before):
    """Assistant entries that did not exist before the prompt was sent.

    Matched by id when the server sends ids, by count otherwise. Without this a
    follow-up in a reused session returned the previous turn's finished answer.
    """
    assistants = _assistant_entries(entries)
    known = {entry.get("id") for entry in before if entry.get("id")}
    if known and all(entry.get("id") for entry in assistants):
        return [entry for entry in assistants if entry["id"] not in known]
    fresh = len(assistants) - len(before)
    return assistants[:fresh] if fresh > 0 else []


def _client_error(error):
    """True for a 4xx answer; connection errors and 5xx are worth a retry."""
    response = getattr(error, "response", None)
    return response is not None and 400 <= response.status_code < 500


def _list_messages(session_url, session_id, deadline, poll_interval):
    while True:
        try:
            poll = requests.get(
                "{}/{}/message".format(session_url, session_id),
                params={"limit": MESSAGE_LIMIT, "order": "desc"},
                headers=_headers(),
                timeout=30,
            )
            poll.raise_for_status()
            return _as_list(poll.json())
        except requests.RequestException as error:
            # TLS hiccups happen on code.lehel.xyz; retry until the deadline
            # instead of dropping an otherwise healthy session. A 4xx (e.g. a
            # session the server no longer knows) will not heal by waiting.
            if _client_error(error):
                raise
            if time.monotonic() >= deadline:
                raise PromptTimeout("reply timed out")
            time.sleep(poll_interval)


def _reply_from(entries, before):
    """The new turn's text, ``None`` while it is still running."""
    fresh = _new_assistant_entries(entries, before)
    if not fresh:
        return None
    newest = fresh[0]
    if _uses_tools(newest):
        raise ToolUseRejected("model attempted a tool call")
    finish = newest.get("finish")
    if not finish:
        return None
    reply = _entry_text(newest)
    if finish == "error":
        raise RuntimeError(reply or "model error")
    return reply or None


def prompt_with_session(
    text, model=None, poll_interval=1, timeout=120, session_id=None
):
    """Prompt a session and return (reply, session_id) for continuation."""
    created = session_id is None
    if created:
        model = model or pick_free_model(fetch_models())
        session_id = create_session(model)
    session_url = "{}/{}".format(_base(), SESSION_PATH.strip("/"))
    deadline = time.monotonic() + timeout
    try:
        before = (
            []
            if created
            else _assistant_entries(
                _list_messages(session_url, session_id, deadline, poll_interval)
            )
        )
        response = requests.post(
            "{}/{}/prompt".format(session_url, session_id),
            json={"text": text, "agent": _agent()},
            headers=_headers(),
            timeout=30,
        )
        response.raise_for_status()

        while True:
            entries = _list_messages(session_url, session_id, deadline, poll_interval)
            reply = _reply_from(entries, before)
            if reply:
                return reply, session_id
            if time.monotonic() >= deadline:
                raise PromptTimeout("reply timed out")
            time.sleep(poll_interval)
    except ToolUseRejected:
        # A tool call means the agent lock is not in force: never keep using
        # that session, even a reused one.
        delete_session(session_id)
        raise
    except (PromptTimeout, RuntimeError, requests.RequestException):
        if created:
            delete_session(session_id)
        raise


def prompt(text, model=None, poll_interval=1, timeout=120):
    """Send one prompt in a throwaway session and return its assistant text."""
    reply, session_id = prompt_with_session(
        text, model=model, poll_interval=poll_interval, timeout=timeout
    )
    delete_session(session_id)
    return reply
