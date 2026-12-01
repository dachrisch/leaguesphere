import json
import re
import uuid
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from league_manager.chat_agent import github_client, opencode_client
from league_manager.chat_agent.data_lookup import lookup_app_data
from league_manager.chat_agent.models import ChatConversation, ChatJob, ChatRun
from league_manager.chat_agent.router import (
    COOKIE_MAX_AGE,
    DRAFT_COOKIE,
    MAX_MESSAGE_LENGTH,
    OWNER_COOKIE,
    allow_anonymous_request,
    cookie_settings,
    route_message,
    signed_owner,
)


def _conversation_for(request, conversation_id):
    """Only the owner may read, continue or close a conversation."""
    conversations = ChatConversation.objects.filter(
        pk=conversation_id, expires_at__gt=timezone.now()
    )
    if request.user.is_authenticated:
        return conversations.filter(owner=request.user).first()
    owner_token = signed_owner(request)
    if owner_token is None:
        return None
    return conversations.filter(owner__isnull=True, anonymous_owner=owner_token).first()


@require_POST
def chat(request):
    if not getattr(settings, "CHAT_AGENT_ENABLED", False):
        return JsonResponse({"error": "chat_unavailable"}, status=503)
    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "invalid_json"}, status=400)
    message = payload.get("message") if isinstance(payload, dict) else None
    if not isinstance(message, str) or not message.strip():
        return JsonResponse({"error": "invalid_message"}, status=400)
    message = message.strip()
    if len(message) > MAX_MESSAGE_LENGTH:
        return JsonResponse({"error": "message_too_long"}, status=400)

    if not request.user.is_authenticated and not allow_anonymous_request(request):
        return JsonResponse({"error": "rate_limited"}, status=429)

    result = route_message(message)
    if request.user.is_authenticated and result["intent"] == "app_data":
        result = lookup_app_data(request.user, message)

    needs_model = (
        result["intent"] == "help"
        and result["action"] == "suggestions"
        and opencode_client.configured()
    )
    stage = ChatJob.Stage.CLASSIFY if needs_model else ChatJob.Stage.DONE
    stored_response = {} if needs_model else result
    if needs_model:
        result = {
            "intent": "help",
            "action": "queued",
            "reply": "Frage wird bearbeitet …",
            "login_url": None,
            "topic_slug": None,
            "suggestions": [],
        }

    owner_token = signed_owner(request)
    if owner_token is None:
        owner_token = uuid.uuid4().hex
    owner = request.user if request.user.is_authenticated else None
    anonymous_owner = "" if owner else owner_token

    conversation_id = payload.get("conversation_id")
    if conversation_id is not None:
        conversation = _conversation_for(request, conversation_id)
        if conversation is None:
            return JsonResponse({"error": "not_found"}, status=404)
        if conversation.state != ChatConversation.State.ACTIVE:
            return JsonResponse({"error": "conversation_closed"}, status=409)
    else:
        context = payload.get("context")
        context_key = context if isinstance(context, str) else ""
        conversation = ChatConversation.objects.create(
            owner=owner,
            anonymous_owner=anonymous_owner,
            context_key=context_key.strip()[:200],
            expires_at=timezone.now() + timedelta(seconds=COOKIE_MAX_AGE),
        )

    job = ChatJob.objects.create(
        owner=owner,
        anonymous_owner=anonymous_owner,
        conversation=conversation,
        message=message,
        intent=result["intent"],
        stage=stage,
        response=stored_response,
        expires_at=timezone.now() + timedelta(seconds=COOKIE_MAX_AGE),
    )
    response = JsonResponse(
        {
            "job_id": job.pk,
            "conversation_id": conversation.pk,
            "stage": job.stage,
            **result,
        },
        status=202,
    )
    if not request.user.is_authenticated:
        response.set_cookie(
            OWNER_COOKIE,
            signing.dumps(owner_token, salt="league_manager.chat_agent.owner"),
            **cookie_settings(),
        )
        if result["action"] == "sign_in":
            response.set_cookie(
                DRAFT_COOKIE,
                signing.dumps(message, salt="league_manager.chat_agent.draft"),
                **cookie_settings(),
            )
    return response


@require_GET
def get_job(request, job_id):
    if not getattr(settings, "CHAT_AGENT_ENABLED", False):
        return JsonResponse({"error": "chat_unavailable"}, status=503)
    jobs = ChatJob.objects.filter(pk=job_id, expires_at__gt=timezone.now())
    if request.user.is_authenticated:
        jobs = jobs.filter(owner=request.user)
    else:
        owner_token = signed_owner(request)
        if owner_token is None:
            return JsonResponse({"error": "not_found"}, status=404)
        jobs = jobs.filter(owner__isnull=True, anonymous_owner=owner_token)
    job = jobs.first()
    if job is None:
        return JsonResponse({"error": "not_found"}, status=404)
    return JsonResponse({"job_id": job.pk, "stage": job.stage, **job.response})


@require_GET
def get_conversation(request, conversation_id):
    if not getattr(settings, "CHAT_AGENT_ENABLED", False):
        return JsonResponse({"error": "chat_unavailable"}, status=503)
    conversation = _conversation_for(request, conversation_id)
    if conversation is None:
        return JsonResponse({"error": "not_found"}, status=404)
    turns = []
    for job in conversation.jobs.order_by("created_at"):
        turns.append({"role": "user", "text": job.message})
        answer = job.response or {}
        if answer.get("reply"):
            turns.append(
                {
                    "role": "assistant",
                    "text": answer["reply"],
                    "topic_slug": answer.get("topic_slug"),
                    "action": answer.get("action"),
                    "login_url": answer.get("login_url"),
                    "suggestions": answer.get("suggestions", []),
                }
            )
    return JsonResponse(
        {
            "conversation_id": conversation.pk,
            "state": conversation.state,
            "turns": turns,
        }
    )


