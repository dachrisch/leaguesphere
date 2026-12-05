"""Guided feedback: draft, duplicate search, confirmation and undo.

A draft is a normal ``ChatRun`` record. The external GitHub write only happens
after an explicit confirmation of the exact payload hash, and every state
transition is persisted before and after the network call.
"""

import base64
import binascii
import hashlib
import json
import re
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from league_manager.chat_agent import github_client
from league_manager.chat_agent.models import ChatConversation, ChatRun

ACTION_DRAFT = "ticket.draft"
CATEGORY_LABELS = {"bug": ("bug",), "feature": ("enhancement",)}
CONTEXT_LABELS = (
    ("page", "Seite"),
    ("league", "Liga"),
    ("season", "Saison"),
)
TITLE_MAX = 200
BODY_MAX = 4000
CONTEXT_MAX = 100
MAX_ATTACHMENTS = 3
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024
ALLOWED_ATTACHMENT_TYPES = ("image/png", "image/jpeg", "image/webp", "image/gif")
HASH_FIELDS = ("category", "title", "body", "labels")
UNDO_REASON_MAX = 500
DRAFT_DAILY_LIMIT = 5
CONFIRM_DAILY_LIMIT = 3
UNDO_WINDOW_SECONDS = 600

PII_WARNING = (
    "Bitte prüfe den Text vor dem Veröffentlichen: Er wird öffentlich auf "
    "GitHub sichtbar. Persönliche Daten können trotz automatischer Prüfung "
    "übersehen werden."
)
REDACTION_WARNING = (
    "Offensichtliche personenbezogene Daten (E-Mail oder Telefonnummer) wurden "
    "entfernt. Prüfe den Text trotzdem vollständig."
)
DUPLICATE_NOTE = (
    "Die Suche ist automatisch und zeigt mögliche Überschneidungen. Sie ist "
    "keine Garantie für oder gegen ein Duplikat."
)
SEARCH_WARNING = (
    "Die Duplikatsuche ist gerade nicht verfügbar. Du kannst das Ticket "
    "trotzdem erstellen; prüfe vorher die offenen Issues auf GitHub."
)
RECONCILE_WARNING = (
    "Der vorherige GitHub-Aufruf war unklar. Die erneute Prüfung ist "
    "fehlgeschlagen, deshalb wird noch kein neues Issue erstellt."
)
GUIDANCE = (
    "Melde dich an, um ein Feedback-Ticket zu erstellen. Hilfe findest du "
    "jederzeit unter /help/."
)
UNDO_COMMENT = "Closed via LeagueSphere help chat undo."

EMAIL_PATTERN = re.compile(
    r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,255}\.[A-Za-z]{2,24}"
)
PHONE_PATTERN = re.compile(r"(?<!\w)\+?[0-9][0-9 ()\-/.]{5,24}[0-9](?!\w)")


def _enabled():
    return getattr(settings, "CHAT_AGENT_ENABLED", False)


def _draft_limit():
    return getattr(settings, "CHAT_TICKET_DRAFT_DAILY_LIMIT", DRAFT_DAILY_LIMIT)


def _confirm_limit():
    return getattr(settings, "CHAT_TICKET_CONFIRM_DAILY_LIMIT", CONFIRM_DAILY_LIMIT)


def _undo_window():
    return getattr(settings, "CHAT_TICKET_UNDO_WINDOW_SECONDS", UNDO_WINDOW_SECONDS)


def _error(code, status, **extra):
    return JsonResponse({"error": code, **extra}, status=status)


def _signed_in_or_error(request):
    if request.user.is_authenticated:
        return None
    return _error(
        "authentication_required",
        403,
        guidance=GUIDANCE,
        login_url=reverse("login"),
    )


def _parse_json(request):
    try:
        data = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, _error("invalid_json", 400)
    if not isinstance(data, dict):
        return None, _error("invalid_json", 400)
    return data, None


