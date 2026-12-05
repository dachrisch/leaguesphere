"""Guided feedback: draft, duplicate search, confirmation and undo.

A draft is a normal ``ChatRun`` record. The external GitHub write only happens
after an explicit confirmation of the exact payload hash, and every state
transition is persisted before and after the network call.
"""

import hashlib
import hmac
import json
import re
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from league_manager.chat_agent import github_client
from league_manager.chat_agent.models import (
    ChatConversation,
    ChatRun,
    ChatTicketSearch,
)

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
UNDO_REASON_MAX = 500
DRAFT_DAILY_LIMIT = 5
CONFIRM_DAILY_LIMIT = 3
GLOBAL_DAILY_LIMIT = 20
SEARCH_HOURLY_LIMIT = 20
UNDO_WINDOW_SECONDS = 600
# A confirmation younger than this may still be talking to GitHub: a second
# confirm waits instead of reconciling (which would find nothing yet and
# create a duplicate). Longer than the GitHub calls of one confirm can take.
CONFIRM_LEASE_SECONDS = 120
ISSUE_HEADER = "Meldung aus dem LeagueSphere-Hilfe-Chat:"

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
CONFIRM_IN_PROGRESS = (
    "Die Veröffentlichung läuft noch. Bitte warte einen Moment und prüfe "
    "dann erneut."
)
RECONCILE_PENDING = (
    "Die letzte Veröffentlichung ist noch ungeklärt. Bestätige den Entwurf "
    "erneut, damit kein doppeltes Issue entsteht."
)
SEARCH_LIMIT_WARNING = (
    "Die Duplikatsuche ist für diese Stunde ausgeschöpft. Du kannst das Ticket "
    "trotzdem erstellen."
)

EMAIL_PATTERN = re.compile(
    r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,255}\.[A-Za-z]{2,24}"
)
PHONE_PATTERN = re.compile(r"(?<!\w)\+?[0-9][0-9 ()\-/.]{5,24}[0-9](?!\w)")
MENTION_PATTERN = re.compile(r"@(?=[A-Za-z0-9])")
IMAGE_PATTERN = re.compile(r"!\[[^\]\n]{0,200}\]\([^)\n]{0,500}\)")
# Absolute, scheme-relative (``//host``) and ``www.`` links: GitHub turns all
# of them into live links.
URL_PATTERN = re.compile(r"(?:https?:)?//[^\s`<>]{1,500}|\bwww\.[^\s`<>]{1,500}")


def _enabled():
    return getattr(settings, "CHAT_AGENT_ENABLED", False)


def _draft_limit():
    return getattr(settings, "CHAT_TICKET_DRAFT_DAILY_LIMIT", DRAFT_DAILY_LIMIT)


def _confirm_limit():
    return getattr(settings, "CHAT_TICKET_CONFIRM_DAILY_LIMIT", CONFIRM_DAILY_LIMIT)


def _global_limit():
    return getattr(settings, "CHAT_TICKET_GLOBAL_DAILY_LIMIT", GLOBAL_DAILY_LIMIT)


def _search_limit():
    return getattr(settings, "CHAT_TICKET_SEARCH_HOURLY_LIMIT", SEARCH_HOURLY_LIMIT)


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


def _neutralize(text):
    """Defuse the Markdown that acts on others once the issue is public.

    @mentions would notify GitHub users, remote images load from the viewer's
    browser and bare links invite phishing under the project's name. Mentions
    get a zero-width space, images are dropped and links become code spans,
    so the reporter's words stay readable but inert.
    """
    text = IMAGE_PATTERN.sub("[Bild entfernt]", text)
    text = URL_PATTERN.sub(lambda match: "`{}`".format(match.group(0)), text)
    return MENTION_PATTERN.sub("@\u200b", text)


def _escape_html(text):
    """Raw HTML (``<a href>``, ``<img>``) renders in an issue body: show it as text."""
    return text.replace("<", "&lt;")


