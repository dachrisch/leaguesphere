"""R1-6: /api/me/leagues/ and /api/me/permissions/ (R27, R54)."""

from pathlib import Path

import yaml
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from knox.models import AuthToken

from access import actions as catalogue
from access.models import SYSTEM, Grant
from access.policy import TEAM_OBJECT_ACTIONS, can
from core.authz import Actor
from access.tests.world import World
from gamedays.models import League, Season, SeasonLeagueTeam
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.constants import MOODLE_LOGGED_IN_USER

LEAGUES = "/api/me/leagues/"
PERMISSIONS = "/api/me/permissions/"
# a signed-in session costs Django two queries (session, user) before the
# endpoint's own: the grants and the one UNION query
SESSION = 2


def actions(preset):
    return sorted(catalogue.PRESETS[preset].actions)


class MeBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def login(self, name, *grants):
        user = User.objects.create_user(name)
        for grant in grants:
            Grant.objects.grant(user, **grant, by=SYSTEM)
        self.client.force_login(user)
        return user

    def get(self, url, queries, **extra):
        pin_request_path_caches()
        with self.assertNumQueries(queries):
            response = self.client.get(url, **extra)
        assert response.status_code == 200, response.content
        return response.json()


class TestMyLeagues(MeBase):
    def test_anonymous_belongs_nowhere(self):
        assert self.get(LEAGUES, 0) == []

    def test_league_admin(self):
        self.login("la", {"preset": "LEAGUE_ADMIN", "league": self.w.a})
        assert self.get(LEAGUES, SESSION + 2) == [
            {"slug": "a", "name": "A", "roles": ["LEAGUE_ADMIN"], "teams": []}
        ]

    def test_team_manager_is_listed_in_the_team_league(self):
        self.login("tm", {"preset": "TEAM_MANAGER", "team": self.w.x})
        assert self.get(LEAGUES, SESSION + 2) == [
            {
                "slug": "a",
                "name": "A",
                "roles": ["TEAM_MANAGER"],
                "teams": [{"id": self.w.x.pk, "name": "X"}],
            }
        ]

    def test_team_counts_in_its_current_league_only(self):
        # X moves to B in the next season: its old league A no longer counts (D32)
        with self.assertNumQueries(4):  # season, SLT row, its team
            season = Season.objects.create(name="2031")
            row = SeasonLeagueTeam.objects.create(season=season, league=self.w.b)
            row.teams.add(self.w.x)
        self.login("tm", {"preset": "SCOREKEEPER", "team": self.w.x})
        seen = self.get(LEAGUES, SESSION + 2)
        assert [(lg["slug"], lg["roles"]) for lg in seen] == [("b", ["SCOREKEEPER"])]

    def test_system_admin_belongs_to_every_league(self):
        self.login("sa", {"preset": "SYSTEM_ADMIN"})
        seen = self.get(LEAGUES, SESSION + 2)
        assert [lg["slug"] for lg in seen] == ["a", "b"]
        assert {tuple(lg["roles"]) for lg in seen} == {("SYSTEM_ADMIN",)}

    def test_single_action_grant_lists_the_league_without_a_role(self):
        self.login("one", {"action": "gameday.create", "league": self.w.b})
        assert self.get(LEAGUES, SESSION + 2) == [
            {"slug": "b", "name": "B", "roles": [], "teams": []}
        ]

    def test_queries_do_not_grow_with_the_grants(self):
        # is the slug free, each league, the seed's lookup of its rows, its 8
        # rollout rows
        with self.assertNumQueries(5 * 11):
            extra = [League.objects.create(name=f"L{i}") for i in range(5)]
        self.login(
            "many",
            *({"preset": "LEAGUE_ADMIN", "league": lg} for lg in extra),
            {"preset": "LEAGUE_ADMIN", "league": self.w.b},
            {"preset": "TEAM_MANAGER", "team": self.w.x},
            {"preset": "TEAM_MANAGER", "team": self.w.y},
            {"preset": "SCOREKEEPER", "team": self.w.z},
            {"action": "gameday.create", "league": self.w.a},
        )
        seen = self.get(LEAGUES, SESSION + 2)
        assert len(seen) == 7
        a = next(lg for lg in seen if lg["slug"] == "a")
        assert a["roles"] == ["TEAM_MANAGER"]
        assert [t["name"] for t in a["teams"]] == ["X", "Y"]

    def test_knox_token(self):
        user = User.objects.create_user("token")
        Grant.objects.grant(user, preset="LEAGUE_ADMIN", league=self.w.b, by=SYSTEM)
        with self.assertNumQueries(1):
            token = AuthToken.objects.create(user)[1]
        # knox's two, then the endpoint's two
        seen = self.get(LEAGUES, 4, HTTP_AUTHORIZATION=f"Token {token}")
        assert [lg["slug"] for lg in seen] == ["b"]

    def test_moodle_only_referee_belongs_to_no_league(self):
        session = self.client.session
        session[MOODLE_LOGGED_IN_USER] = self.w.official.pk
        session.save()
        assert self.get(LEAGUES, 1) == []  # the session

    def test_etag_and_304(self):
        self.login("la", {"preset": "LEAGUE_ADMIN", "league": self.w.a})
        with self.assertNumQueries(SESSION + 2):
            first = self.client.get(LEAGUES)
        assert first["Cache-Control"] == "private, no-cache"
        assert {"Authorization", "Cookie"} <= set(first["Vary"].split(", "))
        with self.assertNumQueries(SESSION + 2):
            again = self.client.get(LEAGUES, HTTP_IF_NONE_MATCH=first["ETag"])
        assert again.status_code == 304
        assert again["ETag"] == first["ETag"]
        Grant.objects.grant(
            User.objects.get(username="la"),
            preset="LEAGUE_ADMIN",
            league=self.w.b,
            by=SYSTEM,
        )
        with self.assertNumQueries(SESSION + 2):
            changed = self.client.get(LEAGUES, HTTP_IF_NONE_MATCH=first["ETag"])
        assert changed.status_code == 200

    def test_if_none_match_lists_weak_tags_and_star(self):
        self.login("la", {"preset": "LEAGUE_ADMIN", "league": self.w.a})
        with self.assertNumQueries(SESSION + 2):
            etag = self.client.get(LEAGUES)["ETag"]
        for header in (f'"other", W/{etag}', "*"):
            with self.assertNumQueries(SESSION + 2):
                response = self.client.get(LEAGUES, HTTP_IF_NONE_MATCH=header)
            assert response.status_code == 304


