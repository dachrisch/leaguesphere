import json
import uuid
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext
from django.views.decorators.http import require_GET, require_POST

from league_manager.chat_agent import github_client, opencode_client
from league_manager.chat_agent.context import resolve_context
from league_manager.chat_agent.models import ChatConversation, ChatJob, ChatMessage
from league_manager.chat_agent.router import MAX_MESSAGE_LENGTH, route_message
from league_manager.chat_agent.tickets import _parse_attachments
from league_manager.chat_agent.tokens import OWNER_COOKIE, cookie_settings, signed_owner

CONVERSATION_TTL = 15 * 60
MESSAGE_LIMIT_PER_WINDOW = 30
RATE_WINDOW = 15 * 60


def _enabled():
    return getattr(settings, "CHAT_AGENT_ENABLED", False)


def _owner(request):
    if request.user.is_authenticated:
        return request.user, ""
    token = signed_owner(request)
    if token is None:
        token = uuid.uuid4().hex
    return None, token


def _conversation_for(request, conversation_id):
    conversations = ChatConversation.objects.filter(
        pk=conversation_id, expires_at__gt=timezone.now()
    )
    if request.user.is_authenticated:
        return conversations.filter(owner=request.user).first()
    token = signed_owner(request)
    if token is None:
        return None
    return conversations.filter(owner__isnull=True, anonymous_owner=token).first()


def _rate_limited(request):
    owner, token = _owner(request)
    key = "chat-rate:{}".format(owner.pk if owner else token)
    count = cache.get(key, 0)
    if count >= MESSAGE_LIMIT_PER_WINDOW:
        return True
    cache.set(key, count + 1, timeout=RATE_WINDOW)
    return False


@require_GET
def config(request):
    return JsonResponse(
        {
            "enabled": _enabled(),
            "ticket": {
                "enabled": _enabled() and github_client.configured(),
                "requires_sign_in": True,
            },
        }
    )


@require_POST
def create_conversation(request):
    if not _enabled():
        return JsonResponse({"error": "chat_unavailable"}, status=503)
    owner, token = _owner(request)
    context = resolve_context(request)
    conversation = ChatConversation.objects.create(
        owner=owner,
        anonymous_owner="" if owner else token,
        context_key=context["route_key"],
        expires_at=timezone.now() + timedelta(seconds=CONVERSATION_TTL),
    )
    response = JsonResponse(
        {"conversation_id": conversation.pk, "context": context}, status=201
    )
    if not owner:
        response.set_cookie(
            OWNER_COOKIE,
            signing.dumps(token, salt="league_manager.chat.owner"),
            **cookie_settings(),
        )
    return response


@require_GET
def conversation_detail(request, conversation_id):
    if not _enabled():
        return JsonResponse({"error": "chat_unavailable"}, status=503)
    conversation = _conversation_for(request, conversation_id)
    if conversation is None:
        return JsonResponse({"error": "not_found"}, status=404)
    turns = []
    for message in conversation.messages.order_by("created_at"):
        if message.text:
            turn = {"role": message.role, "text": message.text}
            if message.role == "user":
                attachments = (message.client_meta or {}).get("attachments") or []
                if attachments:
                    turn["attachments"] = attachments
            turns.append(turn)
        answer = message.response or {}
        if answer.get("reply"):
            turns.append(
                {
                    "role": "assistant",
                    "text": answer["reply"],
                    "suggestions": answer.get("suggestions") or [],
                    "login_url": answer.get("login_url"),
                    "action": answer.get("action"),
                    "ticket": answer.get("ticket"),
                    "issue_number": answer.get("issue_number"),
                    "issue_url": answer.get("issue_url"),
                    "run_id": answer.get("run_id"),
                }
            )
    pending_job = (
        ChatJob.objects.filter(
            message__conversation=conversation,
            expires_at__gt=timezone.now(),
            state__in=[ChatJob.State.QUEUED, ChatJob.State.RUNNING],
        )
        .order_by("-created_at")
        .values("id", "state")
        .first()
    )
    return JsonResponse(
        {
            "conversation_id": conversation.pk,
            "state": conversation.state,
            "turns": turns,
            "pending_job": (
                {"job_id": pending_job["id"], "state": pending_job["state"]}
                if pending_job
                else None
            ),
        }
    )


