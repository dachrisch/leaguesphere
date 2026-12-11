"""The crew picker of "Spiel starten" (RBAC R3-4, R38).

``game.score`` on the game to load it, ``officials.read_unmasked`` for the
names. Full requests run through the middleware, whose reads differ by
database, so they are exempt; the decision's budget is asserted in
``gamedays/tests/test_game_score.py``.
"""

from http import HTTPStatus

from access.service.rollout import set_rollout
from core.authz import ON
from gamedays.tests.test_game_score import ScoreBase


class TestCrewPicker(ScoreBase):
    """``officials/api``: ``game.score`` to load, ``officials.read_unmasked``
    for the names (R38)."""

    def url(self, game=None):
        query = f"?game={game.pk}" if game is not None else ""
        return f"/api/officials/team/{self.w.z.pk}/list{query}"

    def names(self, response):
        assert response.status_code == HTTPStatus.OK, response.content
        return [(row["first_name"], row["last_name"]) for row in response.json()]

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_off_any_signed_in_user_sees_the_names(self):
        assert self.names(self.as_user(self.plain).get(self.url(self.w.g1))) == [
            ("R", "Ef")
        ]

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_on_a_scorekeeper_sees_masked_names(self):
        self.scoring(ON)
        # the names follow their own area
        set_rollout(league="all", area="officials", mode=ON)
        masked = self.names(self.as_user(self.keeper_x).get(self.url(self.w.g1)))
        assert masked == [("R****", "E****")]
        assert self.names(self.as_user(self.tm_x).get(self.url(self.w.g1))) == [
            ("R", "Ef")
        ]

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_on_a_signed_up_referee_loads_the_picker(self):
        self.scoring(ON)
        self.w.signup(self.w.gd)
        response = self.as_referee().get(self.url(self.w.g1))
        assert self.names(response) == [("R", "Ef")]
        positions = self.as_referee().get(
            f"/api/officials/crew-positions/game/{self.w.g1.pk}"
        )
        assert positions.status_code == HTTPStatus.OK

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_on_another_team_is_refused_and_an_unknown_game_is_a_404(self):
        self.scoring(ON)
        response = self.as_user(self.tm_q).get(self.url(self.w.g1))
        assert response.status_code == HTTPStatus.FORBIDDEN
        positions = self.as_user(self.tm_q).get(
            f"/api/officials/crew-positions/game/{self.w.g1.pk}"
        )
        assert positions.status_code == HTTPStatus.FORBIDDEN
        missing = self.as_user(self.tm_x).get(
            f"/api/officials/team/{self.w.z.pk}/list?game=999999"
        )
        assert missing.status_code == HTTPStatus.NOT_FOUND

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_on_without_a_game_only_the_league_admin_loads_it(self):
        self.scoring(ON)
        # the team stands in for the game: game.score on a team is its league's
        # (Z plays in league B)
        assert self.names(self.as_user(self.la_b).get(self.url())) == [("R", "Ef")]
        assert self.as_user(self.la_a).get(self.url()).status_code == 403
        assert self.as_user(self.tm_z).get(self.url()).status_code == 403

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_the_searches_mask_too(self):
        self.scoring(ON)
        set_rollout(league="all", area="officials", mode=ON)
        client = self.as_user(self.keeper_x)
        listed = client.get(f"/api/officials/search/list?name=Ef&game={self.w.g1.pk}")
        assert self.names(listed) == [("R****", "E****")]
        from officials.models import Official

        Official.objects.create(first_name="Rolf", last_name="Efeu", team=self.w.z)
        by_name = client.get(
            f"/api/officials/search/exclude/team/{self.w.x.pk}/list"
            f"?name=Rolf%20Ef&game={self.w.g1.pk}"
        )
        assert self.names(by_name) == [("R****", "E****")]

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_malformed_game_is_a_400(self):
        response = self.as_user(self.tm_x).get(
            f"/api/officials/team/{self.w.z.pk}/list?game=abc"
        )
        assert response.status_code == HTTPStatus.BAD_REQUEST

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_without_game_and_team_the_legacy_answer_stands(self):
        self.scoring(ON)
        response = self.as_user(self.plain).get("/api/officials/search/list?name=Ef")
        assert self.names(response) == [("R", "Ef")]
