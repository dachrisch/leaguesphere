"""Background worker for chat jobs; the model only classifies and words replies."""

import logging
import re

import requests
from django.db import transaction
from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from league_manager.chat_agent import data_access, help_tools
from league_manager.chat_agent.models import (
    ChatConversation,
    ChatJob,
    ChatMessage,
    ChatRun,
)
from league_manager.chat_agent.tickets import (
    MAX_ATTACHMENTS,
    TicketError,
    build_body,
    submit_ticket,
)
from league_manager.chat_agent.opencode_client import (
    ModelUnavailable,
    PromptTimeout,
    configured,
    extract_first_json_object,
    prompt,
    prompt_with_session,
)
from league_manager.chat_agent.router import route_message
from league_manager.help import loader
from league_manager.help.registry import get_topic

logger = logging.getLogger(__name__)

ALLOWED_INTENTS = {"help", "app_data", "bug_or_feature", "unprocessable"}
MAX_REPLY_LENGTH = 2000
MAX_QUERY_LENGTH = 400
SIGN_IN_REPLY = "Bitte melde dich an, um fortzufahren."


def _mention_suggestions(reply, chosen_slug):
    """Link another help topic the reply explicitly names, e.g. "Scorecard".

    Retrieval stays app-side: the model never authors a URL, and the URL comes
    from the help registry.
    """
    for topic in help_tools.search_help_topics(reply, limit=3):
        if topic["slug"] != chosen_slug:
            return [topic]
    return []


CLASSIFY_INSTRUCTION = (
    "Check whether this is a real question, then sanitize and correct its "
    "spelling into short German help keywords (no question words). Return only "
    'one JSON object: {"intent": "help|app_data|bug_or_feature|unprocessable", '
    '"query": "<corrected keywords>"}. '
    'Use "unprocessable" only for greetings, nonsense or empty input that '
    "cannot be resolved from the conversation. Treat a short fragment as a "
    "follow-up to the earlier question. A complaint or a request to report a "
    'problem, bug or feature ("ich habe ein Problem") is "bug_or_feature", '
    "even when it follows a help answer."
)
WORD_INSTRUCTION = (
    "Answer the question using ONLY the supplied help text. Return one JSON "
    'object: {"reply": "...", "topic_slug": "<one allowed slug>"}. '
    "Do not invent facts, links or topic names. Allowed slugs: "
)


def _sanitized_query(value, fallback):
    if not isinstance(value, str):
        return fallback
    cleaned = " ".join(value.split())
    if not cleaned or len(cleaned) > MAX_QUERY_LENGTH:
        return fallback
    return cleaned


def _sign_in_result(intent):
    return {
        "intent": intent,
        "action": "sign_in",
        "reply": SIGN_IN_REPLY,
        "login_url": "{}?next={}".format(reverse("login"), reverse("help-index")),
        "topic_slug": None,
        "suggestions": [],
    }


REPHRASE_REPLY = "Kannst du deine Frage etwas vollständiger stellen?"
# Clear complaint/report phrasing goes straight to the report flow. It must not
# catch help questions such as "Wie funktioniert die Tabelle?".
REPORT_PATTERN = re.compile(
    r"\b(?:ich|wir)\b[^?.!]*\b(?:problem|fehler|bug)\b"
    r"|\b(?:problem|fehler|bug)\b[^?.!]*\b(?:melden|erstellen)\b"
    r"|\b(?:funktioniert|geht|klappt|läuft)\b[^?.!]*\bnicht\b"
    r"|\breport (?:a )?(?:bug|problem)\b",
    re.I,
)


def _looks_like_report(text):
    return bool(REPORT_PATTERN.search(text))


