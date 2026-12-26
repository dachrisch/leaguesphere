import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient
from gamedays.models import (
    Gameday,
    Gameinfo,
    Gameresult,
    GamedayDesignerState,
    Season,
    League,
)


def _game(
    node_id,
    parent_id,
    standing,
    home_team=None,
    away_team=None,
    home_dynamic=None,
    away_dynamic=None,
    official=None,
):
    return {
        "id": node_id,
        "type": "game",
        "parentId": parent_id,
        "data": {
            "type": "game",
            "stage": "",
            "standing": standing,
            "startTime": "10:00",
            "homeTeamId": home_team,
            "awayTeamId": away_team,
            "homeTeamDynamic": home_dynamic,
            "awayTeamDynamic": away_dynamic,
            "official": official,
        },
        "position": {"x": 0, "y": 0},
    }


def _field_and_final_nodes(game):
    return [
        {
            "id": "field-1",
            "type": "field",
            "parentId": None,
            "data": {"type": "field", "name": "Field 1", "order": 0},
            "position": {"x": 0, "y": 0},
        },
        {
            "id": "stage-1",
            "type": "stage",
            "parentId": "field-1",
            "data": {"type": "stage", "name": "Final", "category": "final"},
            "position": {"x": 0, "y": 0},
        },
        game,
    ]


def _make_dynamic_canvas(home_dynamic, away_dynamic):
    """Canvas with one playoff game whose teams come from dynamic refs.

    Adds the producer games/stages each reference points at so the canvas is
    valid under the #2038 progression guard, while still exercising the
    dynamic-label formatting this fixture exists to verify."""
    nodes = _field_and_final_nodes(
        _game(
            "game-1",
            "stage-1",
            "FIN",
            home_dynamic=home_dynamic,
            away_dynamic=away_dynamic,
        )
    )
    added_stages = set()

    def ensure_stage(stage_name):
        stage_id = f"stage-src-{stage_name}"
        if stage_name and stage_name not in added_stages:
            added_stages.add(stage_name)
            nodes.append(
                {
                    "id": stage_id,
                    "type": "stage",
                    "parentId": "field-1",
                    "data": {
                        "type": "stage",
                        "name": stage_name,
                        "category": "preliminary",
                    },
                    "position": {"x": 0, "y": 0},
                }
            )
        return stage_id

    for ref in (home_dynamic, away_dynamic):
        if not ref:
            continue
        ref_type = ref.get("type")
        if ref_type in ("winner", "loser"):
            name = ref.get("matchName")
            if name and not any(
                n.get("data", {}).get("standing") == name for n in nodes
            ):
                nodes.append(
                    _game(
                        f"src-{name}",
                        ensure_stage("Vorrunde"),
                        name,
                        home_team="t1",
                        away_team="t2",
                    )
                )
        elif ref_type in ("rank", "groupRank"):
            stage_id = ensure_stage(ref.get("stageName") or "Stufe")
            # A ranking stage needs at least one game for a rank to resolve.
            if not any(
                n.get("type") == "game" and n.get("parentId") == stage_id for n in nodes
            ):
                nodes.append(
                    _game(
                        f"src-rank-{stage_id}",
                        stage_id,
                        f"Quelle {stage_id}",
                        home_team="t1",
                        away_team="t2",
                    )
                )

    return {
        "globalTeams": [
            {"id": "t1", "label": "Alpha", "groupId": None, "order": 0},
            {"id": "t2", "label": "Beta", "groupId": None, "order": 1},
        ],
        "globalTeamGroups": [],
        "nodes": nodes,
        "edges": [],
    }


def _dangling_canvas():
    """Canvas whose playoff game references winners no game produces (#2038)."""
    return {
        "globalTeams": [],
        "globalTeamGroups": [],
        "nodes": _field_and_final_nodes(
            _game(
                "game-1",
                "stage-1",
                "FIN",
                home_dynamic={"type": "winner", "matchName": "SF1"},
                away_dynamic={"type": "winner", "matchName": "SF2"},
            )
        ),
        "edges": [],
    }


