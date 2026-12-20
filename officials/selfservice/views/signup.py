"""The Moodle sign-in and the gameday signups of officials.

Moved from ``officials/views.py`` (R3-6), which re-exports every name. Each
view changes only the signed-in official's own context (D54), except
``OfficialSignupRemoveView``: the league admin's ``officials.assign`` (D30).
"""

import logging

from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views import View
from requests import RequestException

from core.authz.views import CanRequiredMixin
from gamedays.constants import LEAGUE_GAMEDAY_DETAIL
from gamedays.models import Gameday
from gamedays.permissions import audited_write
from officials import account_link
from officials.forms import MoodleLoginForm
from officials.identity import (
    acting_official_id,
    moodle_official_id,
    sign_in_official,
    sign_out_official,
)
from officials.models import Official
from officials.service.moodle.moodle_api import MoodleApiException
from officials.service.moodle.moodle_service import MoodleService
from officials.service.remember_me import RememberMeService
from officials.service.signup_service import (
    DuplicateSignupError,
    MaxSignupError,
    OfficialSignupService,
    SignupClosedError,
    SignupLicenseError,
)
from officials.service.visibility import signup_actor

from ..events import (
    ACTION_LOGIN,
    OUTCOME_BLOCKED,
    OUTCOME_SUCCESS,
    REASON_INVALID_CREDENTIALS,
    REASON_MOODLE_UNAVAILABLE,
    REASON_NO_OFFICIAL,
    ROLE_SELF,
    record_event,
)
from ..identity import (
    delete_remember_cookie as _delete_remember_cookie,
    restore_moodle_session,
    set_remember_cookie as _set_remember_cookie,
)
from ..navigation import safe_next

logger = logging.getLogger("officials.views")

NO_OFFICIAL_FOR_MOODLE_USER = gettext_lazy(
    "officials.signup.no_official_for_moodle_user"
)


class MoodleLoginView(View):
    """Sign in as an official through Moodle.

    Self-service (D54): signing in changes only the visitor's own session (the
    acting official); the official is the one Moodle resolves for the posted
    credentials (``MoodleService.login``), never one the form names.
    """

    # R3-1 view check: changes only the visitor's own sign-in.
    self_service = True
    template_name = "officials/signup/moodle_login.html"
    form_class = MoodleLoginForm

    def get(self, request, *args, **kwargs):
        return render(
            request,
            self.template_name,
            {"form": MoodleLoginForm(initial={"next": request.GET.get("next", "")})},
        )

    def post(self, request, *args, **kwargs):
        form = MoodleLoginForm(request.POST)
        try:
            if form.is_valid():
                username = form.cleaned_data["username"]
                password = form.cleaned_data["password"]
                moodle_service = MoodleService()
                official_id = moodle_service.login(username, password)
                # Privilege boundary: drop the pre-auth session key so a
                # fixated anonymous session cannot become this logged-in one.
                sign_in_official(request, official_id)
                record_event(
                    official=official_id,
                    role=ROLE_SELF,
                    action=ACTION_LOGIN,
                    outcome=OUTCOME_SUCCESS,
                )

                # R2-2: offer to link a logged-in Django account (flag-gated).
                response = redirect(
                    account_link.offer_url(request) or safe_next(request)
                )
                if form.cleaned_data.get("remember_me"):
                    _set_remember_cookie(response, RememberMeService.issue(official_id))
                return response
        except MoodleApiException as error:
            record_event(
                role=ROLE_SELF,
                action=ACTION_LOGIN,
                outcome=OUTCOME_BLOCKED,
                reason=REASON_INVALID_CREDENTIALS,
            )
            form.add_error("", f"{error}")
        except Official.DoesNotExist:
            record_event(
                role=ROLE_SELF,
                action=ACTION_LOGIN,
                outcome=OUTCOME_BLOCKED,
                reason=REASON_NO_OFFICIAL,
            )
            form.add_error("", NO_OFFICIAL_FOR_MOODLE_USER)
        except RequestException as error:
            # A stale/missing MOODLE_URL (or an unreachable offd.de) used to
            # raise e.g. MissingSchema out of requests and 500 the login page.
            record_event(
                role=ROLE_SELF,
                action=ACTION_LOGIN,
                outcome=OUTCOME_BLOCKED,
                reason=REASON_MOODLE_UNAVAILABLE,
            )
            logger.warning("Moodle login could not be reached: %s", error)
            form.add_error(
                "",
                _("officials.signup.moodle_unavailable"),
            )
        return render(request, self.template_name, {"form": form})