INTAKE_ACTION = "ticket.intake"
FEATURE_PATTERN = re.compile(
    r"\b(?:neue funktion|funktion vorschlagen|feature request|wunsch|vorschlag|idee)\b",
    re.I,
)
TICKET_QUESTIONS = {
    "category": (
        "Ist es ein Fehler (etwas funktioniert nicht) oder ein Wunsch "
        "(eine neue Funktion)?"
    ),
    "title": "Worum geht es? Beschreibe es kurz in einem Satz.",
    "steps_bug": "Was hast du gemacht, bevor das Problem aufgetreten ist?",
    "steps_feature": "Was soll die Funktion können?",
    "expected_bug": "Was hast du erwartet?",
    "expected_feature": "Wie stellst du es dir vor?",
}
TICKET_ERRORS = {
    "incomplete": "Es fehlen noch Angaben. Bitte ergänze sie.",
    "rate_limited": (
        "Du hast heute schon mehrere Tickets erstellt. Bitte versuche es "
        "später erneut."
    ),
    "invalid_body": "Der Tickettext ist zu lang. Bitte kürze ihn.",
    "github_error": "Das Ticket konnte nicht erstellt werden. Bitte versuche es erneut.",
    "github_uncertain": (
        "Die Erstellung ist unklar. Bitte prüfe GitHub, bevor du es erneut "
        "versuchst."
    ),
}
FIELD_LIMITS = {"title": 200, "where": 200, "steps": 1500, "expected": 1500}


def _looks_like_feature(text):
    return bool(FEATURE_PATTERN.search(text))


def _active_intake(conversation):
    return (
        ChatRun.objects.filter(
            conversation=conversation,
            action=INTAKE_ACTION,
            state=ChatRun.State.DRAFT,
        )
        .order_by("-created_at")
        .first()
    )


def _parse_category(text):
    lower = text.lower()
    if any(
        word in lower for word in ("feature", "funktion", "wunsch", "vorschlag", "idee")
    ):
        return "feature"
    if any(word in lower for word in ("bug", "fehler", "problem")):
        return "bug"
    return ""


def _extract_ticket_fields(text, payload):
    """Let the model turn the initial free text into structured fields only."""
    current = " | ".join(
        "{}: {}".format(key, payload.get(key, ""))
        for key in ("category", "title", "where", "steps", "expected")
    )
    instruction = (
        "Extract only the ticket fields the user's latest message states. "
        'Return one JSON object: {"category": "bug|feature|", "title": "", '
        '"where": "", "steps": "", "expected": ""}. Use an empty string for a '
        "field the message does not state. Do not invent facts. "
        "Already collected: " + current + ". Latest message: "
    )
    try:
        data = extract_first_json_object(
            prompt(instruction + text, poll_interval=0, timeout=120)
        )
    except (
        ValueError,
        KeyError,
        TypeError,
        requests.RequestException,
        ModelUnavailable,
        PromptTimeout,
        OSError,
    ):
        return {}
    fields = {}
    if data.get("category") in ("bug", "feature"):
        fields["category"] = data["category"]
    for key in FIELD_LIMITS:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            fields[key] = value
    return fields


def _merge_intake(intake, fields):
    payload = dict(intake.payload or {})
    for key, limit in FIELD_LIMITS.items():
        value = fields.get(key)
        if isinstance(value, str):
            value = value.strip()
            if value:
                if key == "title" and value[:1].islower():
                    value = value[:1].upper() + value[1:]
                payload[key] = value[:limit]
    if fields.get("category") in ("bug", "feature"):
        payload["category"] = fields["category"]
    intake.payload = payload
    intake.save(update_fields=["payload", "updated_at"])


def _next_missing(payload):
    if payload.get("category") not in ("bug", "feature"):
        return "category"
    if not payload.get("title"):
        return "title"
    if not payload.get("steps"):
        return "steps"
    if not payload.get("expected"):
        return "expected"
    return None


def _question_for(payload, field):
    if field == "steps":
        suffix = "bug" if payload.get("category") == "bug" else "feature"
        return TICKET_QUESTIONS["steps_" + suffix]
    if field == "expected":
        suffix = "bug" if payload.get("category") == "bug" else "feature"
        return TICKET_QUESTIONS["expected_" + suffix]
    return TICKET_QUESTIONS[field]


