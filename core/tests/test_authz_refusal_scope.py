"""``core.authz.views.refusal_scope``: the scope to ask for after a refusal."""

from types import SimpleNamespace

from django.test import SimpleTestCase

from core.authz.views import refusal_scope


class _Obj:
    def __init__(self, pk=5, label="", **attrs):
        self.pk = pk
        self._meta = SimpleNamespace(label=label)
        for key, value in attrs.items():
            setattr(self, key, value)


class TestRefusalScope(SimpleTestCase):
    def test_club_is_its_own_scope(self):
        assert refusal_scope(_Obj(5, "gamedays.Club")) == "club:5"

    def test_team_is_its_own_scope(self):
        assert refusal_scope(_Obj(5, "gamedays.Team")) == "team:5"

    def test_league_is_its_own_scope(self):
        assert refusal_scope(_Obj(5, "gamedays.League")) == "league:5"

    def test_an_object_with_a_league_uses_that_league(self):
        assert refusal_scope(_Obj(5, "gamedays.Gameday", league_id=7)) == "league:7"

    def test_a_game_falls_back_to_its_gamedays_league(self):
        gameday = SimpleNamespace(league_id=8)
        obj = _Obj(5, "gamedays.Gameinfo", gameday=gameday)
        assert refusal_scope(obj) == "league:8"

    def test_an_object_without_a_league_has_no_scope(self):
        assert refusal_scope(_Obj(5, "gamedays.Gameinfo")) is None

    def test_none_falls_back_to_the_given_league(self):
        league = SimpleNamespace(pk=9)
        assert refusal_scope(None, league=league) == "league:9"
        assert refusal_scope(None, league=9) == "league:9"
        assert refusal_scope(None) is None
