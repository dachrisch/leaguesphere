from functools import wraps

from django.views import View
from rest_framework.request import Request as DRFRequest

from gamedays.service.team_permission import PermissionHelper


def get_user_request_permission(view_func):
    @wraps(view_func)
    def _wrapped_view(request: View, *args, **kwargs):
        # Pass the authenticated DRF request through: ``authz_actor`` reads
        # the bound actor from it (a Django request would lose the actor).
        # The pass-check views decide the read themselves on their game and
        # set the flags afterwards, so the kernel answer is not asked here.
        target = request if isinstance(request, DRFRequest) else request.request
        user_permission = PermissionHelper.get_user_request_permission(
            target, kwargs.get("pk"), use_rbac=False
        )
        kwargs["user_permission"] = user_permission
        return view_func(request, *args, **kwargs)

    return _wrapped_view