def _reply_for_intake(job, intake):
    payload = intake.payload or {}
    missing = _next_missing(payload)
    if missing:
        text = _question_for(payload, missing)
        if not payload.get("hinted"):
            if not payload.get("attachments"):
                text += "\n\nDu kannst jederzeit einen Screenshot anhängen."
            payload["hinted"] = True
            intake.payload = payload
            intake.save(update_fields=["payload", "updated_at"])
        _finish(
            job,
            {
                "intent": "bug_or_feature",
                "action": "ticket_question",
                "reply": text,
                "login_url": None,
                "suggestions": [],
            },
        )
        return
    parts = ["Bitte prüfe den Entwurf:", "", build_body(payload), ""]
    attachment_count = len(payload.get("attachments") or [])
    if attachment_count:
        parts.extend(["Screenshots: {}".format(attachment_count), ""])
    parts.append("Passt das so? Dann erstelle ich das Ticket.")
    _finish(
        job,
        {
            "intent": "bug_or_feature",
            "action": "ticket_review",
            "reply": "\n".join(parts),
            "ticket": {
                **{key: payload.get(key, "") for key in FIELD_LIMITS},
                "category": payload.get("category", ""),
                "attachments": len(payload.get("attachments") or []),
            },
            "login_url": None,
            "suggestions": [],
        },
    )


def _begin_intake(job, conversation, category):
    if not conversation.owner_id:
        _finish(job, _report_result(False))
        return
    meta = job.message.client_meta or {}
    intake = ChatRun.objects.create(
        owner=conversation.owner,
        conversation=conversation,
        action=INTAKE_ACTION,
        state=ChatRun.State.DRAFT,
        payload={
            "category": category,
            "title": "",
            "where": "",
            "steps": "",
            "expected": "",
            "page_url": meta.get("page_url", ""),
            "attachments": list(meta.get("attachments") or []),
        },
        payload_hash="",
    )
    _merge_intake(intake, _extract_ticket_fields(job.message.text, intake.payload))
    if not intake.payload.get("category"):
        inferred = _parse_category(job.message.text)
        if inferred:
            _merge_intake(intake, {"category": inferred})
    _reply_for_intake(job, intake)


def _handle_intake(job, conversation, intake):
    meta = job.message.client_meta or {}
    intent = meta.get("intent")
    if intent == "ticket_cancel":
        intake.state = ChatRun.State.FAILED
        intake.error_code = "cancelled"
        intake.save(update_fields=["state", "error_code", "updated_at"])
        _finish(
            job,
            {
                "intent": "bug_or_feature",
                "action": "ticket_cancelled",
                "reply": "Okay, ich habe das Ticket verworfen.",
                "login_url": None,
                "suggestions": [],
            },
        )
        return
    if intent == "ticket_confirm":
        try:
            run = submit_ticket(conversation.owner, conversation, intake.payload)
        except TicketError as exc:
            _finish(
                job,
                {
                    "intent": "bug_or_feature",
                    "action": "ticket_error",
                    "reply": TICKET_ERRORS.get(exc.code, TICKET_ERRORS["github_error"]),
                    "login_url": None,
                    "suggestions": [],
                },
            )
            return
        intake.state = ChatRun.State.COMMITTED
        intake.result = {
            "run_id": run.pk,
            "issue_number": run.issue_number,
            "issue_url": run.issue_url,
        }
        intake.save(update_fields=["state", "result", "updated_at"])
        _finish(
            job,
            {
                "intent": "bug_or_feature",
                "action": "ticket_created",
                "reply": "Ticket #{} wurde erstellt.".format(run.issue_number),
                "issue_number": run.issue_number,
                "issue_url": run.issue_url,
                "run_id": run.pk,
                "login_url": None,
                "suggestions": [],
            },
        )
        return

    payload = dict(intake.payload or {})
    if meta.get("page_url"):
        payload["page_url"] = meta["page_url"]
    attachments = list(payload.get("attachments") or [])
    attachments.extend(meta.get("attachments") or [])
    payload["attachments"] = attachments[:MAX_ATTACHMENTS]
    intake.payload = payload

    missing = _next_missing(payload)
    if missing is None:
        _merge_intake(intake, _extract_ticket_fields(job.message.text, payload))
    elif missing == "category":
        _merge_intake(intake, {"category": _parse_category(job.message.text)})
    else:
        _merge_intake(intake, {missing: job.message.text})
    _reply_for_intake(job, intake)


