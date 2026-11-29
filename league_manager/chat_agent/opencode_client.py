"""Thin, lazy client for the shared opencode server.

The app owns all facts and permissions. This module only sends plain text,
selects an active cost-0 model from the server's catalogue, and reads one JSON
object back. It never gives the model tools, credentials or database access.
"""

import json
import time

import requests
from django.conf import settings

MODELS_PATH = "/api/model"
PROMPT_PATH = "/prompt"
JOB_PATH = "/jobs/{job_id}"
INTERRUPT_PATH = "/interrupt"
MAX_REPLY_LENGTH = 2000


class ModelUnavailable(RuntimeError):
    """No active cost-0 model could be selected."""


class PromptTimeout(RuntimeError):
    """The prompt did not produce a reply in time."""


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
    """Choose an active, cost-0 model; never return a configured model name."""
    for model in _as_list(payload):
        if not isinstance(model, dict):
            continue
        if model.get("active") is False or model.get("deprecated"):
            continue
        cost = model.get("cost", model.get("theosPerRequest", model.get("price", 0)))
        if str(cost) not in ("0", "0.0", "0.00"):
            continue
        model_id = model.get("id") or model.get("model") or model.get("slug")
        if model_id:
            return str(model_id)
    raise ModelUnavailable("no active cost-0 model available")


def fetch_free_model():
    response = requests.get(_base() + MODELS_PATH, headers=_headers(), timeout=10)
    response.raise_for_status()
    return pick_free_model(response.json())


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


def _cleanup(job_id):
    """Abandoned sessions keep running and consume quota: always clean up."""
    try:
        requests.post(
            _base() + INTERRUPT_PATH,
            json={"jobId": job_id},
            headers=_headers(),
            timeout=10,
        )
    except requests.RequestException:
        pass
    try:
        requests.delete(
            _base() + JOB_PATH.format(job_id=job_id),
            headers=_headers(),
            timeout=10,
        )
    except requests.RequestException:
        pass


def prompt(text, model=None, poll_interval=2, timeout=120):
    """Send one prompt and return the newest assistant text, never an idle entry."""
    model = model or fetch_free_model()
    response = requests.post(
        _base() + PROMPT_PATH,
        json={"text": text, "model": model},
        headers=_headers(),
        timeout=10,
    )
    response.raise_for_status()
    payload = response.json()
    job_id = payload.get("jobId") or payload.get("id") or payload.get("job_id")
    if not job_id:
        raise ValueError("opencode did not return a job id")

    deadline = time.monotonic() + timeout
    while True:
        poll = requests.get(
            _base() + JOB_PATH.format(job_id=job_id),
            headers=_headers(),
            timeout=10,
        )
        poll.raise_for_status()
        for entry in _as_list(poll.json()):
            if (entry.get("role") or entry.get("type")) != "assistant":
                continue
            if entry.get("finish") == "tool-calls":
                continue
            reply = entry.get("text") or entry.get("content")
            if reply:
                return reply
        if time.monotonic() >= deadline:
            _cleanup(job_id)
            raise PromptTimeout("reply timed out")
        time.sleep(poll_interval)
