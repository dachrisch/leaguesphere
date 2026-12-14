"""R2-2: link a Django account to its official on Moodle sign-in (D16, R7).

The link needs a Django login and a Moodle sign-in in the same session and the
user's confirmation; it never matches names or usernames, and shared team
accounts (``username == Team.name``) are refused. With ``AUTHZ_OFFICIAL_LINK``
off the sign-in is today's and the confirm page does not exist.
"""

from unittest.mock import patch

from django.contrib.auth.models import User
from django.contrib.sessions.backends.db import SessionStore
from django.db import IntegrityError
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from gamedays.models import Team
from gamedays.tests.setup_factories.factories import TeamFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.account_link import (
    ALREADY_LINKED,
    LINK_ACCOUNT_URL_NAME,
    OFFICIAL_TAKEN,
    SHARED_TEAM_ACCOUNT,
    LinkAccountView,
)
from officials.constants import MOODLE_LOGGED_IN_USER
from officials.identity import acting_official_id, sign_in_official, sign_out_official
from officials.models import Official
from officials.service.moodle.moodle_service import MoodleService
from officials.urls import OFFICIALS_MOODLE_LOGIN, OFFICIALS_SIGN_UP_LIST

NEXT = "/officials/gameday/sign-up/"
LINK_URL = reverse(LINK_ACCOUNT_URL_NAME)


class AccountLinkTestBase(TestCase):
    def setUp(self):
        self.team = TeamFactory(name="Dragons", description="Zenith Dragons")
        self.official = Official.objects.create(
            first_name="Rita", last_name="Ref", team=self.team
        )
        self.user = User.objects.create_user("rita.personal")

    def _moodle_sign_in(self):
        with patch.object(MoodleService, "login", return_value=self.official.pk):
            return self.client.post(
                reverse(OFFICIALS_MOODLE_LOGIN),
                {"username": "rita", "password": "secret", "next": NEXT},
            )

    def _linked_user_id(self):
        return Official.objects.get(pk=self.official.pk).user_id


@override_settings(AUTHZ_OFFICIAL_LINK=False)
class FlagOffTest(AccountLinkTestBase):
    def test_sign_in_redirects_as_before(self):
        self.client.force_login(self.user)

        pin_request_path_caches()
        with self.assertNumQueries(10):
            response = self._moodle_sign_in()

        assert response.status_code == 302
        assert response.url == NEXT
        assert self._linked_user_id() is None

    def test_confirm_page_does_not_exist(self):
        self.client.force_login(self.user)
        self._moodle_sign_in()

        pin_request_path_caches()
        with self.assertNumQueries(3):
            assert self.client.get(LINK_URL).status_code == 404


@override_settings(AUTHZ_OFFICIAL_LINK=True)
class OfferTest(AccountLinkTestBase):
    def test_signed_in_user_is_offered_the_link(self):
        self.client.force_login(self.user)

        pin_request_path_caches()
        with self.assertNumQueries(14):
            response = self._moodle_sign_in()

        assert response.status_code == 302
        assert response.url == f"{LINK_URL}?next=%2Fofficials%2Fgameday%2Fsign-up%2F"

    def test_a_personal_team_manager_is_offered_the_link(self):
        # a personal TM's username is not a team's name; the team grant does
        # not matter (D42: co-TMs may lack people.manage too)
        self.user.userprofile_set.create(team=self.team)
        self.client.force_login(self.user)

        pin_request_path_caches()
        with self.assertNumQueries(14):
            response = self._moodle_sign_in()

        assert response.url.startswith(LINK_URL)

    def test_a_shared_team_account_is_not_offered_the_link(self):
        team_account = User.objects.create_user(self.team.name)
        self.client.force_login(team_account)

        pin_request_path_caches()
        with self.assertNumQueries(13):
            response = self._moodle_sign_in()

        assert response.url == NEXT

    def test_a_team_account_in_other_letter_case_is_not_offered_the_link(self):
        team_account = User.objects.create_user(self.team.name.upper())
        self.client.force_login(team_account)

        pin_request_path_caches()
        with self.assertNumQueries(13):
            response = self._moodle_sign_in()

        assert response.url == NEXT

    def test_without_a_django_login_there_is_no_offer(self):
        pin_request_path_caches()
        with self.assertNumQueries(7):
            response = self._moodle_sign_in()

        assert response.url == NEXT

    def test_an_already_linked_user_is_not_offered_again(self):
        Official.objects.filter(pk=self.official.pk).update(user=self.user)
        self.client.force_login(self.user)

        pin_request_path_caches()
        with self.assertNumQueries(14):
            response = self._moodle_sign_in()

        assert response.url == NEXT

    def test_an_official_linked_to_someone_else_is_not_offered(self):
        other = User.objects.create_user("someone.else")
        Official.objects.filter(pk=self.official.pk).update(user=other)
        self.client.force_login(self.user)

        pin_request_path_caches()
        with self.assertNumQueries(14):
            response = self._moodle_sign_in()

        assert response.url == NEXT