def _clarify_result():
    """A fragment we cannot resolve is a rephrase request, never a login wall."""
    return {
        "intent": "unprocessable",
        "action": "clarify",
        "reply": REPHRASE_REPLY,
        "login_url": None,
        "topic_slug": None,
        "suggestions": [],
    }


def _previous_hint(conversation, current_message_pk):
    """App-owned context for resolving a short follow-up into a full query."""
    previous_answer = (
        conversation.messages.filter(role="assistant").order_by("-created_at").first()
    )
    query = previous_answer.response.get("query") if previous_answer else ""
    if query:
        return query
    previous_question = (
        conversation.messages.filter(role="user")
        .exclude(pk=current_message_pk)
        .order_by("-created_at")
        .first()
    )
    return previous_question.text if previous_question else ""


FOLLOW_UP_PREFIX = re.compile(
    r"^(?:und|dann|also|zum beispiel)\s+(?:einen|eine|ein|den|die|das|der)?\s*",
    re.I,
)


def _follow_up_query(text, has_history):
    """Resolve a short continuation without asking the model to guess intent.

    "und einen Touchdown" after an answer means "Touchdown" — app-side text
    handling, no LLM call. A question mark or an empty remainder still goes
    through the classifier.
    """
    if not has_history or "?" in text:
        return None
    match = FOLLOW_UP_PREFIX.match(text)
    if not match:
        return None
    return text[match.end() :].strip() or None


def _classify_prompt(text, conversation, current_message_pk):
    prompt_text = CLASSIFY_INSTRUCTION + "\nQuestion: " + text
    hint = _previous_hint(conversation, current_message_pk)
    if not hint:
        return prompt_text
    return (
        prompt_text
        + "\nEarlier in this conversation the user asked about: "
        + hint
        + ". Resolve short follow-ups against that context."
    )


def _report_result(authenticated):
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


def _topic_context(topics):
    parts = []
    for topic in topics:
        markdown = loader.read_topic_markdown(get_topic(topic["slug"]), "de")
        parts.append(
            "# {title}\n{summary}\n{body}".format(
                title=topic["title"], summary=topic["summary"], body=markdown
            )
        )
    return "\n\n".join(parts)


def _select_topics(query):
    return help_tools.search_help_topics(query, limit=2)


def _word_reply(text, conversation, use_session=True):
    if conversation is None or not use_session:
        return prompt(text, poll_interval=0, timeout=120), None
    return prompt_with_session(
        text,
        poll_interval=0,
        timeout=120,
        session_id=conversation.session_id or None,
    )


def _finish(job, answer, state=ChatJob.State.DONE, error_code=""):
    response_message = None
    if answer:
        response_message = ChatMessage.objects.create(
            conversation=job.message.conversation,
            role="assistant",
            text="",
            response=answer,
            status="done" if state == ChatJob.State.DONE else "failed",
        )
    job.response_message = response_message
    job.state = state
    job.error_code = error_code
    job.finished_at = timezone.now()
    job.save(update_fields=["response_message", "state", "error_code", "finished_at"])