@require_POST
def close_conversation(request, conversation_id):
    if not getattr(settings, "CHAT_AGENT_ENABLED", False):
        return JsonResponse({"error": "chat_unavailable"}, status=503)
    conversation = _conversation_for(request, conversation_id)
    if conversation is None:
        return JsonResponse({"error": "not_found"}, status=404)
    if conversation.state != ChatConversation.State.CLOSED:
        conversation.state = ChatConversation.State.CLOSED
        conversation.closed_at = timezone.now()
        conversation.save(update_fields=["state", "closed_at"])
    return JsonResponse({"state": conversation.state})


EMAIL_PATTERN = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_PATTERN = re.compile(r"(?:\+?\d[\d\s().-]{8,}\d)")
TICKET_CATEGORIES = {"bug": ["bug"], "feature": ["enhancement"]}
TICKET_RATE_LIMIT = 10


def _redact(text):
    without_email = EMAIL_PATTERN.sub("[email]", text)
    return PHONE_PATTERN.sub("[phone]", without_email)


def _user_required(request):
    if request.user.is_authenticated:
        return None
    return JsonResponse({"error": "authentication_required"}, status=403)


@require_POST
def ticket_draft(request):
    if not getattr(settings, "CHAT_AGENT_ENABLED", False):
        return JsonResponse({"error": "chat_unavailable"}, status=503)
    denied = _user_required(request)
    if denied:
        return denied
    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "invalid_json"}, status=400)
    category = payload.get("category") if isinstance(payload, dict) else None
    title = payload.get("title") if isinstance(payload, dict) else None
    body = payload.get("body") if isinstance(payload, dict) else None
    if category not in TICKET_CATEGORIES:
        return JsonResponse({"error": "invalid_category"}, status=400)
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 200:
        return JsonResponse({"error": "invalid_title"}, status=400)
    if not isinstance(body, str) or not 1 <= len(body.strip()) <= 4000:
        return JsonResponse({"error": "invalid_body"}, status=400)

    rate_key = "chat-agent:ticket:{}".format(request.user.pk)
    count = cache.get(rate_key, 0)
    if count >= TICKET_RATE_LIMIT:
        return JsonResponse({"error": "rate_limited"}, status=429)
    cache.set(rate_key, count + 1, timeout=COOKIE_MAX_AGE)

    redacted_body = _redact(body.strip())
    run = ChatRun.objects.create(
        owner=request.user,
        tool="ticket.create_draft",
        action=category,
        payload={
            "category": category,
            "title": title.strip(),
            "body": redacted_body,
        },
        reason="user submitted from help chat",
    )
    return JsonResponse(
        {
            "draft_id": run.pk,
            "category": category,
            "title": title.strip(),
            "body": redacted_body,
            "warning": "Bitte prüfe den Text vor dem Veröffentlichen; persönliche Daten wurden entfernt.",
            "confirm_url": reverse("chat-agent-ticket-confirm", args=[run.pk]),
        },
        status=201,
    )


@require_POST
def ticket_confirm(request, draft_id):
    if not getattr(settings, "CHAT_AGENT_ENABLED", False):
        return JsonResponse({"error": "chat_unavailable"}, status=503)
    denied = _user_required(request)
    if denied:
        return denied
    run = ChatRun.objects.filter(pk=draft_id, owner=request.user).first()
    if run is None:
        return JsonResponse({"error": "not_found"}, status=404)
    if run.state == ChatRun.State.COMMITTED:
        return JsonResponse({"state": run.state, **run.result})
    if run.state != ChatRun.State.DRAFT:
        return JsonResponse({"error": "invalid_state"}, status=409)
    if not github_client.configured():
        return JsonResponse({"error": "ticket_unavailable"}, status=503)

    result = github_client.create_issue(
        run.payload["title"],
        run.payload["body"],
        TICKET_CATEGORIES[run.action],
    )
    run.state = ChatRun.State.COMMITTED
    run.result = result
    run.issue_number = result["issue_number"]
    run.confirmed_at = timezone.now()
    run.save(update_fields=["state", "result", "issue_number", "confirmed_at"])
    return JsonResponse({"state": run.state, **result})


@require_POST
def ticket_undo(request, draft_id):
    if not getattr(settings, "CHAT_AGENT_ENABLED", False):
        return JsonResponse({"error": "chat_unavailable"}, status=503)
    denied = _user_required(request)
    if denied:
        return denied
    run = ChatRun.objects.filter(pk=draft_id, owner=request.user).first()
    if run is None:
        return JsonResponse({"error": "not_found"}, status=404)
    if run.state == ChatRun.State.UNDONE:
        return JsonResponse({"state": run.state, **run.result})
    if run.state != ChatRun.State.COMMITTED:
        return JsonResponse({"error": "invalid_state"}, status=409)
    if not github_client.configured():
        return JsonResponse({"error": "ticket_unavailable"}, status=503)

    github_client.close_issue(run.issue_number)
    run.state = ChatRun.State.UNDONE
    run.result = {**run.result, "reversal": "issue closed"}
    run.undone_at = timezone.now()
    run.save(update_fields=["state", "result", "undone_at"])
    return JsonResponse({"state": run.state, **run.result})