@override_settings(AUTHZ_OFFICIAL_LINK=True)
class ConfirmTest(AccountLinkTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        self._moodle_sign_in()

    def test_page_names_the_account_and_the_official(self):
        pin_request_path_caches()
        with self.assertNumQueries(6):
            response = self.client.get(LINK_URL, {"next": NEXT})

        content = response.content.decode()
        assert response.status_code == 200
        assert "rita.personal" in content
        assert "Rita Ref" in content
        assert "Konto verknüpfen" in content

    def test_confirming_links_the_account(self):
        pin_request_path_caches()
        with self.assertNumQueries(11):
            response = self.client.post(LINK_URL, {"confirm": "1", "next": NEXT})

        assert response.status_code == 302
        assert response.url == NEXT
        assert self._linked_user_id() == self.user.pk

    def test_skipping_links_nothing(self):
        pin_request_path_caches()
        with self.assertNumQueries(6):
            response = self.client.post(LINK_URL, {"skip": "1", "next": NEXT})

        assert response.url == NEXT
        assert self._linked_user_id() is None

    def test_an_outside_next_falls_back_to_the_sign_up_list(self):
        pin_request_path_caches()
        with self.assertNumQueries(6):
            response = self.client.post(LINK_URL, {"skip": "1", "next": "//evil"})

        assert response.url == reverse(OFFICIALS_SIGN_UP_LIST)

    def test_a_team_named_like_the_account_after_the_offer_is_refused(self):
        Team.objects.filter(pk=self.team.pk).update(name=self.user.username)

        pin_request_path_caches()
        with self.assertNumQueries(8):
            response = self.client.post(LINK_URL, {"confirm": "1", "next": NEXT})

        assert response.status_code == 200
        assert str(SHARED_TEAM_ACCOUNT) in response.content.decode()
        assert self._linked_user_id() is None

    def test_the_offer_is_answered_once(self):
        self.client.post(LINK_URL, {"skip": "1", "next": NEXT})

        pin_request_path_caches()
        with self.assertNumQueries(3):
            response = self.client.post(LINK_URL, {"confirm": "1", "next": NEXT})

        assert response.status_code == 404
        assert self._linked_user_id() is None

    def test_another_django_login_after_the_moodle_sign_in_gets_no_page(self):
        # Shared device: A signed in to Moodle, B logs in to Django later.
        self.client.force_login(User.objects.create_user("someone.else"))

        pin_request_path_caches()
        with self.assertNumQueries(3):
            assert self.client.get(LINK_URL).status_code == 404

    def test_an_official_taken_meanwhile_is_reported(self):
        other = User.objects.create_user("someone.else")
        Official.objects.filter(pk=self.official.pk).update(user=other)

        pin_request_path_caches()
        with self.assertNumQueries(9):
            response = self.client.post(LINK_URL, {"confirm": "1", "next": NEXT})

        assert str(OFFICIAL_TAKEN) in response.content.decode()
        assert self._linked_user_id() == other.pk

    def test_a_link_needs_the_moodle_sign_in(self):
        session = self.client.session
        session.pop(MOODLE_LOGGED_IN_USER, None)
        session.save()

        pin_request_path_caches()
        with self.assertNumQueries(3):
            assert self.client.get(LINK_URL).status_code == 404


@override_settings(AUTHZ_OFFICIAL_LINK=True)
class NoOfferWithoutPasswordSignInTest(AccountLinkTestBase):
    def test_a_restored_moodle_session_gets_no_page(self):
        # what the remember-me restore leaves: the official, no offer marker
        self.client.force_login(self.user)
        session = self.client.session
        session[MOODLE_LOGGED_IN_USER] = self.official.pk
        session.save()

        pin_request_path_caches()
        with self.assertNumQueries(3):
            assert self.client.get(LINK_URL).status_code == 404


class LinkRaceTest(AccountLinkTestBase):
    """The update itself guards against a link written by a parallel request."""

    def test_official_taken_between_check_and_update(self):
        Official.objects.filter(pk=self.official.pk).update(
            user=User.objects.create_user("faster")
        )

        with self.assertNumQueries(3):
            assert LinkAccountView._link(self.user, self.official) == OFFICIAL_TAKEN

    def test_user_linked_between_check_and_update(self):
        other = Official.objects.create(first_name="O", last_name="X", team=self.team)
        Official.objects.filter(pk=other.pk).update(user=self.user)

        # savepoint, the refused update, rollback to and release of the savepoint
        with self.assertNumQueries(4):
            assert LinkAccountView._link(self.user, self.official) == ALREADY_LINKED

        assert self._linked_user_id() is None


class IdentityFallbackTest(AccountLinkTestBase):
    def _request(self, user=None, moodle_official=None):
        request = RequestFactory().get("/")
        request.session = SessionStore()
        if moodle_official is not None:
            request.session[MOODLE_LOGGED_IN_USER] = moodle_official
        request.user = user or self.user
        return request

    @override_settings(AUTHZ_OFFICIAL_LINK=True)
    def test_a_linked_user_acts_as_their_official_with_one_cached_query(self):
        Official.objects.filter(pk=self.official.pk).update(user=self.user)
        request = self._request()

        with self.assertNumQueries(1):
            assert acting_official_id(request) == self.official.pk
            assert acting_official_id(request) == self.official.pk

    @override_settings(AUTHZ_OFFICIAL_LINK=True)
    def test_the_moodle_session_wins_over_the_link(self):
        Official.objects.filter(pk=self.official.pk).update(user=self.user)

        with self.assertNumQueries(0):
            assert acting_official_id(self._request(moodle_official=99)) == 99

    @override_settings(AUTHZ_OFFICIAL_LINK=True)
    def test_an_anonymous_request_has_no_linked_official(self):
        from django.contrib.auth.models import AnonymousUser

        with self.assertNumQueries(0):
            assert acting_official_id(self._request(user=AnonymousUser())) is None

    @override_settings(AUTHZ_OFFICIAL_LINK=True)
    def test_signing_out_ends_the_link_until_the_next_sign_in(self):
        Official.objects.filter(pk=self.official.pk).update(user=self.user)
        request = self._request()

        with self.assertNumQueries(1):
            sign_out_official(request)
            assert acting_official_id(request) is None
            sign_in_official(request, self.official.pk, rotate_session=False)
            request.session.pop(MOODLE_LOGGED_IN_USER)
            assert acting_official_id(request) == self.official.pk

    @override_settings(AUTHZ_OFFICIAL_LINK=False)
    def test_with_the_flag_off_the_link_is_ignored(self):
        Official.objects.filter(pk=self.official.pk).update(user=self.user)

        with self.assertNumQueries(0):
            assert acting_official_id(self._request()) is None


class LinkFieldTest(AccountLinkTestBase):
    # query-assertion-exempt: User.delete cascades over every app's user relations; its count is not this feature's
    def test_deleting_the_user_keeps_the_official_unlinked(self):
        Official.objects.filter(pk=self.official.pk).update(user=self.user)

        self.user.delete()

        assert self._linked_user_id() is None

    def test_one_account_links_to_one_official_only(self):
        Official.objects.filter(pk=self.official.pk).update(user=self.user)
        other = Official.objects.create(first_name="O", last_name="X", team=self.team)

        with self.assertNumQueries(1), self.assertRaises(IntegrityError):
            Official.objects.filter(pk=other.pk).update(user=self.user)
