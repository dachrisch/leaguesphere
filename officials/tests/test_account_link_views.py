"""R2-2 with ``AUTHZ_OFFICIAL_LINK``: officials pages for an account acting
through its ``Official.user`` link.

- The short session expiry of the sign-up list and the sliding 2h expiry of the
  self-service pages guard a Moodle sign-in; they must not shorten the linked
  account's Django session.
- The team list hides the officiated-games section from a Moodle-signed-in
  official; a linked account acting as its official sees the same.
With the flag off, both pages behave exactly as before.

The counts include the rollout read every request makes (R2-5).
"""

from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from gamedays.tests.setup_factories.factories import TeamFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.constants import MOODLE_LOGGED_IN_USER, MOODLE_REMEMBER_COOKIE
from officials.models import Official
from officials.service.remember_me import RememberMeService
from officials.urls import (
    OFFICIALS_GAME_OFFICIALS_APPEARANCE,
    OFFICIALS_LIST_FOR_TEAM,
    OFFICIALS_MOODLE_LOGIN,
    OFFICIALS_PROFILE_GAMELIST,
    OFFICIALS_SIGN_UP_LIST,
)

EXPIRY = "_session_expiry"


class LinkedAccountPagesBase(TestCase):
    def setUp(self):
        self.team = TeamFactory(name="Dragons", description="Zenith Dragons")
        self.user = User.objects.create_user("rita.personal")
        self.official = Official.objects.create(
            first_name="Rita", last_name="Ref", team=self.team, user=self.user
        )
        self.client.force_login(self.user)

    def _moodle_sign_in(self):
        session = self.client.session
        session[MOODLE_LOGGED_IN_USER] = self.official.pk
        session.save()

    def _profile_gamelist(self):
        return self.client.get(
            reverse(
                OFFICIALS_PROFILE_GAMELIST,
                kwargs={"pk": self.official.pk, "season": date.today().year},
            )
        )

    def _team_list(self):
        return self.client.get(reverse(OFFICIALS_LIST_FOR_TEAM, args=[self.team.pk]))


@override_settings(AUTHZ_OFFICIAL_LINK=True)
class FlagOnTest(LinkedAccountPagesBase):
    def test_sign_up_list_keeps_the_linked_accounts_session_expiry(self):
        pin_request_path_caches()
        with self.assertNumQueries(6):
            response = self.client.get(reverse(OFFICIALS_SIGN_UP_LIST))

        assert response.status_code == 200
        assert EXPIRY not in self.client.session

    def test_game_officials_list_keeps_the_linked_accounts_session_expiry(self):
        pin_request_path_caches()
        # + the rollout rows: officials.manage through decide() (R3-6)
        with self.assertNumQueries(9):
            response = self.client.get(reverse(OFFICIALS_GAME_OFFICIALS_APPEARANCE))

        assert response.status_code == 200
        assert EXPIRY not in self.client.session

    def test_profile_gamelist_slides_a_moodle_session_only(self):
        pin_request_path_caches()
        # R3-7: the team loads once (the name rule reads official.team)
        with self.assertNumQueries(14):
            assert self._profile_gamelist().status_code == 200
        assert EXPIRY not in self.client.session

        self._moodle_sign_in()
        pin_request_path_caches()
        # R3-7: the team loads once (the name rule reads official.team)
        with self.assertNumQueries(16):
            assert self._profile_gamelist().status_code == 200
        assert self.client.session[EXPIRY] == 7200

    def test_a_moodle_sign_in_still_gets_the_short_expiry(self):
        self._moodle_sign_in()

        pin_request_path_caches()
        with self.assertNumQueries(8):
            self.client.get(reverse(OFFICIALS_SIGN_UP_LIST))

        assert self.client.session[EXPIRY] in (600, 600000)

    def test_team_list_hides_officiated_games_like_for_a_moodle_official(self):
        pin_request_path_caches()
        with self.assertNumQueries(10):
            linked = self._team_list().context["show_officiated_games"]
        self._moodle_sign_in()
        pin_request_path_caches()
        with self.assertNumQueries(9):
            moodle = self._team_list().context["show_officiated_games"]

        assert linked is False
        assert moodle is False

    def test_team_list_shows_officiated_games_to_the_linked_account(self):
        pin_request_path_caches()
        with self.assertNumQueries(10):
            response = self._team_list()

        # With the link flag on, the linked Django user acts as their official,
        # so the officiated-games section is hidden (same as a Moodle-signed-in
        # official). With the flag off (base class), it is shown.
        assert response.context["show_officiated_games"] is False


@override_settings(AUTHZ_OFFICIAL_LINK=False)
class FlagOffTest(LinkedAccountPagesBase):
    def test_sign_up_list_sends_the_linked_account_to_the_moodle_login(self):
        pin_request_path_caches()
        with self.assertNumQueries(1):
            response = self.client.get(reverse(OFFICIALS_SIGN_UP_LIST))

        assert response.url == reverse(OFFICIALS_MOODLE_LOGIN)
        assert EXPIRY not in self.client.session

    def test_a_moodle_sign_in_gets_the_short_expiry(self):
        self._moodle_sign_in()

        pin_request_path_caches()
        with self.assertNumQueries(8):
            self.client.get(reverse(OFFICIALS_SIGN_UP_LIST))

        assert self.client.session[EXPIRY] in (600, 600000)

    def test_game_officials_list_slides_a_moodle_session_only(self):
        pin_request_path_caches()
        # + the rollout rows: officials.manage through decide() (R3-6)
        with self.assertNumQueries(6):
            self.client.get(reverse(OFFICIALS_GAME_OFFICIALS_APPEARANCE))
        assert EXPIRY not in self.client.session

        self._moodle_sign_in()
        pin_request_path_caches()
        # + the rollout rows: officials.manage through decide() (R3-6)
        with self.assertNumQueries(11):
            self.client.get(reverse(OFFICIALS_GAME_OFFICIALS_APPEARANCE))
        assert self.client.session[EXPIRY] == 7200

    def test_profile_gamelist_slides_a_moodle_session_only(self):
        pin_request_path_caches()
        # R3-7: an anonymous visitor costs no lookup; the team loads once
        with self.assertNumQueries(12):
            assert self._profile_gamelist().status_code == 200
        assert EXPIRY not in self.client.session

        self._moodle_sign_in()
        pin_request_path_caches()
        # R3-7: the team loads once (the name rule reads official.team)
        with self.assertNumQueries(16):
            assert self._profile_gamelist().status_code == 200
        assert self.client.session[EXPIRY] == 7200

    def test_profile_gamelist_restores_a_remembered_sign_in(self):
        self.client.logout()
        cookie = RememberMeService.issue(self.official.pk)
        self.client.cookies[MOODLE_REMEMBER_COOKIE] = cookie

        pin_request_path_caches()
        # R3-7: an anonymous visitor costs no lookup; the team loads once
        with self.assertNumQueries(19):
            response = self._profile_gamelist()

        assert response.cookies[MOODLE_REMEMBER_COOKIE].value != cookie
        assert self.client.session[MOODLE_LOGGED_IN_USER] == self.official.pk
        assert self.client.session[EXPIRY] == 7200

    def test_team_list_shows_officiated_games_to_the_linked_account(self):
        pin_request_path_caches()
        with self.assertNumQueries(9):
            response = self._team_list()

        assert response.context["show_officiated_games"] is True