class OfficialSignUpListView(View):
    """The signed-in official's gameday signups.

    Self-service (D54): shows and slides only the signed-in official's own
    session (``acting_official_id``, restored from the remember-me cookie);
    it writes nothing else.
    """

    # R3-1 view check: the signed-in official's own signup list.
    self_service = True
    template_name = "officials/signup/sign_up_list.html"

    def get(self, request, *args, **kwargs):
        from officials.urls import OFFICIALS_MOODLE_LOGIN

        official_id = acting_official_id(request)
        restored_cookie = None
        if official_id is None:
            restored = restore_moodle_session(request)
            if restored.official_id is not None:
                official_id = restored.official_id
                restored_cookie = restored.cookie_value
            else:
                response = redirect(reverse(OFFICIALS_MOODLE_LOGIN))
                if restored.matched:
                    _delete_remember_cookie(response)
                return response
        # R2-2: the short expiry guards the Moodle sign-in; an account acting
        # through its Official.user link keeps its Django session expiry.
        if moodle_official_id(request) is None:
            pass
        elif settings.DEBUG:
            request.session.set_expiry(600000)
        else:
            request.session.set_expiry(600)
        league = request.GET.get("league")
        from officials.urls import (
            OFFICIALS_SIGN_UP_FOR_GAMEDAY,
            OFFICIALS_PROFILE_LICENSE,
            OFFICIALS_SIGN_UP_LIST,
            OFFICIALS_SIGN_UP_CANCEL_FOR_GAMEDAY,
        )

        context = {
            **OfficialSignupService.get_signup_data(
                official_id, league, actor=signup_actor(request)
            ),
            "official_id": official_id,
            "url_pattern_gameday": LEAGUE_GAMEDAY_DETAIL,
            "url_pattern_signup": OFFICIALS_SIGN_UP_FOR_GAMEDAY,
            "url_pattern_signup_list": OFFICIALS_SIGN_UP_LIST,
            "url_pattern_official": OFFICIALS_PROFILE_LICENSE,
            "url_pattern_signup_cancel": OFFICIALS_SIGN_UP_CANCEL_FOR_GAMEDAY,
        }
        response = render(request, self.template_name, context)
        if restored_cookie:
            _set_remember_cookie(response, restored_cookie)
        return response


class OfficialSignOutView(View):
    """Sign out as an official.

    Self-service (D54): ends only the visitor's own official session and
    revokes the remember-me tokens the visitor's own cookie header carries.
    """

    # R3-1 view check: ends only the visitor's own sign-in.
    self_service = True

    def get(self, request, *args, **kwargs):
        # Revoke every selector in the raw header: legacy cookies at the old
        # path survive alongside the current one and would silently restore
        # the session after logout.
        RememberMeService.revoke_all_from_cookie_header(request.META.get("HTTP_COOKIE"))
        sign_out_official(request)
        messages.success(request, _("officials.signup.signed_out"))

        from officials.urls import OFFICIALS_MOODLE_LOGIN

        response = redirect(reverse(OFFICIALS_MOODLE_LOGIN))
        _delete_remember_cookie(response)
        return response


