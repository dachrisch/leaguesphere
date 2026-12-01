"""Process queued chat jobs with an always-free opencode model.

The model only classifies intent and words a reply from app-selected help text.
Every returned value is validated against an app-owned allowlist before it is
stored, so a model cannot invent a topic, a page or a permission.
"""

import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from league_manager.chat_agent.help_tools import search_help_topics
from league_manager.help import loader
from league_manager.chat_agent.models import ChatJob
from league_manager.chat_agent.opencode_client import (
    ModelUnavailable,
    PromptTimeout,
    configured,
    extract_first_json_object,
    prompt,
    prompt_with_session,
)
from league_manager.help.registry import get_topic

ALLOWED_INTENTS = {"help", "app_data", "bug_or_feature", "unprocessable"}
MAX_REPLY_LENGTH = 2000
SIGN_IN_REPLY = "Bitte melde dich an, um fortzufahren."

CLASSIFY_INSTRUCTION = (
    "Check whether this is a real question, then sanitize and correct its "
    "spelling into short German help keywords (no question words). Return only "
    'one JSON object: {"intent": "help|app_data|bug_or_feature|unprocessable", '
    '"query": "<corrected keywords>"}. '
    'Use "unprocessable" for greetings, nonsense or empty input. Question: '
)
MAX_QUERY_LENGTH = 400
WORD_INSTRUCTION = (
    "Answer the question using ONLY the supplied help text. Return one JSON "
    'object: {"reply": "...", "topic_slug": "<one allowed slug>"}. '
    "Do not invent facts, links or topic names. Allowed slugs: "
)


def select_topics(message, limit=3):
    """Topic selection stays app-side; staff-only topics are never selected."""
    return search_help_topics(message, limit=limit)


def _sanitized_query(value, fallback):
    """Accept only a bounded, non-empty corrected query from the classifier."""
    if not isinstance(value, str):
        return fallback
    cleaned = " ".join(value.split())
    if not cleaned or len(cleaned) > MAX_QUERY_LENGTH:
        return fallback
    return cleaned


def _topic_context(topics):
    parts = []
    for topic in topics:
        slug = topic["slug"]
        markdown = loader.read_topic_markdown(get_topic(slug), "de")
        parts.append(
            "# {title}\n{summary}\n{body}".format(
                title=topic["title"], summary=topic["summary"], body=markdown
            )
        )
    return "\n\n".join(parts)


def _suggestion_result(topics, error=None):
    result = {
        "intent": "help",
        "action": "suggestions",
        "reply": "Hier sind passende Hilfethemen:",
        "login_url": None,
        "topic_slug": None,
        "suggestions": topics,
    }
    if error:
        result["error"] = error
    return result


def _sign_in_result(intent):
    return {
        "intent": intent,
        "action": "sign_in",
        "reply": SIGN_IN_REPLY,
        "login_url": "{}?next={}".format(reverse("login"), reverse("help-index")),
        "topic_slug": None,
        "suggestions": [],
    }


def _report_result(authenticated):
    """App-owned guidance for bug reports; no invented ticket is created."""
    if authenticated:
        reply = (
            "Du kannst ein Problem direkt melden: Klicke im Chat auf „Problem "
            "melden“, prüfe den angezeigten Text und bestätige ihn. Danach "
            "erhältst du die Ticketnummer."
        )
        login_url = None
    else:
        reply = (
            "Um ein Problem zu melden, melde dich bitte an. Danach kannst du im "
            "Chat auf „Problem melden“ klicken und ein Ticket erstellen."
        )
        login_url = "{}?next={}".format(reverse("login"), reverse("help-index"))
    return {
        "intent": "bug_or_feature",
        "action": "report",
        "reply": reply,
        "login_url": login_url,
        "topic_slug": None,
        "suggestions": [],
    }


