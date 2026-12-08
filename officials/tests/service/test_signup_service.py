from datetime import timedelta

import pytest
from django.utils import timezone
from django.test import TestCase

from gamedays.tests.setup_factories.db_setup import DBSetup
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
)
from officials.models import Official, OfficialGamedaySignup
from officials.service.signup_service import (
    MaxSignupError,
    SignupClosedError,
    OfficialSignupService,
    DuplicateSignupError,
)
from officials.tests.setup_factories.db_setup_officials import DbSetupOfficials


class TestOfficialSignupService(TestCase):
    def test_create_signup_allows_only_maximum_entries(self):
        gameday = DBSetup().create_empty_gameday()
        gameday.format = "1_1"
        gameday.save()
        team = DbSetupOfficials().create_officials_and_team()
        DbSetupOfficials().create_multiple_officials(5, team)
        all_officials = Official.objects.all()
        for i in range(6):
            OfficialGamedaySignup.objects.create(
                gameday=gameday, official=all_officials[i]
            )
        with self.assertNumQueries(3), pytest.raises(MaxSignupError):
            OfficialSignupService.create_signup(
                gameday_id=gameday.pk, official_id=all_officials[6].pk
            )

    def test_create_signup_does_not_allow_duplicates(self):
        gameday = DBSetup().create_empty_gameday()
        LeagueSeasonConfigFactory(league=gameday.league, season=gameday.season)
        DbSetupOfficials().create_officials_and_team()
        official = Official.objects.first()
        OfficialGamedaySignup.objects.create(gameday=gameday, official=official)
        with self.assertNumQueries(3), pytest.raises(DuplicateSignupError):
            OfficialSignupService.create_signup(
                gameday_id=gameday.pk, official_id=official.pk
            )

    def test_successfully_signed_up(self):
        gameday = DBSetup().create_empty_gameday()
        LeagueSeasonConfigFactory(league=gameday.league, season=gameday.season)
        DbSetupOfficials().create_officials_and_team()
        official = Official.objects.first()
        with self.assertNumQueries(3):
            OfficialSignupService.create_signup(
                gameday_id=gameday.pk, official_id=official.pk
            )
        signup = OfficialGamedaySignup.objects.first()
        assert signup.gameday == gameday
        assert signup.official == official

    def test_past_gameday_is_refused_and_no_row_written(self):
        gameday = DBSetup().create_empty_gameday()
        gameday.date = timezone.localdate() - timedelta(days=1)
        gameday.save()
        LeagueSeasonConfigFactory(league=gameday.league, season=gameday.season)
        DbSetupOfficials().create_officials_and_team()
        official = Official.objects.first()
        with self.assertNumQueries(1), pytest.raises(SignupClosedError):
            OfficialSignupService.create_signup(
                gameday_id=gameday.pk, official_id=official.pk
            )
        assert OfficialGamedaySignup.objects.count() == 0

    def test_todays_gameday_is_allowed(self):
        gameday = DBSetup().create_empty_gameday()
        gameday.date = timezone.localdate()
        gameday.save()
        LeagueSeasonConfigFactory(league=gameday.league, season=gameday.season)
        DbSetupOfficials().create_officials_and_team()
        official = Official.objects.first()
        with self.assertNumQueries(3):
            OfficialSignupService.create_signup(
                gameday_id=gameday.pk, official_id=official.pk
            )
        assert OfficialGamedaySignup.objects.count() == 1

    def test_future_gameday_is_allowed(self):
        gameday = DBSetup().create_empty_gameday()
        gameday.date = timezone.localdate() + timedelta(days=7)
        gameday.save()
        LeagueSeasonConfigFactory(league=gameday.league, season=gameday.season)
        DbSetupOfficials().create_officials_and_team()
        official = Official.objects.first()
        with self.assertNumQueries(3):
            OfficialSignupService.create_signup(
                gameday_id=gameday.pk, official_id=official.pk
            )
        assert OfficialGamedaySignup.objects.count() == 1

    def test_unknown_gameday_raises_does_not_exist(self):
        from gamedays.models import Gameday

        with self.assertNumQueries(1), pytest.raises(Gameday.DoesNotExist):
            OfficialSignupService.create_signup(gameday_id=999999, official_id=1)
