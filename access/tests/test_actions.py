from django.test import SimpleTestCase

from access import actions as c


class TestCatalogue(SimpleTestCase):
    def test_every_action_has_labels_and_valid_scopes(self):
        for key, a in c.ACTIONS.items():
            assert a.key == key
            assert a.label_de and a.label_en
            assert set(a.scopes) <= set(c.SCOPE_TYPES)
            assert (a.scopes == ()) == a.public_read

    def test_platform_property(self):
        assert c.ACTIONS["league.create"].platform
        assert not c.ACTIONS["game.score"].platform

    def test_game_score_label_wording(self):
        assert c.ACTIONS["game.score"].label_de == "Scorecard benutzen"
        assert c.ACTIONS["game.score"].label_en == "Use scorecard"

    def test_presets_only_hold_catalogued_grantable_actions(self):
        for p in c.PRESETS.values():
            assert p.actions <= set(c.GRANTABLE_ACTIONS)

    def test_preset_actions_fit_the_preset_scope(self):
        for p in c.PRESETS.values():
            if p.key == "SYSTEM_ADMIN":
                continue
            for key in p.actions:
                assert p.scope in c.ACTIONS[key].scopes, (p.key, key)

    def test_system_admin_holds_every_grantable_action(self):
        assert c.PRESETS["SYSTEM_ADMIN"].actions == set(c.GRANTABLE_ACTIONS)

    def test_scorekeeper_and_coordinator_are_narrow(self):
        assert c.PRESETS["SCOREKEEPER"].actions == {
            "game.score",
            "game.assign_officials",
            "passcheck.read",
            "passcheck.run",
        }
        assert c.PRESETS["OFFICIALS_COORDINATOR"].actions == {
            "officials.manage",
            "officials.read_unmasked",
        }
        assert "gameday.edit" not in c.PRESETS["OFFICIALS_COORDINATOR"].actions

    def test_scope_helpers(self):
        assert c.ASSOCIATION in c.SCOPE_TYPES
        assert c.scope_type_of(None, None) == c.PLATFORM
        assert c.scope_type_of(1, None) == c.LEAGUE
        assert c.scope_type_of(None, 2) == c.TEAM
        assert c.scope_type_of(None, None, 3) == c.CLUB
        assert c.scope_type_of(None, None, None, 4) == c.ASSOCIATION
        assert c.scope_key_of(None, None) == "sys"
        assert c.scope_key_of(1, None) == "league:1"
        assert c.scope_key_of(None, 2) == "team:2"
        assert c.scope_key_of(None, None, 3) == "club:3"
        assert c.scope_key_of(None, None, None, 4) == "association:4"

    def test_flagfun_actions_and_association_preset(self):
        assert c.ACTIONS["flagfun.register"].scopes == (c.TEAM,)
        assert c.ACTIONS["flagfun.manage"].scopes == (c.ASSOCIATION,)
        assert "flagfun.register" in c.PRESETS["TEAM_MANAGER"].actions
        assert "flagfun.register" in c.PRESETS["TEAM_ACCOUNT"].actions
        assert "flagfun.register" not in c.PRESETS["LEAGUE_ADMIN"].actions
        assert "flagfun.register" not in c.PRESETS["CLUB_MANAGER"].actions
        preset = c.PRESETS["ASSOCIATION_MANAGER"]
        assert preset.scope == c.ASSOCIATION
        assert preset.actions == {"flagfun.manage"}
        assert c.ASSOCIATION_PRESETS == (
            "ASSOCIATION_MANAGER",
            "ASSOCIATION_ADMIN",
            "ASSOCIATION_OFFICIALS",
        )
        assert c.ACTION_AREA["flagfun.register"] == "gamedays"
        assert c.ACTION_AREA["flagfun.manage"] == "misc"

    def test_actions_of(self):
        assert c.actions_of("SCOREKEEPER", None) == c.PRESETS["SCOREKEEPER"].actions
        assert c.actions_of(None, "game.score") == {"game.score"}
