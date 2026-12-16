"""The roster port: registration contract and fail-loud behaviour."""

from django.test import SimpleTestCase

from core import roster_port
from core.roster_port import ClubReaderNotRegistered, RosterPortNotRegistered


class FakeReader:
    def __init__(self):
        self.calls = []

    def roster_for_gameday(
        self, team_id, gameday_id, count_league_ids=(), on_date=None
    ):
        self.calls.append(
            ("roster_for_gameday", team_id, gameday_id, count_league_ids, on_date)
        )
        return [{"id": 7}]

    def player_gamedays(self, player_id):
        self.calls.append(("player_gamedays", player_id))
        return {"player": {"id": player_id}}

    def set_gameday_selection(self, team_ids, gameday_id, selections, actor=None):
        self.calls.append(
            ("set_gameday_selection", team_ids, gameday_id, selections, actor)
        )


class TestRosterPort(SimpleTestCase):
    def setUp(self):
        # The app registry registers the real reader at startup; put it back
        # after each test so the rest of the worker keeps a wired port.
        self.saved_reader = roster_port._reader
        roster_port.unregister_roster_reader()

    def tearDown(self):
        roster_port.unregister_roster_reader()
        if self.saved_reader is not None:
            roster_port.register_roster_reader(self.saved_reader)

    def test_an_unwired_port_fails_loudly(self):
        assert roster_port.reader_registered() is False
        with self.assertRaises(RosterPortNotRegistered):
            roster_port.roster_for_gameday(1, 2)
        with self.assertRaises(RosterPortNotRegistered):
            roster_port.player_gamedays(3)
        with self.assertRaises(RosterPortNotRegistered):
            roster_port.set_gameday_selection([1], 2, [])

    def test_the_registered_reader_answers(self):
        reader = FakeReader()
        roster_port.register_roster_reader(reader)
        assert roster_port.reader_registered() is True
        assert roster_port.roster_for_gameday(4, 5) == [{"id": 7}]
        assert reader.calls == [("roster_for_gameday", 4, 5, (), None)]

    def test_the_count_leagues_are_normalised_to_a_tuple(self):
        reader = FakeReader()
        roster_port.register_roster_reader(reader)
        roster_port.roster_for_gameday(4, 5, count_league_ids=[11, 12])
        assert reader.calls == [("roster_for_gameday", 4, 5, (11, 12), None)]

    def test_a_write_reaches_the_reader_as_a_list(self):
        reader = FakeReader()
        roster_port.register_roster_reader(reader)
        roster_port.set_gameday_selection([4], 5, ({"id": 1},), actor="actor")
        assert reader.calls == [
            ("set_gameday_selection", (4,), 5, [{"id": 1}], "actor")
        ]

    def test_the_last_registration_wins(self):
        first, second = FakeReader(), FakeReader()
        roster_port.register_roster_reader(first)
        roster_port.register_roster_reader(second)
        roster_port.player_gamedays(9)
        assert first.calls == []
        assert second.calls == [("player_gamedays", 9)]


class FakeClubReader:
    def __init__(self):
        self.calls = []

    def club_groups(self, team_ids):
        self.calls.append(("club_groups", team_ids))
        return {team_id: 1 for team_id in team_ids}

    def upward_pairs(self, from_league_ids, to_league_ids):
        self.calls.append(("upward_pairs", from_league_ids, to_league_ids))
        return {(1, 2)}


class TestClubReaderPort(SimpleTestCase):
    def setUp(self):
        # passcheck registers the real club reader at startup; restore it so
        # the rest of the worker keeps a wired port.
        self.saved_reader = roster_port._club_reader
        roster_port.unregister_club_reader()

    def tearDown(self):
        roster_port.unregister_club_reader()
        if self.saved_reader is not None:
            roster_port.register_club_reader(self.saved_reader)

    def test_an_unwired_club_reader_fails_loudly(self):
        assert roster_port.club_reader_registered() is False
        with self.assertRaises(ClubReaderNotRegistered):
            roster_port.club_groups([1])
        with self.assertRaises(ClubReaderNotRegistered):
            roster_port.upward_pairs([1], [2])

    def test_the_registered_club_reader_answers(self):
        reader = FakeClubReader()
        roster_port.register_club_reader(reader)
        assert roster_port.club_reader_registered() is True
        assert roster_port.club_groups([3, 4]) == {3: 1, 4: 1}
        assert roster_port.upward_pairs([5], [6]) == {(1, 2)}
        assert reader.calls == [
            ("club_groups", (3, 4)),
            ("upward_pairs", (5,), (6,)),
        ]

    def test_the_last_club_registration_wins(self):
        first, second = FakeClubReader(), FakeClubReader()
        roster_port.register_club_reader(first)
        roster_port.register_club_reader(second)
        roster_port.club_groups([9])
        assert first.calls == []
        assert second.calls == [("club_groups", (9,))]