def _word_reply(text, conversation):
    """Reuse a conversation's session, or fall back to one-shot prompting."""
    if conversation is None:
        return prompt(text, poll_interval=0, timeout=120), None
    return prompt_with_session(
        text,
        poll_interval=0,
        timeout=120,
        session_id=conversation.session_id or None,
    )


def process_job(job):
    if not configured():
        job.stage = ChatJob.Stage.FAILED
        job.response = _suggestion_result(
            select_topics(job.message), error="model_unavailable"
        )
        job.save(update_fields=["stage", "intent", "model_used", "response"])
        return

    job.model_used = "active-cost-0"
    topics = []
    try:
        classification = prompt(
            CLASSIFY_INSTRUCTION + job.message, poll_interval=0, timeout=120
        )
        decision = extract_first_json_object(classification)
        intent = decision.get("intent")
        if intent not in ALLOWED_INTENTS:
            raise ValueError("intent outside allowlist")
        job.intent = intent

        if intent != "help":
            if intent == "bug_or_feature":
                job.response = _report_result(bool(job.owner_id))
            else:
                job.response = _sign_in_result(intent)
            job.stage = ChatJob.Stage.DONE
        else:
            query = _sanitized_query(decision.get("query"), job.message)
            topics = select_topics(query, 2)
            allowed = [topic["slug"] for topic in topics]
            wording_prompt = (
                WORD_INSTRUCTION
                + ", ".join(allowed)
                + "\n\n"
                + _topic_context(topics)
                + "\nQuestion: "
                + query
            )
            if job.conversation and job.conversation.session_id:
                wording_prompt += (
                    "\nThis is a follow-up in an existing conversation: answer "
                    "the current question and do not repeat a previous answer."
                )
            wording, new_session_id = _word_reply(wording_prompt, job.conversation)
            if job.conversation and new_session_id and not job.conversation.session_id:
                job.conversation.session_id = new_session_id
                job.conversation.save(update_fields=["session_id"])
            answer = extract_first_json_object(wording)
            slug = answer.get("topic_slug")
            reply = answer.get("reply")
            if slug not in allowed or not isinstance(reply, str) or not reply.strip():
                raise ValueError("model output outside allowlist")
            job.response = {
                "intent": "help",
                "action": "model_reply",
                "reply": reply.strip()[:MAX_REPLY_LENGTH],
                "login_url": None,
                "topic_slug": slug,
                "query": query,
                "topic_slugs": allowed,
                "suggestions": [t for t in topics if t["slug"] == slug],
            }
            job.stage = ChatJob.Stage.DONE
    except (
        ValueError,
        KeyError,
        TypeError,
        requests.RequestException,
        ModelUnavailable,
        PromptTimeout,
    ) as error:
        logger.exception("chat agent job %s failed", job.pk)
        invalid_output = isinstance(error, ValueError)
        job.stage = ChatJob.Stage.FAILED
        if not topics:
            topics = select_topics(job.message)
        job.response = _suggestion_result(
            topics,
            error="invalid_model_output" if invalid_output else "model_unavailable",
        )

    job.save(update_fields=["stage", "intent", "model_used", "response"])


@transaction.atomic
def claim_chat_jobs(limit=5):
    """Claim a bounded batch with SKIP LOCKED, then release the transaction."""
    pks = list(
        ChatJob.objects.select_for_update(skip_locked=True)
        .filter(
            stage__in=[
                ChatJob.Stage.CLASSIFY,
                ChatJob.Stage.HANDLE,
                ChatJob.Stage.WORD,
            ],
            expires_at__gt=timezone.now(),
        )
        .order_by("created_at")
        .values_list("pk", flat=True)[:limit]
    )
    return list(ChatJob.objects.filter(pk__in=pks))


def process_chat_jobs(limit=5):
    """Never hold the claim transaction across a 20–90s model call."""
    jobs = claim_chat_jobs(limit)
    for job in jobs:
        process_job(job)
    return len(jobs)