DYNAMIC_REF_CASES = [
    (
        {"type": "winner", "matchName": "SF1"},
        {"type": "loser", "matchName": "SF1"},
        "Gewinner SF1",
        "Verlierer SF1",
    ),
    (
        {"type": "standing", "place": 1, "groupName": "Gruppe A"},
        {"type": "standing", "place": 2, "groupName": "Gruppe A"},
        "P1 Gruppe A",
        "P2 Gruppe A",
    ),
    (
        {"type": "rank", "place": 1, "stageName": "Vorrunde", "stageId": ""},
        {"type": "rank", "place": 2, "stageName": "Vorrunde", "stageId": ""},
        "Platz 1 Vorrunde",
        "Platz 2 Vorrunde",
    ),
    (
        {
            "type": "groupRank",
            "place": 1,
            "groupName": "Pool B",
            "stageName": "Quali",
            "stageId": "",
        },
        {
            "type": "groupRank",
            "place": 2,
            "groupName": "Pool B",
            "stageName": "Quali",
            "stageId": "",
        },
        "Platz 1 in Pool B von Quali",
        "Platz 2 in Pool B von Quali",
    ),
    (
        {"type": "groupTeam", "group": 0, "team": 0},
        {"type": "groupTeam", "group": 0, "team": 1},
        "0_0",
        "0_1",
    ),
]

MINIMAL_CANVAS_STATE = {
    "globalTeams": [
        {"id": "t1", "label": "Team Alpha", "groupId": None, "order": 0},
        {"id": "t2", "label": "Team Beta", "groupId": None, "order": 1},
        {"id": "t3", "label": "Officials FC", "groupId": None, "order": 2},
    ],
    "globalTeamGroups": [],
    "nodes": [
        # Field container — order is 0-based (first field = 0)
        {
            "id": "field-1",
            "type": "field",
            "parentId": None,
            "data": {"type": "field", "name": "Field 1", "order": 0},
            "position": {"x": 0, "y": 0},
        },
        # Stage container
        {
            "id": "stage-1",
            "type": "stage",
            "parentId": "field-1",
            "data": {"type": "stage", "name": "Vorrunde", "category": "preliminary"},
            "position": {"x": 0, "y": 0},
        },
        # Game node
        {
            "id": "game-1",
            "type": "game",
            "parentId": "stage-1",
            "data": {
                "type": "game",
                "stage": "Vorrunde",
                "standing": "Gruppe 1",
                "startTime": "10:00",
                "homeTeamId": "t1",
                "awayTeamId": "t2",
                "homeTeamDynamic": None,
                "awayTeamDynamic": None,
                "official": {"type": "static", "name": "t3"},
            },
            "position": {"x": 0, "y": 0},
        },
    ],
    "edges": [],
}

PROGRESSION_CANVAS_STATE = {
    "globalTeams": [
        {"id": "t1", "label": "Team Alpha", "groupId": None, "order": 0},
        {"id": "t2", "label": "Team Beta", "groupId": None, "order": 1},
    ],
    "globalTeamGroups": [],
    "nodes": [
        {
            "id": "field-1",
            "type": "field",
            "parentId": None,
            "data": {"type": "field", "name": "Field 1", "order": 0},
            "position": {"x": 0, "y": 0},
        },
        {
            "id": "stage-1",
            "type": "stage",
            "parentId": "field-1",
            "data": {"type": "stage", "name": "Vorrunde", "category": "preliminary"},
            "position": {"x": 0, "y": 0},
        },
        # Preliminary game – has real teams
        {
            "id": "game-prelim",
            "type": "game",
            "parentId": "stage-1",
            "data": {
                "type": "game",
                "stage": "Vorrunde",
                "standing": "Game A1",
                "startTime": "10:00",
                "homeTeamId": "t1",
                "awayTeamId": "t2",
                "homeTeamDynamic": None,
                "awayTeamDynamic": None,
                "official": None,
            },
            "position": {"x": 0, "y": 0},
        },
        {
            "id": "stage-2",
            "type": "stage",
            "parentId": "field-1",
            "data": {"type": "stage", "name": "Finale", "category": "final"},
            "position": {"x": 0, "y": 0},
        },
        # Playoff game – teams resolved dynamically after prelim completes
        {
            "id": "game-sf1",
            "type": "game",
            "parentId": "stage-2",
            "data": {
                "type": "game",
                "stage": "Finale",
                "standing": "SF1",
                "startTime": "12:00",
                "homeTeamId": None,
                "awayTeamId": None,
                "homeTeamDynamic": {"type": "winner", "matchName": "Game A1"},
                "awayTeamDynamic": {"type": "loser", "matchName": "Game A1"},
                "official": None,
            },
            "position": {"x": 0, "y": 0},
        },
    ],
    "edges": [],
}