def _keyed(purpose, value, length):
    digest = hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        "{}:{}".format(purpose, value).encode("utf-8"),
        hashlib.sha256,
    )
    return digest.hexdigest()[:length]


def _run_marker(run):
    """An unguessable per-run token, put in the issue body for reconciling."""
    return "ls-chat-run-{}".format(_keyed("chat-run", run.pk, 24))


def _issue_body(run):
    """The published text: the confirmed body, quoted, plus a footer.

    The footer names the reporter by an opaque reference (no name, no id
    anyone outside can map) so moderation can trace abuse through ChatRun.
    """
    quoted = "\n".join(
        "> {}".format(line) if line else ">" for line in run.payload["body"].split("\n")
    )
    return "{}\n\n{}\n\n---\nMeldung {} · <!-- {} -->".format(
        ISSUE_HEADER,
        quoted,
        _keyed("chat-user", run.owner_id, 12),
        _run_marker(run),
    )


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
        # Published like the body, so it is defused like the body.
        redacted, _ = _redact(normalized)
        context[key] = _escape_html(_neutralize(redacted))
    return context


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
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")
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


def _confirm_quota_reached(user, run):
    """Today's confirmations, not counting ``run``: a retry is not a new ticket."""
    today = ChatRun.objects.filter(confirmed_at__gte=_day_start()).exclude(pk=run.pk)
    return (
        today.filter(owner=user).count() >= _confirm_limit()
        or today.count() >= _global_limit()
    )


def _confirm_in_flight(run):
    """A CONFIRMING run whose GitHub call may still be running."""
    lease = timedelta(seconds=CONFIRM_LEASE_SECONDS)
    return run.confirmed_at is not None and timezone.now() - run.confirmed_at < lease


def _search_quota_reached(user):
    since = timezone.now() - timedelta(hours=1)
    recent = ChatTicketSearch.objects.filter(owner=user, created_at__gte=since)
    return recent.count() >= _search_limit()


def _reconcile_pending(run):
    return run.state == ChatRun.State.FAILED and bool(run.result.get("uncertain"))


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
        if _reconcile_pending(run):
            # Editing now would drop the "uncertain" flag, and the next confirm
            # would skip the reconcile and could open a second issue.
            return _error("reconcile_pending", 409, warning=RECONCILE_PENDING)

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

    if run is None and _draft_quota_reached(request.user):
        return _error("rate_limited", 429)

    title, title_redacted = _redact(title)
    body, body_redacted = _redact(body)
    title = _neutralize(title)
    body = _escape_html(_neutralize(body))
    payload = _build_payload(category, title, body, context)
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
    cached = run.result.get("duplicates") or {}
    if cached.get("payload_hash") == run.payload_hash:
        return JsonResponse(
            {
                "available": True,
                "matches": cached.get("matches", []),
                "can_proceed": True,
                "note": DUPLICATE_NOTE,
            }
        )
    if _search_quota_reached(request.user):
        return _error(
            "search_limited",
            429,
            matches=[],
            can_proceed=True,
            warning=SEARCH_LIMIT_WARNING,
        )
    ChatTicketSearch.objects.create(owner=request.user)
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
    run.result = {
        **run.result,
        "duplicates": {"payload_hash": run.payload_hash, "matches": matches},
    }
    run.save(update_fields=["result", "updated_at"])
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
        # Serialise one user's confirmations, so two drafts confirmed at the
        # same moment cannot both pass the daily count.
        get_user_model().objects.select_for_update().filter(pk=request.user.pk).first()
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
            if _confirm_in_flight(run):
                return _error("in_progress", 409, warning=CONFIRM_IN_PROGRESS)
            # The confirming request died mid-call: reconcile, then retry.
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
        if _confirm_quota_reached(request.user, run):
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
        body = _issue_body(run)
        labels = list(run.payload["labels"])

    if reconcile:
        try:
            existing = github_client.find_issue_by_marker(_run_marker(run), since)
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
