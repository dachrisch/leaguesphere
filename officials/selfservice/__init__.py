"""Self-service access rules for officials.

One gate decides who may write: staff, or the official the Moodle session is
logged in as. Moodle users are always fixed to their own ``Official`` row - a
posted ``official_id`` is ignored for them - so a crafted form cannot write to
another official's data. Every write view added on top of this mixin inherits
that rule instead of repeating it.

The module is split into ``identity`` (Moodle session and name matching),
``policy`` (the write gate and its predicates), ``navigation`` (the
``next`` guard and the return-URL helpers) and ``views`` (one module per
group of write views). Everything that used to be importable from
``officials.selfservice`` is re-exported here, so existing imports keep
working unchanged.
"""

from django.shortcuts import get_object_or_404  # noqa: F401 - legacy patch seam

from officials.identity import acting_official_id

from .identity import (
    _tokens,
    delete_remember_cookie,
    name_matches_official,
    official_name_in_typed_name,
    restore_moodle_session,
    set_remember_cookie,
)
from .navigation import (
    ADD_ASSIGNMENT_URL_NAME,
    _form_error_message,
    ASSIGNMENTS_URL_NAME,
    CLAIM_URL_NAME,
    DFFL_DELETE_URL_NAME,
    EXTERNAL_DELETE_URL_NAME,
    EXTERNAL_EDIT_URL_NAME,
    MULTI_ADD_URL_NAME,
    UNASSIGN_URL_NAME,
    assignments_return_url,
    dffl_return_url,
    login_url_for,
    profile_gamelist_url,
    safe_next,
    season_from_request,
    selfservice_banner_context,
)
from .policy import (
    RECLAIM_ERROR,
    SelfServiceWriteMixin,
    can_edit_official,
    can_reclaim_official,
    can_take_over_typed_name,
)
from .views import (
    AddAssignmentView,
    ClaimGameOfficialView,
    DfflGameDeleteView,
    ExternalGameDeleteView,
    ExternalGameEditView,
    ExternalGameMultiAddView,
    MyAssignmentsView,
    UnassignGameOfficialView,
)

__all__ = [
    "ADD_ASSIGNMENT_URL_NAME",
    "_form_error_message",
    "_tokens",
    "ASSIGNMENTS_URL_NAME",
    "CLAIM_URL_NAME",
    "DFFL_DELETE_URL_NAME",
    "EXTERNAL_DELETE_URL_NAME",
    "EXTERNAL_EDIT_URL_NAME",
    "MULTI_ADD_URL_NAME",
    "RECLAIM_ERROR",
    "UNASSIGN_URL_NAME",
    "AddAssignmentView",
    "ClaimGameOfficialView",
    "DfflGameDeleteView",
    "ExternalGameDeleteView",
    "ExternalGameEditView",
    "ExternalGameMultiAddView",
    "MyAssignmentsView",
    "SelfServiceWriteMixin",
    "UnassignGameOfficialView",
    "acting_official_id",
    "assignments_return_url",
    "can_edit_official",
    "can_reclaim_official",
    "can_take_over_typed_name",
    "delete_remember_cookie",
    "dffl_return_url",
    "login_url_for",
    "name_matches_official",
    "official_name_in_typed_name",
    "profile_gamelist_url",
    "restore_moodle_session",
    "safe_next",
    "season_from_request",
    "selfservice_banner_context",
    "set_remember_cookie",
]
