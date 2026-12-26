"""passcheck backend renders German by default and English from its catalog.

The de catalog carries the wording the UI shows today, so the German
assertions are the visible text; the English ones prove the en catalog is
filled and the gettext keys are wired through.
"""

import datetime

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import translation
from rest_framework.test import APIRequestFactory, force_authenticate

from access.tests.world import World
from passcheck.api.views import PasscheckRosterAPIView
from passcheck.menu import PasscheckMenu
from passcheck.service.eligibility_validation import (
    FinalsValidator,
    MaxGameDaysValidator,
    RelegationValidator,
    ValidationError,
)
from passcheck.service.passcheck_service import PasscheckException, PasscheckService

WORLD_DATE = datetime.date(2030, 5, 4)


def _eligibility_message(validator, player):
    with pytest.raises(ValidationError) as exception:
        validator.check(player)
    return str(exception.value)


class EligibilityMessageCatalogTest(SimpleTestCase):
    def test_max_gamedays_message(self):
        validator = MaxGameDaysValidator(1, 3)

        with translation.override("de"):
            assert _eligibility_message(validator, {"1": 3}) == (
                "Person hat das Maximum an erlaubten Spieltagen (3) erreicht."
            )
        with translation.override("en"):
            assert _eligibility_message(validator, {"1": 3}) == (
                "Person has reached the maximum number of permitted gamedays (3)."
            )

    def test_relegation_message(self):
        validator = RelegationValidator("Relegation Gameday", False)

        with translation.override("de"):
            assert _eligibility_message(validator, {}) == (
                "Person darf nicht an Relegation teilnehmen, weil sie in einer "
                "höheren Liga gemeldet ist."
            )
        with translation.override("en"):
            assert _eligibility_message(validator, {}) == (
                "Person may not take part in relegation because they are "
                "registered in a higher league."
            )

    def test_final_day_message(self):
        validator = FinalsValidator("Final8", 2, 1)

        with translation.override("de"):
            assert _eligibility_message(validator, {"1": 1}) == (
                "Person darf nicht am Finaltag teilnehmen, weil sie die "
                "Mindestanzahl an Spielen nicht erreicht hat."
            )
        with translation.override("en"):
            assert _eligibility_message(validator, {"1": 1}) == (
                "Person may not take part in finals day because they have not "
                "reached the minimum number of games."
            )

    def test_final_day_passes_with_the_minimum_games(self):
        assert FinalsValidator("Final8", 2, 1).check({"1": 2}) is True


@override_settings(DEBUG=True, DEBUG_DATE=WORLD_DATE)
class PasscheckServiceMessageCatalogTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        from gamedays.models import Team

        Team.objects.create(name="Idle", description="Idle", location="x")

    def test_team_not_playing_message(self):
        with translation.override("de"):
            with self.assertNumQueries(2):
                with pytest.raises(PasscheckException) as exception:
                    PasscheckService().get_passcheck_games(
                        "Idle", gameday_id=self.w.gd.pk
                    )
        assert str(exception.value) == (
            "Passcheck nicht erlaubt, da ihr als Team nicht am Spieltag spielt!"
        )

        with translation.override("en"):
            with self.assertNumQueries(2):
                with pytest.raises(PasscheckException) as exception:
                    PasscheckService().get_passcheck_games(
                        "Idle", gameday_id=self.w.gd.pk
                    )
        assert str(exception.value) == (
            "Passcheck not allowed because your team is not playing on this gameday!"
        )

    def test_no_games_today_message(self):
        with translation.override("de"):
            with self.assertNumQueries(2):
                with pytest.raises(PasscheckException) as exception:
                    PasscheckService().get_passcheck_games("Idle")
        assert str(exception.value) == (
            "Ihr spielt heute nicht, deswegen gibt es keine Spiele für den Passcheck."
        )

        with translation.override("en"):
            with self.assertNumQueries(2):
                with pytest.raises(PasscheckException) as exception:
                    PasscheckService().get_passcheck_games("Idle")
        assert str(exception.value) == (
            "You are not playing today, so there are no games for the passcheck."
        )


def _roster_request():
    request = APIRequestFactory().get("/")
    force_authenticate(request, user=get_user_model()(username="passcheck-i18n"))
    return request


@pytest.mark.django_db
def test_roster_missing_ids_validation_error_is_translated(django_assert_num_queries):
    with translation.override("de"):
        with django_assert_num_queries(1):
            response = PasscheckRosterAPIView.as_view()(_roster_request(), pk=1)
        assert response.status_code == 400
        assert [str(item) for item in response.data] == [
            "Team-ID und Spieltag-ID sind erforderlich!"
        ]

    with translation.override("en"):
        with django_assert_num_queries(1):
            response = PasscheckRosterAPIView.as_view()(_roster_request(), pk=1)
        assert response.status_code == 400
        assert [str(item) for item in response.data] == [
            "Team ID and gameday ID are required."
        ]


def test_menu_labels_are_translated(rf):
    request = rf.get("/")
    request.user = AnonymousUser()

    with translation.override("de"):
        names = [item.get("name") for item in PasscheckMenu().get_menu_items(request)]
    assert "Übersicht" in names
    assert "offene Spielerwechsel" in names

    with translation.override("en"):
        names = [item.get("name") for item in PasscheckMenu().get_menu_items(request)]
    assert "Overview" in names
    assert "Open player transfers" in names
