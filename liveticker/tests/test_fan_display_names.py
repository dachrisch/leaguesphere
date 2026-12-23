"""Fan-facing display hierarchy in the liveticker, calendar and share card (#3267)."""

import datetime as dt

from django.test import SimpleTestCase, TestCase
from django.utils.translation import override

from gamedays.models import Gameday, TeamCategory
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    GamedayFactory,
    GameresultFactory,
    GameinfoFactory,
    LeagueFactory,
    TeamFactory,
)
from liveticker.service.calendar import calendar_games
from liveticker.service.liveticker_service import LivetickerService
from liveticker.service.result_card import card_from_game, result_card_state


class LiveDisplayHierarchyTest(TestCase):
    def setUp(self):
        self.league = LeagueFactory(name="Display Liga")
        self.gameday = GamedayFactory(league=self.league)
        self.game = GameinfoFactory(gameday=self.gameday, status="1. Halbzeit")
        self.club = ClubFactory(name="SV BVB 49 e.V.", display_name="Lichtenberg Lions")
        self.home = TeamFactory(
            name="LL",
            description="SV BVB 49 e.V. Herren",
            club=self.club,
            category=TeamCategory.ADULTS,
        )
        self.away = TeamFactory(
            name="NR",
            description="Nürnberg Renegades e.V. Herren",
            club=ClubFactory(
                name="Nürnberg Renegades e.V.", display_name="Nürnberg Renegades"
            ),
            category=TeamCategory.ADULTS,
            display_name="Nürnberg Renegades",
        )
        GameresultFactory(gameinfo=self.game, team=self.home, isHome=True, fh=7, sh=0)
        GameresultFactory(gameinfo=self.game, team=self.away, isHome=False, fh=0, sh=0)

    # query-assertion-exempt: display contract; the ticker's flat query budget is covered in the service tests
    def test_liveticker_payload_carries_the_resolved_fan_display_name(self):
        payload = LivetickerService([], [], [self.gameday.pk]).get_liveticker_as_json()
        entry = next(item for item in payload if item["gameId"] == self.game.pk)

        with override("de"):
            payload = LivetickerService(
                [], [], [self.gameday.pk]
            ).get_liveticker_as_json()
            entry = next(item for item in payload if item["gameId"] == self.game.pk)
            assert entry["home"]["display_name"] == "Lichtenberg Lions Erwachsene"
            assert entry["away"]["display_name"] == "Nürnberg Renegades"

    # query-assertion-exempt: display contract; the ticker's flat query budget is covered in the service tests
    def test_duplicate_brands_in_one_game_get_the_category_badge(self):
        second = TeamFactory(
            name="LL U13",
            description="SV BVB 49 e.V. U13",
            club=self.club,
            category=TeamCategory.YOUTH_U13,
        )
        self.home.category = TeamCategory.ADULTS
        self.home.save()
        GameresultFactory(gameinfo=self.game, team=second, isHome=False, fh=0, sh=0)
        # replace the away result team with the second club team
        from gamedays.models import Gameresult

        Gameresult.objects.filter(gameinfo=self.game, isHome=False).update(team=second)

        with override("de"):
            payload = LivetickerService(
                [], [], [self.gameday.pk]
            ).get_liveticker_as_json()
            entry = next(item for item in payload if item["gameId"] == self.game.pk)
            assert entry["home"]["display_name"] == "Lichtenberg Lions Erwachsene"
            assert entry["away"]["display_name"] == "Lichtenberg Lions U13"

    # query-assertion-exempt: calendar display contract, not a query budget
    def test_calendar_games_use_the_resolved_display_names(self):
        events = calendar_games(self.gameday.gameinfo_set.filter(pk=self.game.pk))

        with override("de"):
            events = calendar_games(self.gameday.gameinfo_set.filter(pk=self.game.pk))
            assert len(events) == 1
            assert events[0].home == "Lichtenberg Lions Erwachsene"
            assert events[0].away == "Nürnberg Renegades"

    # query-assertion-exempt: result card display contract, not a query budget
    def test_result_card_uses_the_resolved_display_names_and_busts_on_brand_edit(self):
        state = result_card_state(self.game.pk, None)
        card = card_from_game(state.game)
        assert card.home == "Lichtenberg Lions Erwachsene"
        assert card.away == "Nürnberg Renegades"

        self.club.display_name = "Neue Löwen"
        self.club.save()
        new_state = result_card_state(self.game.pk, None)
        assert new_state.etag != state.etag

    # query-assertion-exempt: result card display contract, not a query budget
    def test_result_card_sg_team_keeps_its_own_name(self):
        sg_club_a = ClubFactory(name="Member A", display_name="Brand A")
        sg_club_b = ClubFactory(name="Member B", display_name="Brand B")
        sg = TeamFactory(
            name="SG",
            description="SG Löwen",
            is_sg=True,
            category=TeamCategory.ADULTS,
        )
        sg.sg_clubs.add(sg_club_a, sg_club_b)
        from gamedays.models import Gameresult

        Gameresult.objects.filter(gameinfo=self.game, isHome=True).update(team=sg)
        state = result_card_state(self.game.pk, None)
        card = card_from_game(state.game)
        assert card.home == "SG Löwen"


class LiveFanDisplayMissingSideTest(SimpleTestCase):
    def test_missing_team_ids_are_skipped_and_fall_back_to_existing_names(self):
        from liveticker.api.serializers import LivetickerSerializer
        from liveticker.service.liveticker_service import LivetickerService

        service = object.__new__(LivetickerService)
        home_only = {
            LivetickerSerializer.ID_HOME: 1,
            LivetickerSerializer.FULL_NAME_HOME: "Home Team",
            LivetickerSerializer.NAME_HOME: "Home",
        }
        away_only = {
            LivetickerSerializer.ID_AWAY: 2,
            LivetickerSerializer.FULL_NAME_AWAY: "Away Team",
            LivetickerSerializer.NAME_AWAY: "Away",
        }

        assert service._fan_team({}, "home") is None
        assert service._fan_team({}, "away") is None

        service._apply_fan_display_names([home_only, away_only])

        assert home_only[LivetickerSerializer.FAN_NAME_HOME] == "Home Team"
        assert home_only[LivetickerSerializer.FAN_NAME_AWAY] is None
        assert away_only[LivetickerSerializer.FAN_NAME_HOME] is None
        assert away_only[LivetickerSerializer.FAN_NAME_AWAY] == "Away Team"