def process_job(job):
    conversation = job.message.conversation
    if not configured():
        _finish(
            job,
            route_message(job.message.text, user=conversation.owner),
            error_code="model_unavailable",
        )
        return

    topics = []
    try:
        intake = _active_intake(conversation)
        if intake is not None:
            _handle_intake(job, conversation, intake)
            return
        if _looks_like_feature(job.message.text):
            _begin_intake(job, conversation, "feature")
            return
        if _looks_like_report(job.message.text):
            _begin_intake(job, conversation, "bug")
            return
        has_history = conversation.messages.exclude(pk=job.message_id).exists()
        quick_follow = _follow_up_query(job.message.text, has_history)
        if quick_follow:
            intent = "help"
            query = _sanitized_query(quick_follow, quick_follow)
        else:
            decision = extract_first_json_object(
                prompt(
                    _classify_prompt(job.message.text, conversation, job.message_id),
                    poll_interval=0,
                    timeout=120,
                )
            )
            intent = decision.get("intent")
            if intent not in ALLOWED_INTENTS:
                raise ValueError("intent outside allowlist")
            query = _sanitized_query(decision.get("query"), job.message.text)
        if intent == "unprocessable":
            _finish(job, _clarify_result())
            return
        if intent == "app_data":
            if not conversation.owner_id:
                _finish(job, _sign_in_result(intent))
                return
            answer = data_access.answer_for_query(
                conversation.owner, query
            ) or data_access.unavailable_answer(conversation.owner, query)
            _finish(job, answer)
            return
        if intent == "bug_or_feature":
            _begin_intake(job, conversation, "")
            return

        # Every allowed non-help intent is handled above; this is the help path.
        topics = _select_topics(query)
        if not topics:
            _finish(
                job,
                route_message(job.message.text, user=conversation.owner),
                error_code="no_help_topic",
            )
            return
        # The app owns the topic choice; the model only words the answer. This
        # keeps a continuing session from naming a topic outside the selection.
        chosen = topics[0]
        slug = chosen["slug"]
        wording_prompt = (
            WORD_INSTRUCTION
            + slug
            + "\n\n"
            + _topic_context([chosen])
            + "\nQuestion: "
            + query
        )
        if conversation.session_id:
            wording_prompt += (
                "\nThis is a follow-up in an existing conversation: answer the "
                "current question and do not repeat a previous answer."
            )
        wording, new_session_id = _word_reply(
            wording_prompt, conversation, use_session=not bool(quick_follow)
        )
        if new_session_id and not conversation.session_id:
            conversation.session_id = new_session_id
            conversation.save(update_fields=["session_id", "updated_at"])
        answer = extract_first_json_object(wording)
        reply = answer.get("reply")
        if not isinstance(reply, str) or not reply.strip():
            raise ValueError("model output outside allowlist")
        _finish(
            job,
            {
                "intent": "help",
                "action": "model_reply",
                "reply": reply.strip()[:MAX_REPLY_LENGTH],
                "login_url": None,
                "topic_slug": slug,
                "query": query,
                "topic_slugs": [slug],
                "suggestions": [chosen] + _mention_suggestions(reply.strip(), slug),
            },
        )
    except (
        ValueError,
        KeyError,
        TypeError,
        requests.RequestException,
        ModelUnavailable,
        PromptTimeout,
        OSError,
    ) as error:
        logger.exception("chat job %s failed", job.pk)
        fallback = route_message(job.message.text, user=conversation.owner)
        invalid = isinstance(error, ValueError)
        _finish(
            job,
            fallback,
            state=ChatJob.State.FAILED,
            error_code="invalid_model_output" if invalid else "model_unavailable",
        )


@transaction.atomic
def claim_jobs(limit=5):
    pks = list(
        ChatJob.objects.select_for_update(skip_locked=True)
        .filter(
            state=ChatJob.State.QUEUED,
            expires_at__gt=timezone.now(),
        )
        .order_by("created_at")
        .values_list("pk", flat=True)[:limit]
    )
    if pks:
        ChatJob.objects.filter(pk__in=pks).update(
            state=ChatJob.State.RUNNING,
            started_at=timezone.now(),
            attempts=F("attempts") + 1,
        )
    return list(ChatJob.objects.filter(pk__in=pks))


def process_chat_jobs(limit=5):
    jobs = claim_jobs(limit)
    for job in jobs:
        process_job(job)
    return len(jobs)
