import json
import uuid
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from django.utils import timezone
from django.views.decorators.http import require_POST

from league_manager.chat_agent import opencode_client
from league_manager.chat_agent.data_lookup import lookup_app_data
from league_manager.chat_agent.models import ChatJob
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
    job = ChatJob.objects.create(
        owner=request.user if request.user.is_authenticated else None,
        anonymous_owner="" if request.user.is_authenticated else owner_token,
        message=message,
        intent=result["intent"],
        stage=stage,
        response=stored_response,
        expires_at=timezone.now() + timedelta(seconds=COOKIE_MAX_AGE),
    )
    response = JsonResponse(
        {
            "job_id": job.pk,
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