class TestMyPermissions(MeBase):
    def test_anonymous_holds_nothing(self):
        assert self.get(PERMISSIONS, 0) == {"league": None, "actions": [], "teams": []}

    def test_league_admin_in_the_league(self):
        self.login("la", {"preset": "LEAGUE_ADMIN", "league": self.w.a})
        seen = self.get(f"{PERMISSIONS}?league=a", SESSION + 2)
        assert seen == {"league": "a", "actions": actions("LEAGUE_ADMIN"), "teams": []}

    def test_league_admin_elsewhere(self):
        self.login("la", {"preset": "LEAGUE_ADMIN", "league": self.w.a})
        seen = self.get(f"{PERMISSIONS}?league=b", SESSION + 2)
        assert seen == {"league": "b", "actions": [], "teams": []}

    def test_team_actions_are_per_team(self):
        self.login("tm", {"preset": "TEAM_MANAGER", "team": self.w.x})
        seen = self.get(f"{PERMISSIONS}?league=a", SESSION + 2)
        assert seen == {
            "league": "a",
            "actions": [],
            "teams": [
                {"id": self.w.x.pk, "name": "X", "actions": actions("TEAM_MANAGER")}
            ],
        }
        # in another league only the game actions remain: X may score its
        # games there (D27, D46), but holds no rights over itself (D32)
        elsewhere = self.get(f"{PERMISSIONS}?league=b", SESSION + 2)["teams"]
        assert elsewhere == [
            {
                "id": self.w.x.pk,
                "name": "X",
                "actions": sorted(
                    catalogue.PRESETS["TEAM_MANAGER"].actions - TEAM_OBJECT_ACTIONS
                ),
            }
        ]

    def test_agrees_with_the_kernel_on_a_game_in_another_league(self):
        user = self.login("tm", {"preset": "TEAM_MANAGER", "team": self.w.x})
        listed = self.get(f"{PERMISSIONS}?league=b", SESSION + 2)["teams"][0]
        # X plays g_b, a game of league B
        with self.assertNumQueries(2):  # grants, the gameday's teams
            allowed = can(Actor(user=user), "game.score", self.w.g_b, self.w.b)
        assert allowed and "game.score" in listed["actions"]

    def test_platform_grants_count_everywhere(self):
        self.login("oc", {"preset": "OFFICIALS_COORDINATOR"})
        seen = self.get(f"{PERMISSIONS}?league=b", SESSION + 2)
        assert seen["actions"] == actions("OFFICIALS_COORDINATOR")

    def test_without_a_league(self):
        self.login(
            "both",
            {"preset": "LEAGUE_ADMIN", "league": self.w.a},
            {"preset": "SCOREKEEPER", "team": self.w.z},
            {"preset": "OFFICIALS_COORDINATOR"},
        )
        seen = self.get(PERMISSIONS, SESSION + 2)
        assert seen["league"] is None
        assert seen["actions"] == actions("OFFICIALS_COORDINATOR")
        assert [t["name"] for t in seen["teams"]] == ["Z"]

    def test_team_in_no_season(self):
        with self.assertNumQueries(4):  # the standalone club and the team
            homeless = self.w.x.__class__.objects.create(
                name="H", description="H", location="x"
            )
        self.login("tm", {"action": "roster.read", "team": homeless})
        # without a league the kernel allows it on the team (no league to check)
        assert self.get(PERMISSIONS, SESSION + 2)["teams"] == [
            {"id": homeless.pk, "name": "H", "actions": ["roster.read"]}
        ]
        # in a league it plays nowhere: nothing (D32)
        assert self.get(f"{PERMISSIONS}?league=a", SESSION + 2)["teams"] == []

    def test_unknown_league_is_404(self):
        self.login("la", {"preset": "LEAGUE_ADMIN", "league": self.w.a})
        with self.assertNumQueries(SESSION + 2):
            response = self.client.get(f"{PERMISSIONS}?league=nope")
        assert response.status_code == 404

    @override_settings(AUTHZ_CONTEXT=True)
    def test_defaults_to_the_active_league(self):
        self.login("la", {"preset": "LEAGUE_ADMIN", "league": self.w.a})
        session = self.client.session
        session["active_league"] = self.w.a.pk
        session.save()
        seen = self.get(PERMISSIONS, SESSION + 2)
        assert seen["league"] == "a"
        assert seen["actions"] == actions("LEAGUE_ADMIN")

    @override_settings(AUTHZ_CONTEXT=True)
    def test_active_league_that_no_longer_exists(self):
        self.login("la", {"preset": "LEAGUE_ADMIN", "league": self.w.a})
        session = self.client.session
        session["active_league"] = 999999
        session.save()
        assert self.get(PERMISSIONS, SESSION + 2)["league"] is None

    def test_queries_do_not_grow_with_the_grants(self):
        self.login(
            "many",
            {"preset": "LEAGUE_ADMIN", "league": self.w.a},
            {"preset": "LEAGUE_ADMIN", "league": self.w.b},
            {"preset": "TEAM_MANAGER", "team": self.w.x},
            {"preset": "TEAM_MANAGER", "team": self.w.y},
            {"preset": "SCOREKEEPER", "team": self.w.z},
        )
        seen = self.get(f"{PERMISSIONS}?league=a", SESSION + 2)
        # Z plays in B: its scorekeeper keeps the game actions in A's games too
        assert [t["name"] for t in seen["teams"]] == ["X", "Y", "Z"]


