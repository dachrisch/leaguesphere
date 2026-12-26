"""gameday_service renders German by default and English from its catalog.

The de catalog repeats today's wording byte for byte; the en assertions prove
the same strings translate. Stored values (TeamLog event names, Gameinfo
status) stay German data and only their display label changes.
"""

from django.test import SimpleTestCase
from django.utils import translation

from gameevents.service.vocabulary import PAT1
from gamedays.models import Gameinfo
from gamedays.service.gameday_service import (
    EmptyDefenseStatisticTable,
    EmptyEventsTable,
    EmptyFinalTable,
    EmptyFinalTableMainRound,
    EmptyOffenseStatisticTable,
    EmptySplitScoreTable,
    EventsTableError,
    event_label,
)
from gamedays.service.schedule_rows import status_label


class TestGamedayServiceI18n(SimpleTestCase):
    def test_status_label_follows_the_active_language(self):
        with translation.override("de"):
            assert status_label(Gameinfo.STATUS_DRAFT) == "Entwurf"
            assert status_label(Gameinfo.STATUS_PUBLISHED) == "Geplant"
            assert status_label(Gameinfo.STATUS_IN_PROGRESS) == "Gestartet"
            assert status_label(Gameinfo.STATUS_COMPLETED) == "beendet"
            assert status_label("1. Halbzeit") == "1. Halbzeit"
            assert status_label("2. Halbzeit") == "2. Halbzeit"
        with translation.override("en"):
            assert status_label(Gameinfo.STATUS_DRAFT) == "Draft"
            assert status_label(Gameinfo.STATUS_PUBLISHED) == "Scheduled"
            assert status_label(Gameinfo.STATUS_IN_PROGRESS) == "In Progress"
            assert status_label(Gameinfo.STATUS_COMPLETED) == "Finished"
            assert status_label("1. Halbzeit") == "1st half"
            assert status_label("2. Halbzeit") == "2nd half"
        # A stored value the catalogs do not know is shown as it is.
        assert status_label("some_state") == "some_state"

    def test_event_label_follows_the_active_language(self):
        with translation.override("de"):
            assert event_label(PAT1) == "1-Extra-Punkt"
        with translation.override("en"):
            assert event_label(PAT1) == "1-point conversion"
        # An unknown stored event name is shown as it is.
        assert event_label("Unbekannt") == "Unbekannt"

    def test_empty_table_messages_follow_the_active_language(self):
        with translation.override("de"):
            assert (
                EmptyFinalTable().to_html()
                == "Abschlusstabelle wird berechnet, sobald alle Spiele beendet sind."
            )
            assert (
                EmptyFinalTableMainRound().to_html()
                == "Abschlusstabelle wird nicht berechnet, da es keine Playoffs gibt."
            )
            assert (
                EmptyOffenseStatisticTable().to_html()
                == "Offense-Statistiken sind nach dem 1. Spiel verfügbar."
            )
            assert (
                EmptyDefenseStatisticTable().to_html()
                == "Defense-Statistiken sind nach dem 1. Spiel verfügbar."
            )
            assert EmptySplitScoreTable.to_html() == "Leider gibt es keine Daten."
            assert EmptyEventsTable.to_html() == "Leider gibt es keine Daten."
        with translation.override("en"):
            assert (
                EmptyFinalTable().to_html()
                == "The final table is calculated once all games are finished."
            )
            assert (
                EmptyFinalTableMainRound().to_html()
                == "The final table is not calculated because there are no playoffs."
            )
            assert (
                EmptyOffenseStatisticTable().to_html()
                == "Offense statistics are available after the first game."
            )
            assert (
                EmptyDefenseStatisticTable().to_html()
                == "Defense statistics are available after the first game."
            )
            assert EmptySplitScoreTable.to_html() == "Unfortunately there is no data."
            assert EmptyEventsTable.to_html() == "Unfortunately there is no data."

    @staticmethod
    def _events_table_errors():
        return (
            EventsTableError(
                home_team="Home", away_team="Away", events_teams=[], game_id=1
            ),
            EventsTableError(
                home_team="Home", away_team="Away", events_teams=["Other"], game_id=1
            ),
            EventsTableError(
                home_team="Home",
                away_team="Away",
                events_teams=["Home", "Away"],
                game_id=1,
            ),
        )

    def test_events_table_error_message_follows_the_active_language(self):
        with translation.override("de"):
            unavailable, inconsistent, matching = self._events_table_errors()
            assert (
                unavailable.to_html()
                == "Ereignisdaten für dieses Spiel sind nicht verfügbar. "
                "Bitte kontaktiere den Support."
            )
            assert inconsistent.to_html() == (
                "Ereignisdaten für dieses Spiel sind inkonsistent. "
                "Erwartet: Home vs Away, Gefunden: Other. "
                "Bitte kontaktiere den Support."
            )
            assert matching.to_html() == (
                "Ereignisdaten für dieses Spiel sind inkonsistent. "
                "Erwartet: Home vs Away, Gefunden: Home, Away"
            )
        with translation.override("en"):
            unavailable, inconsistent, matching = self._events_table_errors()
            assert unavailable.to_html() == (
                "Event data for this game is unavailable. Please contact support."
            )
            assert inconsistent.to_html() == (
                "Event data for this game is inconsistent. Expected: Home vs Away, "
                "found: Other. Please contact support."
            )
            assert matching.to_html() == (
                "Event data for this game is inconsistent. Expected: Home vs Away, "
                "found: Home, Away"
            )
