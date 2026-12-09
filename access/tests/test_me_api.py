"""R1-6: /api/me/leagues/ and /api/me/permissions/ (R27, R54)."""

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from knox.models import AuthToken

from access import actions as catalogue
from access.models import SYSTEM, Grant
from access.tests.world import World
from gamedays.models import League, Season, SeasonLeagueTeam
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

    def setUp(self):
        Client().get(LEAGUES)  # warm the db-guard and maintenance caches

    def login(self, name, *grants):
        user = User.objects.create_user(name)
        for grant in grants:
            Grant.objects.grant(user, **grant, by=SYSTEM)
        self.client.force_login(user)
        return user

    def get(self, url, queries, **extra):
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
        with self.assertNumQueries(3):  # season, SLT row, its team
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
        # each league, the seed's lookup of its rows, its 8 rollout rows
        with self.assertNumQueries(5 * 10):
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
        assert self.get(f"{PERMISSIONS}?league=b", SESSION + 2)["teams"] == []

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

    def test_team_in_no_season_holds_nothing(self):
        with self.assertNumQueries(1):
            homeless = self.w.x.__class__.objects.create(
                name="H", description="H", location="x"
            )
        self.login("tm", {"action": "roster.read", "team": homeless})
        assert self.get(PERMISSIONS, SESSION + 2)["teams"] == []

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
        assert [t["name"] for t in seen["teams"]] == ["X", "Y"]


class TestContract(MeBase):
    def test_schema_names_both_endpoints(self):
        from pathlib import Path

        schema = (
            Path(__file__).resolve().parents[2] / "schema" / "openapi.yaml"
        ).read_text(encoding="utf-8")
        for needle in (
            "/api/me/leagues/:",
            "/api/me/permissions/:",
            "MeLeague:",
            "MePermissions:",
        ):
            assert needle in schema
        with self.assertNumQueries(0):
            assert self.client.get(LEAGUES).status_code == 200