@require_POST
def create_message(request, conversation_id):
    if not _enabled():
        return JsonResponse({"error": "chat_unavailable"}, status=503)
    conversation = _conversation_for(request, conversation_id)
    if conversation is None:
        return JsonResponse({"error": "not_found"}, status=404)
    if conversation.state != ChatConversation.State.ACTIVE:
        return JsonResponse({"error": "conversation_closed"}, status=409)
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
    if _rate_limited(request):
        return JsonResponse({"error": "rate_limited"}, status=429)

    client_meta = {}
    page_url = payload.get("page_url")
    if isinstance(page_url, str) and page_url.strip():
        client_meta["page_url"] = page_url.strip()[:500]
    intent = payload.get("intent")
    if intent in ("ticket_confirm", "ticket_cancel"):
        client_meta["intent"] = intent
    try:
        attachments = _parse_attachments(payload.get("attachments"))
    except ValueError:
        return JsonResponse({"error": "invalid_attachment"}, status=400)
    if attachments:
        client_meta["attachments"] = attachments

    user_message = ChatMessage.objects.create(
        conversation=conversation, role="user", text=message, client_meta=client_meta
    )
    if opencode_client.configured():
        job = ChatJob.objects.create(
            message=user_message,
            state=ChatJob.State.QUEUED,
            expires_at=timezone.now() + timedelta(seconds=CONVERSATION_TTL),
        )
        answer = {
            "intent": "help",
            "action": "queued",
            "reply": gettext("league_manager.chat.reply.queued"),
            "login_url": None,
            "topic_slug": None,
            "suggestions": [],
        }
    else:
        answer = route_message(message, user=request.user)
        assistant = ChatMessage.objects.create(
            conversation=conversation, role="assistant", text="", response=answer
        )
        job = ChatJob.objects.create(
            message=user_message,
            response_message=assistant,
            state=ChatJob.State.DONE,
            expires_at=timezone.now() + timedelta(seconds=CONVERSATION_TTL),
        )
    conversation.last_activity = timezone.now()
    conversation.save(update_fields=["last_activity", "updated_at"])
    return JsonResponse(
        {
            "job_id": job.pk,
            "conversation_id": conversation.pk,
            "stage": job.state,
            **answer,
        },
        status=202,
    )


@require_GET
def job_detail(request, job_id):
    if not _enabled():
        return JsonResponse({"error": "chat_unavailable"}, status=503)
    jobs = ChatJob.objects.filter(pk=job_id, expires_at__gt=timezone.now())
    if request.user.is_authenticated:
        jobs = jobs.filter(message__conversation__owner=request.user)
    else:
        token = signed_owner(request)
        if token is None:
            return JsonResponse({"error": "not_found"}, status=404)
        jobs = jobs.filter(
            message__conversation__owner__isnull=True,
            message__conversation__anonymous_owner=token,
        )
    job = jobs.first()
    if job is None:
        return JsonResponse({"error": "not_found"}, status=404)
    answer = job.response_message.response if job.response_message else {}
    return JsonResponse(
        {
            "job_id": job.pk,
            "stage": job.state,
            "reply": answer.get("reply", ""),
            **answer,
        }
    )


@require_POST
def close_conversation(request, conversation_id):
    if not _enabled():
        return JsonResponse({"error": "chat_unavailable"}, status=503)
    conversation = _conversation_for(request, conversation_id)
    if conversation is None:
        return JsonResponse({"error": "not_found"}, status=404)
    if conversation.state != ChatConversation.State.CLOSED:
        conversation.state = ChatConversation.State.CLOSED
        conversation.closed_at = timezone.now()
        conversation.save(update_fields=["state", "closed_at", "updated_at"])
    return JsonResponse({"state": conversation.state})