def _normalize(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _redact(text):
    text, email_count = EMAIL_PATTERN.subn("[E-Mail entfernt]", text)

    phone_count = 0

    def replace_phone(match):
        nonlocal phone_count
        if sum(char.isdigit() for char in match.group(0)) >= 7:
            phone_count += 1
            return "[Telefonnummer entfernt]"
        return match.group(0)

    text = PHONE_PATTERN.sub(replace_phone, text)
    return text, bool(email_count or phone_count)


def _bounded_context(raw):
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("context must be an object")
    if set(raw) - {key for key, _ in CONTEXT_LABELS}:
        raise ValueError("unknown context key")
    context = {}
    for key, _ in CONTEXT_LABELS:
        value = raw.get(key)
        if value in (None, ""):
            continue
        if not isinstance(value, str):
            raise ValueError("context values must be strings")
        normalized = _normalize(value)
        if not normalized:
            continue
        if len(normalized) > CONTEXT_MAX:
            raise ValueError("context value too long")
        context[key] = normalized
    return context


def _parse_attachments(raw):
    if not raw:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_ATTACHMENTS:
        raise ValueError("invalid attachments")
    parsed = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("invalid attachment")
        name = item.get("name")
        content_type = item.get("content_type")
        data = item.get("data")
        if not isinstance(name, str) or not isinstance(content_type, str):
            raise ValueError("invalid attachment")
        if not isinstance(data, str) or content_type not in ALLOWED_ATTACHMENT_TYPES:
            raise ValueError("invalid attachment")
        name = _normalize(name)[:100] or "screenshot"
        if data.startswith("data:"):
            header, _, payload = data.partition(",")
            if "base64" not in header:
                raise ValueError("invalid attachment encoding")
            data = payload
        try:
            decoded = base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("invalid attachment encoding") from exc
        if not decoded or len(decoded) > MAX_ATTACHMENT_BYTES:
            raise ValueError("invalid attachment size")
        parsed.append(
            {
                "name": name,
                "content_type": content_type,
                "data": base64.b64encode(decoded).decode("ascii"),
            }
        )
    return parsed


def _attachment_body(body, attachments):
    if not attachments:
        return body
    lines = ["", "### Screenshots"]
    for attachment in attachments:
        url = github_client.upload_image(
            attachment["name"],
            attachment["content_type"],
            base64.b64decode(attachment["data"]),
        )
        lines.append("![{}]({})".format(attachment["name"], url))
    return "{}\n{}".format(body, "\n".join(lines))


def _build_payload(category, title, body, context):
    parts = [
        "{}: {}".format(label, context[key])
        for key, label in CONTEXT_LABELS
        if key in context
    ]
    if parts:
        body = "{}\n\n---\nKontext: {}".format(body, " · ".join(parts))
    return {
        "category": category,
        "title": title,
        "body": body,
        "labels": list(CATEGORY_LABELS[category]),
    }


def _payload_hash(payload):
    canonical = json.dumps(
        {key: payload.get(key) for key in HASH_FIELDS},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _payload_valid(payload):
    if not isinstance(payload, dict):
        return False
    category = payload.get("category")
    title = payload.get("title")
    body = payload.get("body")
    labels = payload.get("labels")
    if category not in CATEGORY_LABELS:
        return False
    if not isinstance(title, str) or not 1 <= len(title) <= TITLE_MAX:
        return False
    if not isinstance(body, str) or not 1 <= len(body) <= BODY_MAX:
        return False
    return labels == list(CATEGORY_LABELS[category])


def _warnings(redacted):
    warnings = [PII_WARNING]
    if redacted:
        warnings.insert(0, REDACTION_WARNING)
    return warnings


def _serialize_draft(run, warnings):
    return {
        "draft_id": run.pk,
        "run_id": run.pk,
        "state": run.state,
        "category": run.payload.get("category"),
        "title": run.payload.get("title"),
        "body": run.payload.get("body"),
        "labels": run.payload.get("labels", []),
        "attachments": [
            {"name": item.get("name", ""), "content_type": item.get("content_type", "")}
            for item in run.payload.get("attachments", [])
        ],
        "payload_hash": run.payload_hash,
        "warnings": warnings,
        "pii_warning": PII_WARNING,
        "confirm_url": reverse("chat-ticket-draft-confirm", args=[run.pk]),
        "duplicates_url": reverse("chat-ticket-draft-duplicates", args=[run.pk]),
        "undo_url": reverse("chat-ticket-run-undo", args=[run.pk]),
        "confirmed_at": run.confirmed_at.isoformat() if run.confirmed_at else None,
        "undo_deadline": (
            (run.confirmed_at + timedelta(seconds=_undo_window())).isoformat()
            if run.confirmed_at and run.state == ChatRun.State.COMMITTED
            else None
        ),
        "issue_number": run.issue_number or None,
        "issue_url": run.issue_url or None,
    }


def _serialize_run(run):
    return {
        "run_id": run.pk,
        "state": run.state,
        "issue_number": run.issue_number or None,
        "issue_url": run.issue_url or None,
        "undo": run.result.get("undo", {}),
    }


def _owned_run(request, run_id):
    return ChatRun.objects.filter(pk=run_id, owner=request.user).first()


def _owned_conversation(user, conversation_id):
    if not isinstance(conversation_id, int) or isinstance(conversation_id, bool):
        return None, _error("invalid_conversation", 400)
    conversation = ChatConversation.objects.filter(
        pk=conversation_id, owner=user
    ).first()
    if conversation is None:
        return None, _error("not_found", 404)
    return conversation, None


def _day_start():
    return timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)


def _draft_quota_reached(user):
    return (
        ChatRun.objects.filter(
            owner=user, action=ACTION_DRAFT, created_at__gte=_day_start()
        ).count()
        >= _draft_limit()
    )


def _confirm_quota_reached(user):
    return (
        ChatRun.objects.filter(owner=user, confirmed_at__gte=_day_start()).count()
        >= _confirm_limit()
    )


def _duplicate_query(run):
    tokens = re.findall(
        r"[0-9A-Za-zÄÖÜäöüß]{4,}",
        "{} {}".format(run.payload.get("title", ""), run.payload.get("body", "")[:500]),
    )
    unique = list(dict.fromkeys(tokens))
    if unique:
        return " ".join(unique[:6])
    return '"{}"'.format(run.payload.get("title", "").replace('"', " "))


def _record_failure(run, code, exc):
    run.state = ChatRun.State.FAILED
    run.error_code = code
    run.result = {
        "error": code,
        "uncertain": bool(exc.uncertain),
        "status": exc.status,
    }
    run.save(update_fields=["state", "error_code", "result", "updated_at"])


def _record_issue(run, result):
    run.state = ChatRun.State.COMMITTED
    run.error_code = ""
    run.issue_number = result["issue_number"]
    run.issue_url = result["issue_url"]
    run.result = {"issue_url": result["issue_url"], "issue_state": "open"}
    run.save(
        update_fields=[
            "state",
            "error_code",
            "issue_number",
            "issue_url",
            "result",
            "updated_at",
        ]
    )


@require_POST
def ticket_draft(request):
    if not _enabled():
        return _error("chat_unavailable", 503)
    denied = _signed_in_or_error(request)
    if denied is not None:
        return denied
    if not github_client.configured():
        return _error("ticket_unavailable", 503)
    data, error = _parse_json(request)
    if error is not None:
        return error

    run = None
    if "draft_id" in data:
        draft_id = data["draft_id"]
        if not isinstance(draft_id, int) or isinstance(draft_id, bool):
            return _error("invalid_draft", 400)
        run = _owned_run(request, draft_id)
        if run is None:
            return _error("not_found", 404)
        if run.state not in (ChatRun.State.DRAFT, ChatRun.State.FAILED):
            return _error("invalid_state", 409)

    conversation = None
    if "conversation_id" in data:
        conversation, error = _owned_conversation(request.user, data["conversation_id"])
        if error is not None:
            return error

    category = data.get("category")
    if category not in CATEGORY_LABELS:
        return _error("invalid_category", 400)
    title = data.get("title")
    if not isinstance(title, str):
        return _error("invalid_title", 400)
    title = _normalize(title)
    if not 1 <= len(title) <= TITLE_MAX:
        return _error("invalid_title", 400)
    body = data.get("body")
    if not isinstance(body, str):
        return _error("invalid_body", 400)
    body = _normalize(body)
    if not 1 <= len(body) <= BODY_MAX:
        return _error("invalid_body", 400)
    try:
        context = _bounded_context(data.get("context"))
    except ValueError:
        return _error("invalid_context", 400)
    try:
        attachments = _parse_attachments(data.get("attachments"))
    except ValueError:
        return _error("invalid_attachment", 400)

    if run is None and _draft_quota_reached(request.user):
        return _error("rate_limited", 429)

    title, title_redacted = _redact(title)
    body, body_redacted = _redact(body)
    payload = _build_payload(category, title, body, context)
    payload["attachments"] = attachments
    if len(payload["body"]) > BODY_MAX:
        return _error("invalid_body", 400)
    digest = _payload_hash(payload)
    if run is None:
        run = ChatRun.objects.create(
            owner=request.user,
            conversation=conversation,
            action=ACTION_DRAFT,
            state=ChatRun.State.DRAFT,
            payload=payload,
            payload_hash=digest,
        )
        status = 201
    else:
        run.conversation = conversation or run.conversation
        run.action = ACTION_DRAFT
        run.state = ChatRun.State.DRAFT
        run.payload = payload
        run.payload_hash = digest
        run.result = {}
        run.error_code = ""
        run.confirmed_at = None
        run.confirmed_by = None
        run.save()
        status = 200
    return JsonResponse(
        _serialize_draft(run, _warnings(title_redacted or body_redacted)),
        status=status,
    )


@require_GET
def ticket_duplicates(request, draft_id):
    if not _enabled():
        return _error("chat_unavailable", 503)
    denied = _signed_in_or_error(request)
    if denied is not None:
        return denied
    run = _owned_run(request, draft_id)
    if run is None:
        return _error("not_found", 404)
    if run.state not in (ChatRun.State.DRAFT, ChatRun.State.FAILED):
        return _error("invalid_state", 409)
    if not github_client.configured():
        return _error("ticket_unavailable", 503)
    try:
        matches = github_client.search_issues(
            _duplicate_query(run), run.payload["labels"][0]
        )
    except github_client.GitHubError:
        return _error(
            "search_failed",
            502,
            matches=[],
            can_proceed=True,
            warning=SEARCH_WARNING,
        )
    return JsonResponse(
        {
            "available": True,
            "matches": matches,
            "can_proceed": True,
            "note": DUPLICATE_NOTE,
        }
    )


@require_POST
def ticket_confirm(request, draft_id):
    if not _enabled():
        return _error("chat_unavailable", 503)
    denied = _signed_in_or_error(request)
    if denied is not None:
        return denied
    data, error = _parse_json(request)
    if error is not None:
        return error
    digest = data.get("payload_hash")
    if not isinstance(digest, str) or not digest or data.get("confirm") is not True:
        return _error("confirmation_required", 400)
    if not github_client.configured():
        return _error("ticket_unavailable", 503)

    with transaction.atomic():
        run = (
            ChatRun.objects.select_for_update()
            .filter(pk=draft_id, owner=request.user)
            .first()
        )
        if run is None:
            return _error("not_found", 404)
        if run.state == ChatRun.State.COMMITTED:
            if run.payload_hash != digest:
                return _error("payload_mismatch", 400)
            return JsonResponse(_serialize_draft(run, []), status=200)
        if run.state == ChatRun.State.CONFIRMING:
            if not run.result.get("uncertain"):
                return _error("invalid_state", 409)
            reconcile = True
        elif run.state in (ChatRun.State.DRAFT, ChatRun.State.FAILED):
            reconcile = bool(
                run.state == ChatRun.State.FAILED and run.result.get("uncertain")
            )
        else:
            return _error("invalid_state", 409)
        if run.payload_hash != digest:
            return _error("payload_mismatch", 400)
        if not _payload_valid(run.payload):
            return _error("invalid_payload", 400)
        if _confirm_quota_reached(request.user):
            return _error("rate_limited", 429)
        since = run.confirmed_at or run.created_at
        run.state = ChatRun.State.CONFIRMING
        run.confirmed_at = timezone.now()
        run.confirmed_by = request.user
        run.error_code = ""
        run.result = {"uncertain": True, "attempted_at": run.confirmed_at.isoformat()}
        run.save(
            update_fields=[
                "state",
                "confirmed_at",
                "confirmed_by",
                "error_code",
                "result",
                "updated_at",
            ]
        )
        title = run.payload["title"]
        body = run.payload["body"]
        labels = list(run.payload["labels"])

    if reconcile:
        try:
            existing = github_client.find_recent_issue(title, since)
        except github_client.GitHubError as exc:
            _record_failure(run, "github_reconcile_failed", exc)
            return _error(
                "github_reconcile_failed",
                502,
                retryable=True,
                uncertain=exc.uncertain,
                warning=RECONCILE_WARNING,
            )
        if existing is not None:
            _record_issue(
                run,
                {
                    "issue_number": existing["number"],
                    "issue_url": existing["url"],
                },
            )
            return JsonResponse(_serialize_draft(run, []), status=200)

    try:
        body = _attachment_body(body, run.payload.get("attachments") or [])
        result = github_client.create_issue(title, body, labels)
    except github_client.GitHubError as exc:
        code = "github_uncertain" if exc.uncertain else "github_error"
        _record_failure(run, code, exc)
        return _error(code, 502, retryable=True, uncertain=exc.uncertain)
    _record_issue(run, result)
    return JsonResponse(_serialize_draft(run, []), status=201)


@require_POST
def ticket_undo(request, run_id):
    if not _enabled():
        return _error("chat_unavailable", 503)
    denied = _signed_in_or_error(request)
    if denied is not None:
        return denied
    data, error = _parse_json(request)
    if error is not None:
        return error
    reason = data.get("reason") or ""
    if not isinstance(reason, str):
        return _error("invalid_reason", 400)
    reason, _ = _redact(_normalize(reason))
    if len(reason) > UNDO_REASON_MAX:
        return _error("invalid_reason", 400)
    if not github_client.configured():
        return _error("ticket_unavailable", 503)

    with transaction.atomic():
        run = (
            ChatRun.objects.select_for_update()
            .filter(pk=run_id, owner=request.user)
            .first()
        )
        if run is None:
            return _error("not_found", 404)
        if run.state == ChatRun.State.UNDONE:
            return JsonResponse(_serialize_run(run), status=200)
        if run.state not in (ChatRun.State.COMMITTED, ChatRun.State.UNDOING):
            return _error("invalid_state", 409)
        if run.confirmed_at is None or timezone.now() - run.confirmed_at > timedelta(
            seconds=_undo_window()
        ):
            return _error("undo_window_expired", 409)
        run.state = ChatRun.State.UNDOING
        run.undone_by = request.user
        run.undo_reason = reason
        run.save(update_fields=["state", "undone_by", "undo_reason", "updated_at"])

    try:
        result = github_client.close_issue(run.issue_number, UNDO_COMMENT)
    except github_client.GitHubError as exc:
        run.state = ChatRun.State.COMMITTED
        run.result = {
            **run.result,
            "undo": {
                "error": "github_error",
                "uncertain": bool(exc.uncertain),
                "status": exc.status,
            },
        }
        run.save(update_fields=["state", "result", "updated_at"])
        return _error("github_error", 502, retryable=True, uncertain=exc.uncertain)
    run.state = ChatRun.State.UNDONE
    run.undone_at = timezone.now()
    run.result = {**run.result, "undo": result}
    run.save(update_fields=["state", "undone_at", "result", "updated_at"])
    return JsonResponse(_serialize_run(run))


class TicketError(Exception):
    """A conversational ticket could not be created."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def build_body(payload):
    """Render the structured intake fields into the public issue body."""
    is_bug = payload.get("category") == "bug"
    parts = [
        "### Bug" if is_bug else "### Feature request",
        "",
        "**{}**".format(payload.get("title", "")),
        "",
        "**Wo ist es passiert?**",
        payload.get("page_url", ""),
    ]
    if payload.get("where"):
        parts.append(payload["where"])
    parts.extend(
        [
            "",
            "**Was hast du gemacht?**" if is_bug else "**Was möchtest du tun?**",
            payload.get("steps", ""),
            "",
            "**Was hast du erwartet?**" if is_bug else "**Wie stellst du es dir vor?**",
            payload.get("expected", ""),
        ]
    )
    return "\n".join(parts)


def submit_ticket(user, conversation, payload):
    """Create and confirm a ticket collected in the chat."""
    category = payload.get("category")
    title = _normalize(payload.get("title") or "")
    steps = _normalize(payload.get("steps") or "")
    expected = _normalize(payload.get("expected") or "")
    if category not in CATEGORY_LABELS or not title or not steps or not expected:
        raise TicketError("incomplete")
    if len(title) > TITLE_MAX or len(steps) > 1500 or len(expected) > 1500:
        raise TicketError("invalid_body")
    if _confirm_quota_reached(user):
        raise TicketError("rate_limited")
    body = build_body(payload)
    attachments = payload.get("attachments") or []
    draft_payload = _build_payload(category, title, body, {})
    draft_payload["attachments"] = attachments
    digest = _payload_hash(draft_payload)
    run = ChatRun.objects.create(
        owner=user,
        conversation=conversation,
        action=ACTION_DRAFT,
        state=ChatRun.State.CONFIRMING,
        payload=draft_payload,
        payload_hash=digest,
        confirmed_at=timezone.now(),
        confirmed_by=user,
        result={"uncertain": True, "attempted_at": timezone.now().isoformat()},
    )
    try:
        final_body = _attachment_body(body, attachments)
        result = github_client.create_issue(title, final_body, draft_payload["labels"])
    except github_client.GitHubError as exc:
        code = "github_uncertain" if exc.uncertain else "github_error"
        _record_failure(run, code, exc)
        raise TicketError(code) from exc
    _record_issue(run, result)
    return run
