import json
import uuid
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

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
    owner_token = signed_owner(request)
    if owner_token is None:
        owner_token = uuid.uuid4().hex
    job = ChatJob.objects.create(
        owner=request.user if request.user.is_authenticated else None,
        anonymous_owner="" if request.user.is_authenticated else owner_token,
        message=message,
        intent=result["intent"],
        stage=ChatJob.Stage.DONE,
        response=result,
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