class TestContract(MeBase):
    """Each response matches its component in the committed OpenAPI schema."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        path = Path(__file__).resolve().parents[2] / "schema" / "openapi.yaml"
        cls.schema = yaml.safe_load(path.read_text(encoding="utf-8"))

    def conforms(self, value, spec):
        if "$ref" in spec:
            spec = self.schema["components"]["schemas"][spec["$ref"].split("/")[-1]]
        if "enum" in spec:
            assert value in spec["enum"], value
        kind = spec.get("type")
        if value is None:
            assert spec.get("nullable"), spec
        elif kind == "object":
            assert set(value) == set(spec["properties"])
            assert set(spec.get("required", ())) <= set(value)
            for key, item in value.items():
                self.conforms(item, spec["properties"][key])
        elif kind == "array":
            for item in value:
                self.conforms(item, spec["items"])
        else:
            python = {"string": str, "integer": int}[kind] if kind else object
            assert isinstance(value, python), (value, spec)

    def response_spec(self, url):
        operation = self.schema["paths"][url]["get"]
        return operation["responses"]["200"]["content"]["application/json"]["schema"]

    def test_both_endpoints(self):
        self.login(
            "both",
            {"preset": "LEAGUE_ADMIN", "league": self.w.a},
            {"preset": "TEAM_MANAGER", "team": self.w.x},
        )
        leagues = self.get(LEAGUES, SESSION + 2)
        permissions = self.get(f"{PERMISSIONS}?league=a", SESSION + 2)
        assert leagues and permissions["teams"]
        self.conforms(leagues, self.response_spec(LEAGUES))
        self.conforms(permissions, self.response_spec(PERMISSIONS))
        responses = self.schema["paths"][PERMISSIONS]["get"]["responses"]
        assert "404" in responses