class CheckMoodleSessionMixin:
    """The signed-in official, else the Moodle login.

    A referee who holds only the remember-me cookie is signed in from it
    first (R3-6), as on the signup list, instead of being sent to the login;
    the rotated cookie goes back on the response (``with_restored_cookie``).
    """

    _restored_cookie = None

    def get_official_id(self, request):
        official_id = acting_official_id(request)
        if official_id is None:
            restored = restore_moodle_session(request)
            official_id = restored.official_id
            self._restored_cookie = restored.cookie_value
        if official_id is None:
            messages.error(
                request,
                _("officials.signup.session_expired"),
            )
            from officials.urls import OFFICIALS_MOODLE_LOGIN

            return redirect(reverse(OFFICIALS_MOODLE_LOGIN))
        return official_id

    def with_restored_cookie(self, response):
        if self._restored_cookie:
            _set_remember_cookie(response, self._restored_cookie)
        return response


class OfficialSignUpView(CheckMoodleSessionMixin, View):
    """Sign the signed-in official up for a gameday.

    Self-service (D54): the signup is the signed-in official's own
    (``get_official_id``: the session or the remember-me cookie, never a
    posted id); D43's window and D47's licence are checked in
    ``OfficialSignupService.create_signup``.
    """

    # R3-1 view check: the signed-in official's own signup.
    self_service = True

    def post(self, request, **kwargs):
        gameday_id = kwargs.get("gameday")
        official_id = self.get_official_id(request)
        if isinstance(official_id, HttpResponse):
            # redirect to login page
            return official_id
        try:
            OfficialSignupService.create_signup(
                gameday_id=gameday_id, official_id=official_id
            )
        except DuplicateSignupError as exception:
            messages.error(
                request,
                _("officials.signup.already_signed_up") % {"detail": exception},
            )
        except (
            MaxSignupError,
            SignupClosedError,
            SignupLicenseError,
        ) as exception:
            messages.error(request, f"{exception}")
        from officials.urls import OFFICIALS_SIGN_UP_LIST

        return self.with_restored_cookie(redirect(reverse(OFFICIALS_SIGN_UP_LIST)))


class OfficialSignUpCancelView(CheckMoodleSessionMixin, View):
    """Cancel the signed-in official's signup for a gameday.

    Self-service (D54): only the signed-in official's own signup
    (``get_official_id``), never a posted id.
    """

    # R3-1 view check: the signed-in official's own signup.
    self_service = True

    def post(self, request, **kwargs):
        gameday_id = kwargs.get("gameday")
        official_id = self.get_official_id(request)
        if isinstance(official_id, HttpResponse):
            # redirect to login page
            return official_id
        OfficialSignupService.cancel_signup(
            gameday_id=gameday_id, official_id=official_id
        )
        from officials.urls import OFFICIALS_SIGN_UP_LIST

        return self.with_restored_cookie(redirect(reverse(OFFICIALS_SIGN_UP_LIST)))


class OfficialSignupRemoveView(CanRequiredMixin, View):
    """Remove an official's signup for a gameday (D30): ``officials.assign`` on
    the gameday, so its league admin; staff while the ``officials`` area is
    *off*.

    Removing the signup ends the referee's rights on that gameday with the next
    request: they come from the signup alone. POST only (CSRF); a GET is 405.
    """

    can_action = "officials.assign"
    http_method_names = ["post"]

    def get_can_object(self):
        self.gameday = Gameday.objects.get(pk=self.kwargs["gameday"])
        return self.gameday

    def legacy_check(self) -> bool:
        return self.request.user.is_staff

    def post(self, request, gameday, official):
        # a SYSTEM_ADMIN's removal in a league that is *on* is audited (D5)
        with audited_write(request, "officials.assign", self.gameday):
            OfficialSignupService.cancel_signup(
                gameday_id=gameday, official_id=official
            )
        messages.success(request, _("officials.signup.signup_removed"))
        return redirect(
            safe_next(request, default=reverse(LEAGUE_GAMEDAY_DETAIL, args=[gameday]))
        )