@pytest.mark.django_db
class TestPublishCreatesGameinfos:
    def setup_method(self):
        self.user = User.objects.create_superuser("pub_test", password="pw")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        season = Season.objects.create(name="2026")
        league = League.objects.create(name="Test League")
        self.gameday = Gameday.objects.create(
            name="Test Day",
            season=season,
            league=league,
            date="2026-03-15",
            start="10:00",
            status=Gameday.STATUS_DRAFT,
            author=self.user,
        )

    def _publish(self):
        return self.client.post(f"/api/gamedays/{self.gameday.id}/publish/")

    # query-assertion-exempt: pre-existing test; file touched only for translated wording
    def test_publish_without_designer_state_creates_no_gameinfos(self):
        response = self._publish()
        assert response.status_code == 200
        assert Gameinfo.objects.filter(gameday=self.gameday).count() == 0

    # query-assertion-exempt: pre-existing test; file touched only for translated wording
    def test_republish_blocked_when_results_already_entered(self):
        """Re-publishing a gameday that already has entered scores must be refused
        and must NOT delete the existing games/results.

        Regression guard: gd874 lost all entered results because unlock + re-publish
        ran CanvasPublishService, which deletes every Gameinfo (CASCADE to Gameresult).
        """
        GamedayDesignerState.objects.create(
            gameday=self.gameday, state_data=MINIMAL_CANVAS_STATE
        )
        # First publish → 1 Gameinfo + 2 Gameresults (no scores yet)
        assert self._publish().status_code == 200
        gi = Gameinfo.objects.get(gameday=self.gameday)

        # A score gets entered for the played game
        home = Gameresult.objects.get(gameinfo=gi, isHome=True)
        home.fh, home.sh = 3, 4
        home.save()

        # The unlock endpoint now refuses this while results exist (see
        # TestUnlockGuard); force DRAFT directly so this test isolates the publish
        # guard as an independent second line of defence.
        Gameday.objects.filter(id=self.gameday.id).update(status=Gameday.STATUS_DRAFT)

        # Re-publish must still be refused because entered results would be destroyed
        resp = self._publish()
        assert resp.status_code == 409

        # Existing game and its entered score must be untouched
        assert Gameinfo.objects.filter(gameday=self.gameday).count() == 1
        home.refresh_from_db()
        assert (home.fh, home.sh) == (3, 4)

    # query-assertion-exempt: pre-existing test; file touched only for translated wording
    def test_publish_with_canvas_state_creates_gameinfos(self):
        GamedayDesignerState.objects.create(
            gameday=self.gameday, state_data=MINIMAL_CANVAS_STATE
        )
        response = self._publish()
        assert response.status_code == 200
        assert Gameinfo.objects.filter(gameday=self.gameday).count() == 1

    # query-assertion-exempt: pre-existing test; file touched only for translated wording
    def test_publish_blocked_when_progression_is_invalid(self):
        """#2038: a canvas whose winner/loser references nothing must not
        publish, must not materialize games, and must keep the gameday a draft."""
        GamedayDesignerState.objects.create(
            gameday=self.gameday, state_data=_dangling_canvas()
        )
        response = self._publish()
        assert response.status_code == 400
        assert "turnierverlauf" in response.data["detail"].lower()
        assert {issue["code"] for issue in response.data["issues"]} == {
            "dangling_reference"
        }
        self.gameday.refresh_from_db()
        assert self.gameday.status == Gameday.STATUS_DRAFT
        assert Gameinfo.objects.filter(gameday=self.gameday).count() == 0

    # query-assertion-exempt: pre-existing test; file touched only for translated wording
    def test_publish_sets_gameinfo_fields_from_canvas(self):
        GamedayDesignerState.objects.create(
            gameday=self.gameday, state_data=MINIMAL_CANVAS_STATE
        )
        self._publish()
        gi = Gameinfo.objects.get(gameday=self.gameday)
        assert str(gi.scheduled) == "10:00:00"
        assert gi.field == 1  # order=0 → field=1 (1-based)
        assert gi.stage == "Vorrunde"
        assert gi.standing == "Gruppe 1"

    # query-assertion-exempt: pre-existing test; file touched only for translated wording
    def test_publish_creates_gameresults_for_home_and_away(self):
        GamedayDesignerState.objects.create(
            gameday=self.gameday, state_data=MINIMAL_CANVAS_STATE
        )
        self._publish()
        gi = Gameinfo.objects.get(gameday=self.gameday)
        results = Gameresult.objects.filter(gameinfo=gi).order_by("isHome")
        assert results.count() == 2
        away = results.get(isHome=False)
        home = results.get(isHome=True)
        assert home.team.name == "Team Alpha"
        assert away.team.name == "Team Beta"

    # query-assertion-exempt: pre-existing test; file touched only for translated wording
    def test_publish_official_resolved_from_global_team_label(self):
        GamedayDesignerState.objects.create(
            gameday=self.gameday, state_data=MINIMAL_CANVAS_STATE
        )
        self._publish()
        gi = Gameinfo.objects.get(gameday=self.gameday)
        assert gi.officials.name == "Officials FC"  # NOT the "t3" UUID

    @pytest.mark.parametrize(
        "official_ref,expected_name",
        [
            ({"type": "winner", "matchName": "VF 2"}, "Gewinner VF 2"),
            ({"type": "loser", "matchName": "VF 2"}, "Verlierer VF 2"),
            (
                {"type": "rank", "place": 1, "stageName": "Vorrunde", "stageId": ""},
                "Platz 1 Vorrunde",
            ),
            (
                {
                    "type": "groupRank",
                    "place": 3,
                    "groupName": "Pool B",
                    "stageName": "Quali",
                    "stageId": "",
                },
                "Platz 3 in Pool B von Quali",
            ),
        ],
    )
    # query-assertion-exempt: pre-existing test; file touched only for translated wording
    def test_publish_dynamic_official_resolved_to_readable_label(
        self, official_ref, expected_name
    ):
        """
        Guards against cryptic official labels ("winner:game-<uuid>"). A ref's
        official that references the winner/loser/rank of another game must
        publish with a readable name just like home/away dynamics do.
        """
        import copy

        state = copy.deepcopy(MINIMAL_CANVAS_STATE)
        state["nodes"][-1]["data"]["official"] = official_ref
        if official_ref["type"] in ("winner", "loser"):
            # Add the producing game the official reference points at so the
            # canvas passes the #2038 progression guard.
            state["nodes"].append(
                _game(
                    "src-official",
                    "stage-1",
                    official_ref["matchName"],
                    home_team="t1",
                    away_team="t2",
                )
            )
        GamedayDesignerState.objects.create(gameday=self.gameday, state_data=state)
        response = self._publish()
        assert response.status_code == 200
        gi = Gameinfo.objects.get(gameday=self.gameday, designer_node_id="game-1")
        assert gi.officials.name == expected_name

    # query-assertion-exempt: pre-existing test; file touched only for translated wording
    def test_republish_after_unlock_replaces_gameinfos(self):
        """
        Full unlock → edit → re-publish cycle:
        1. Publish with canvas state A (standing "Gruppe 1")
        2. Unlock via PATCH status → DRAFT
        3. Update canvas state to standing "Gruppe 2"
        4. Publish again → old Gameinfo deleted, new one created with updated standing
        """
        import copy

        GamedayDesignerState.objects.create(
            gameday=self.gameday, state_data=MINIMAL_CANVAS_STATE
        )

        # First publish
        resp = self._publish()
        assert resp.status_code == 200
        assert Gameinfo.objects.filter(gameday=self.gameday).count() == 1
        assert Gameinfo.objects.get(gameday=self.gameday).standing == "Gruppe 1"

        # Unlock via PATCH (mirrors gamedayApi.patchGameday call in the frontend)
        unlock_resp = self.client.patch(
            f"/api/gamedays/{self.gameday.id}/",
            {"status": "DRAFT"},
            format="json",
        )
        assert unlock_resp.status_code == 200
        self.gameday.refresh_from_db()
        assert self.gameday.status == Gameday.STATUS_DRAFT

        # Edit the canvas: change standing to "Gruppe 2"
        updated_state = copy.deepcopy(MINIMAL_CANVAS_STATE)
        updated_state["nodes"][-1]["data"]["standing"] = "Gruppe 2"
        state = GamedayDesignerState.objects.get(gameday=self.gameday)
        state.state_data = updated_state
        state.save()

        # Second publish
        resp2 = self._publish()
        assert resp2.status_code == 200
        assert Gameinfo.objects.filter(gameday=self.gameday).count() == 1
        gi = Gameinfo.objects.get(gameday=self.gameday)
        assert gi.standing == "Gruppe 2"

    # query-assertion-exempt: pre-existing test; file touched only for translated wording
    def test_publish_playoff_game_has_placeholder_teams(self):
        GamedayDesignerState.objects.create(
            gameday=self.gameday, state_data=PROGRESSION_CANVAS_STATE
        )
        self._publish()
        sf1 = Gameinfo.objects.get(gameday=self.gameday, standing="SF1")
        home = Gameresult.objects.get(gameinfo=sf1, isHome=True)
        away = Gameresult.objects.get(gameinfo=sf1, isHome=False)
        assert home.team.name == "Gewinner Game A1"
        assert away.team.name == "Verlierer Game A1"

    # query-assertion-exempt: pre-existing test; file touched only for translated wording
    def test_progression_resolves_team_via_finalize_endpoint(self):
        """Progression fires through the post_save signal, not just GameResultUpdateAPIView.
        The scorecard uses PUT /api/game/<pk>/finalize to complete a game."""
        GamedayDesignerState.objects.create(
            gameday=self.gameday, state_data=PROGRESSION_CANVAS_STATE
        )
        self._publish()

        prelim = Gameinfo.objects.get(gameday=self.gameday, standing="Game A1")
        # Set scores directly (simulating in-game scoring)
        Gameresult.objects.filter(gameinfo=prelim, isHome=True).update(fh=3, sh=4)
        Gameresult.objects.filter(gameinfo=prelim, isHome=False).update(fh=0, sh=0)

        # Finalize via the scorecard endpoint — this triggers the post_save signal
        # Walk the valid status sequence first (start -> halftime -> finalize).
        self.client.put(
            f"/api/game/{prelim.id}/setup",
            {"ctResult": "won", "direction": "arrow_forward", "fhPossession": "HOME"},
            format="json",
        )
        self.client.put(f"/api/game/{prelim.id}/halftime", {}, format="json")
        resp = self.client.put(
            f"/api/game/{prelim.id}/finalize",
            {},
            format="json",
        )
        assert resp.status_code == 200

        sf1 = Gameinfo.objects.get(gameday=self.gameday, standing="SF1")
        home_result = Gameresult.objects.get(gameinfo=sf1, isHome=True)
        away_result = Gameresult.objects.get(gameinfo=sf1, isHome=False)
        assert home_result.team.name == "Team Alpha"  # winner (7 points)
        assert away_result.team.name == "Team Beta"  # loser (0 points)

    # query-assertion-exempt: pre-existing test; file touched only for translated wording
    def test_progression_resolves_team_after_game_completes(self):
        GamedayDesignerState.objects.create(
            gameday=self.gameday, state_data=PROGRESSION_CANVAS_STATE
        )
        self._publish()

        prelim = Gameinfo.objects.get(gameday=self.gameday, standing="Game A1")
        # Enter final score: Alpha 7, Beta 0
        resp = self.client.patch(
            f"/api/gameinfo/{prelim.id}/result/",
            {"final_score": {"home": 7, "away": 0}},
            format="json",
        )
        assert resp.status_code == 200

        sf1 = Gameinfo.objects.get(gameday=self.gameday, standing="SF1")
        home_result = Gameresult.objects.get(gameinfo=sf1, isHome=True)
        away_result = Gameresult.objects.get(gameinfo=sf1, isHome=False)
        assert home_result.team.name == "Team Alpha"  # winner
        assert away_result.team.name == "Team Beta"  # loser


@pytest.mark.django_db
@pytest.mark.parametrize(
    "home_ref,away_ref,expected_home,expected_away", DYNAMIC_REF_CASES
)
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_publish_dynamic_ref_creates_placeholder_team(
    home_ref, away_ref, expected_home, expected_away
):
    user = User.objects.create_superuser("dyn_test", password="pw")
    client = APIClient()
    client.force_authenticate(user)
    season = Season.objects.create(name="2026dyn")
    league = League.objects.create(name="Dyn League")
    gameday = Gameday.objects.create(
        name="Dyn Day",
        season=season,
        league=league,
        date="2026-03-15",
        start="10:00",
        status=Gameday.STATUS_DRAFT,
        author=user,
    )
    GamedayDesignerState.objects.create(
        gameday=gameday,
        state_data=_make_dynamic_canvas(home_ref, away_ref),
    )
    client.post(f"/api/gamedays/{gameday.id}/publish/")

    gi = Gameinfo.objects.get(gameday=gameday, standing="FIN")
    home = Gameresult.objects.get(gameinfo=gi, isHome=True)
    away = Gameresult.objects.get(gameinfo=gi, isHome=False)
    assert home.team.name == expected_home
    assert away.team.name == expected_away
