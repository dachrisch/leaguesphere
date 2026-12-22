"""``export_league`` (R7-3, R22, R51): two leagues, no foreign rows, personal data flagged."""

import datetime
import hashlib
import json
import os
import stat
import tempfile
import uuid
from io import StringIO
from pathlib import Path
from unittest import mock

import pytest
from django.apps import apps
from django.contrib.auth.models import User
from django.utils import timezone
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from access.models import (
    AccessRequest,
    AuditEvent,
    DenialAudit,
    Grant,
    Invitation,
    JoinLink,
    LeagueRollout,
    RoleAudit,
    RolloutAudit,
)
from access.service.export_league import (
    EXPORTED,
    NOT_EXPORTED,
    REFERENCED,
    export_league,
    personal_fields,
)
from gameday_designer.models import ScheduleTemplate, TemplateApplication
from gamedays.models import (
    Achievement,
    Association,
    GamedayDesignerState,
    GameLogSubmission,
    GameOfficial,
    GameSetup,
    Gameday,
    Gameinfo,
    Gameresult,
    League,
    Permissions,
    Person,
    PlayerAchievement,
    ResourceUrl,
    Season,
    SeasonLeagueTeam,
    Team,
    TeamApplication,
    TeamLog,
    TeamNameHistory,
    Tournament,
    TournamentColumn,
    TournamentColumnGame,
    TournamentRow,
    UserPermissions,
    UserProfile,
)
from gameevents.models import GameEvent, GameState
from league_table.models import (
    LeagueGroup,
    LeagueRuleset,
    LeagueRulesetTieBreak,
    LeagueSeasonConfig,
    OverrideOfficialGamedaySetting,
    TeamPointAdjustments,
    TieBreakStep,
)
from officials.models import (
    CrewPosition,
    MoodleRememberToken,
    Official,
    OfficialExternalGames,
    OfficialGamedaySignup,
    OfficialLicense,
    OfficialLicenseHistory,
)
from passcheck.models import (
    EligibilityRule,
    PasscheckVerification,
    TeamRelationship,
)
from roster.models import (
    Player,
    PlayerBan,
    Playerlist,
    PlayerlistGameday,
    PlayerlistTransfer,
    SidelinePresence,
    SidelineRole,
)
from roster.tests.setup_factories.db_setup_roster import create_sideline_roles

REPO = Path(__file__).resolve().parents[2]
MATRIX = REPO / "scripts" / "tenancy_matrix.txt"
# one query per exported model, one per plain M2M prefetch (SeasonLeagueTeam.teams,
# LeagueSeasonConfig.exclude_gamedays and .leagues_for_league_points,
# TeamRelationship.additional_teams, EligibilityRule.eligible_in, Team.sg_clubs) and the
# transaction's savepoint pair, plus one per referenced global model (Person);
# rows stream in chunks of CHUNK (2000), so a
# prefetch runs once per chunk: bounded by rows / 2000, constant below that
QUERIES = (
    len(EXPORTED) + 6 + 3 + len(REFERENCED) + 2
)  # + RoleAudit's and DenialAudit's team ids; TeamRelationship has two auto M2Ms


def _seed(season, tag):
    """A league ``tag`` with one row (at least) in every exported model.

    Returns the league and ``{label: {pk, ...}}`` of the rows created for it.
    """
    rows = {}

    def add(obj):
        rows.setdefault(obj._meta.label, set()).add(obj.pk)
        return obj

    league = League.objects.create(name=f"League {tag}")
    user = User.objects.create_user(f"user-{tag}")
    association = Association.objects.create(abbr=tag, name=tag)
    home = add(Team.objects.create(name=f"{tag}1", description=f"{tag}1", location="l"))
    away = add(Team.objects.create(name=f"{tag}2", description=f"{tag}2", location="l"))
    add(
        TeamNameHistory.objects.create(
            team=home,
            description=f"{tag}1 old",
            name=f"{tag}1 old",
            valid_from=None,
            valid_until=datetime.date(2020, 1, 1),
        )
    )
    slt = add(SeasonLeagueTeam.objects.create(season=season, league=league))
    slt.teams.add(home, away)
    gameday = add(
        Gameday.objects.create(
            name=f"gd {tag}",
            season=season,
            league=league,
            date=datetime.date(2030, 5, 4),
            start=datetime.time(10),
            author=user,
        )
    )
    add(GamedayDesignerState.objects.create(gameday=gameday, state_data={}))
    game = add(
        Gameinfo.objects.create(
            gameday=gameday,
            scheduled=datetime.time(10),
            field=1,
            officials=home,
            stage="Vorrunde",
            standing="A",
        )
    )
    add(Gameresult.objects.create(gameinfo=game, team=home, isHome=True))
    official = add(Official.objects.create(first_name="F", last_name=tag, team=home))
    signed_up = add(Official.objects.create(first_name="S", last_name=tag, team=away))
    add(GameOfficial.objects.create(gameinfo=game, official=official, position="r"))
    add(
        GameSetup.objects.create(
            gameinfo=game,
            ctResult="w",
            direction="l",
            fhPossession="h",
            homeCaptain="hc",
            awayCaptain="ac",
        )
    )
    add(GameLogSubmission.objects.create(gameinfo=game, client_id=uuid.uuid4()))
    log = add(
        TeamLog.objects.create(
            gameinfo=game, team=home, sequence=1, event="e", half=1, author=user
        )
    )
    profile = add(UserProfile.objects.create(team=home, firstname="P", lastname=tag))
    add(
        UserPermissions.objects.create(
            permission=Permissions.objects.create(name=tag), user=profile
        )
    )
    add(
        PlayerAchievement.objects.create(
            achievement=Achievement.objects.create(name=tag),
            player=profile,
            value=1,
            game=game,
        )
    )
    add(ResourceUrl.objects.create(gameday=gameday, url="u", description="d"))
    add(TeamApplication.objects.create(gameday=gameday, team=away, created_by=user))
    column = TournamentColumn.objects.create(
        row=TournamentRow.objects.create(
            tournament=Tournament.objects.create(name=tag), title="r", order=1
        ),
        title="c",
        order=1,
    )
    add(TournamentColumnGame.objects.create(column=column, gameinfo=game, order=1))
    add(
        GameEvent.objects.create(
            game=game,
            seq=1,
            client_id=tag,
            type="t",
            code="c",
            source="s",
            client_at=timezone.now(),
            team_log=log,
        )
    )
    add(GameState.objects.create(game=game))
    add(LeagueGroup.objects.create(league=league, season=season, name=tag))
    step = TieBreakStep.objects.create(key=tag, label=tag)
    ruleset = add(LeagueRuleset.objects.create(name=tag, league=league))
    add(
        LeagueRulesetTieBreak.objects.create(
            ruleset=ruleset, step=step, order=1, sort_order="descending"
        )
    )
    config = add(LeagueSeasonConfig.objects.create(league=league, season=season))
    config.exclude_gamedays.add(gameday)
    add(
        OverrideOfficialGamedaySetting.objects.create(
            league_season_config=config, gameday=gameday
        )
    )
    add(
        TeamPointAdjustments.objects.create(
            league_season_config=config,
            team=home,
            sum_points=1,
            tie_step_for_sum_points=step,
        )
    )
    add(OfficialGamedaySignup.objects.create(gameday=gameday, official=signed_up))
    add(
        OfficialLicenseHistory.objects.create(
            official=official, license=OfficialLicense.objects.create(name=tag)
        )
    )
    add(
        OfficialExternalGames.objects.create(
            official=signed_up,
            number_games=1,
            date=datetime.date(2030, 1, 1),
            notification_date=datetime.date(2030, 1, 2),
            position="r",
            association=association,
            halftime_duration=20,
            comment="c",
            reporter_name="rep",
        )
    )
    MoodleRememberToken.objects.create(
        selector=tag,
        validator_hash="secret",
        official=official,
        expires_at=timezone.now(),
    )
    add(CrewPosition.objects.create(league=league, position="r", label="R"))
    player = add(
        Player.objects.create(
            person=Person.objects.create(
                first_name="Pl", last_name=tag, sex=1, year_of_birth=2000
            ),
            pass_number=tag,
        )
    )
    roster = add(Playerlist.objects.create(team=home, player=player))
    add(
        PlayerlistGameday.objects.create(
            playerlist=roster, gameday=gameday, gameday_jersey=7
        )
    )
    sideline = add(
        Playerlist.objects.create(
            team=home,
            player=player,
            sideline_role=SidelineRole.objects.get(name="Physio"),
        )
    )
    add(SidelinePresence.objects.create(playerlist=sideline, gameday=gameday))
    add(PlayerlistTransfer.objects.create(current_team=roster, new_team=away))
    add(
        PlayerBan.objects.create(
            player=player,
            ban_type="transfer",
            start_date=datetime.date(2030, 1, 1),
            rule_reference="§60a",
        )
    )
    add(
        PasscheckVerification.objects.create(
            user=user, official_name="O", team=home, gameday=gameday
        )
    )
    relation = add(TeamRelationship.objects.create(team=home, league=league))
    relation.additional_teams.add(away)
    rule = add(
        EligibilityRule.objects.create(
            league=league, max_gamedays=1, minimum_player_strength=1
        )
    )
    rule.eligible_in.add(league)
    add(
        TemplateApplication.objects.create(
            template=ScheduleTemplate.objects.create(
                name=tag, num_teams=2, num_fields=1, game_duration=60, created_by=user
            ),
            gameday=gameday,
            team_mapping={},
        )
    )
    add(Grant.objects.create(user=user, preset="LEAGUE_ADMIN", league=league))
    add(Grant.objects.create(user=user, preset="TEAM_MANAGER", team=away))
    link = JoinLink(team=away, created_by=user, expires_at=timezone.now())  # R4-8
    link.new_token()
    link.save()
    add(link)
    for scope in ({"league": league}, {"team": away}):  # R4-2
        invitation = Invitation(
            email=f"{tag}@example.org", preset="SCOREKEEPER", created_by=user
        )
        if "league" in scope:
            invitation.preset = "LEAGUE_ADMIN"
        invitation.league, invitation.team = scope.get("league"), scope.get("team")
        invitation.new_token()
        invitation.save()
        add(invitation)
        add(  # R4-7
            AccessRequest.objects.create(
                requester=user,
                preset="SCOREKEEPER" if "team" in scope else "LEAGUE_ADMIN",
                **scope,
            )
        )
    for rollout in LeagueRollout.objects.filter(league=league):
        add(rollout)
    add(
        RolloutAudit.objects.create(
            scope_key=f"league:{league.pk}",
            area="gamedays",
            old_mode="off",
            new_mode="on",
        )
    )
    for key in (f"league:{league.pk}", f"team:{away.pk}"):  # R4-5
        add(
            DenialAudit.objects.create(
                actor=user,
                actor_label=f"user:{user.pk}",
                action="gameday.edit",
                scope_key=key,
                route=f"/x/{key}/",
            )
        )
    add(
        AuditEvent.objects.create(
            actor=user,
            actor_label=f"user:{user.pk}",
            action="gameday.edit",
            scope_key=f"league:{league.pk}",
            object_ref="Gameday:1",
        )
    )
    # Grant.save() wrote one audit row per grant: league:<id> and team:<id>
    keys = (f"league:{league.pk}", f"team:{away.pk}")
    for audit in RoleAudit.objects.filter(scope_key__in=keys):
        add(audit)
    return league, rows


def _exported_pks(directory, label):
    data = json.loads((Path(directory) / f"{label}.json").read_text(encoding="utf-8"))
    return {row["pk"] for row in data}


class ExportBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        # --nomigrations skips 0007's role seed in CI, so seed it here.
        create_sideline_roles()
        cls.season = Season.objects.create(name="2030")
        cls.a, cls.rows_a = _seed(cls.season, "A")
        cls.b, cls.rows_b = _seed(cls.season, "B")
        # platform rows: in no league's export
        admin = User.objects.create_user("admin")
        Grant.objects.create(user=admin, preset="SYSTEM_ADMIN")
        RolloutAudit.objects.create(
            scope_key="sys", area="misc", old_mode="off", new_mode="on"
        )

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "export"


class TestTwoLeagues(ExportBase):
    def test_token_hashes_are_never_exported(self):
        out = self.out / "a"
        with self.assertNumQueries(QUERIES):
            export_league(self.a, out)
        data = json.loads((out / "access.Invitation.json").read_text(encoding="utf-8"))
        assert data and all("token_hash" not in row["fields"] for row in data)
        assert all("email" in row["fields"] for row in data)
        data = json.loads((out / "access.JoinLink.json").read_text(encoding="utf-8"))
        assert data and all("token_hash" not in row["fields"] for row in data)

    def test_each_league_gets_exactly_its_own_rows_in_constant_queries(self):
        for league, own, foreign in (
            (self.a, self.rows_a, self.rows_b),
            (self.b, self.rows_b, self.rows_a),
        ):
            out = self.out / league.slug
            with self.assertNumQueries(QUERIES):
                manifest = export_league(league, out)
            for label in EXPORTED:
                pks = _exported_pks(out, label)
                assert pks == own[label], label
                assert not pks & foreign[label], label
                assert manifest["models"][label]["rows"] == len(own[label])
            assert manifest["league"] == {
                "id": league.pk,
                "slug": league.slug,
                "name": league.name,
            }

    def test_a_shared_ruleset_is_not_exported(self):
        step = TieBreakStep.objects.create(key="shared", label="shared")
        shared = LeagueRuleset.objects.create(name="shared")
        row = LeagueRulesetTieBreak.objects.create(
            ruleset=shared, step=step, order=1, sort_order="descending"
        )
        with self.assertNumQueries(QUERIES):
            export_league(self.a, self.out)
        assert shared.pk not in _exported_pks(self.out, "league_table.LeagueRuleset")
        assert row.pk not in _exported_pks(
            self.out, "league_table.LeagueRulesetTieBreak"
        )

    def test_manifest_counts_checksums_and_left_out_models(self):
        with self.assertNumQueries(QUERIES):
            manifest = export_league(self.a, self.out)
        written = json.loads((self.out / "manifest.json").read_text(encoding="utf-8"))
        assert written == json.loads(json.dumps(manifest))
        assert sorted(p.name for p in self.out.iterdir()) == sorted(
            [f"{label}.json" for label in EXPORTED]
            + [f"referenced.{label}.json" for label in REFERENCED]
            + ["manifest.json"]
        )
        assert manifest["total_rows"] == sum(len(v) for v in self.rows_a.values())
        for label, entry in manifest["models"].items():
            body = (self.out / entry["file"]).read_bytes()
            assert entry["sha256"] == hashlib.sha256(body).hexdigest()
            assert entry["tenant_path"] == EXPORTED[label][0]
        assert manifest["not_exported"]["officials.MoodleRememberToken"].startswith(
            "credential"
        )
        assert manifest["not_exported"]["gamedays.Person"].startswith("global")

    def test_m2m_links_are_exported_as_ids(self):
        with self.assertNumQueries(QUERIES):
            export_league(self.a, self.out)
        data = json.loads(
            (self.out / "gamedays.SeasonLeagueTeam.json").read_text(encoding="utf-8")
        )
        assert sorted(data[0]["fields"]["teams"]) == sorted(
            self.rows_a["gamedays.Team"]
        )

    def test_a_credential_is_never_written(self):
        with self.assertNumQueries(QUERIES):
            export_league(self.a, self.out)
        for path in self.out.iterdir():
            assert "validator_hash" not in path.read_text(encoding="utf-8")

    def test_the_export_only_reads(self):
        with self.assertNumQueries(QUERIES), CaptureQueriesContext(connection) as ctx:
            export_league(self.a, self.out)
        verbs = {q["sql"].split()[0].upper() for q in ctx.captured_queries}
        assert verbs <= {"SELECT", "SAVEPOINT", "RELEASE"}, verbs

    def test_a_shared_team_and_a_cross_league_transfer_belong_to_both(self):
        team = Team.objects.get(pk=min(self.rows_a["gamedays.Team"]))
        later = Season.objects.create(name="2031")
        SeasonLeagueTeam.objects.create(season=later, league=self.b).teams.add(team)
        roster = Playerlist.objects.get(pk=min(self.rows_b["roster.Playerlist"]))
        transfer = PlayerlistTransfer.objects.create(current_team=roster, new_team=team)
        # SeasonLeagueTeam and the M2M prefetch were already counted for league b
        with self.assertNumQueries(QUERIES):
            export_league(self.a, self.out / "a")
        with self.assertNumQueries(QUERIES):
            export_league(self.b, self.out / "b")
        for side in ("a", "b"):
            assert team.pk in _exported_pks(self.out / side, "gamedays.Team")
            transfers = _exported_pks(self.out / side, "roster.PlayerlistTransfer")
            assert transfer.pk in transfers
        # league a holds the transfer but not b's roster it starts from
        external_a = json.loads(
            (self.out / "a" / "manifest.json").read_text(encoding="utf-8")
        )["external_references"]
        assert external_a["roster.Playerlist"] == {
            "ids": [roster.pk],
            "from": ["roster.PlayerlistTransfer.current_team"],
        }

    def test_rows_pointing_outside_the_export_are_listed_as_references(self):
        foreign_team = Team.objects.get(pk=min(self.rows_b["gamedays.Team"]))
        gameday = Gameday.objects.get(pk=min(self.rows_a["gamedays.Gameday"]))
        official = Official.objects.create(
            first_name="X", last_name="B", team=foreign_team
        )
        OfficialGamedaySignup.objects.create(gameday=gameday, official=official)
        relation = TeamRelationship.objects.get(
            pk=min(self.rows_a["passcheck.TeamRelationship"])
        )
        relation.additional_teams.add(foreign_team)  # an M2M link outside
        with self.assertNumQueries(QUERIES):
            manifest = export_league(self.a, self.out)
        external = manifest["external_references"]
        assert external == {
            "gamedays.Team": {
                "ids": [foreign_team.pk],
                "from": [
                    "officials.Official.team",
                    "passcheck.TeamRelationship.additional_teams",
                ],
            }
        }
        assert foreign_team.pk not in _exported_pks(self.out, "gamedays.Team")

    def test_a_league_with_no_outside_links_has_no_references(self):
        with self.assertNumQueries(QUERIES):
            manifest = export_league(self.a, self.out)
        assert manifest["external_references"] == {}

    def test_platform_audit_rows_are_in_no_export(self):
        with self.assertNumQueries(QUERIES):
            export_league(self.a, self.out)
        sys_rows = set(
            RoleAudit.objects.filter(scope_key="sys").values_list("pk", flat=True)
        )
        assert sys_rows
        assert not sys_rows & _exported_pks(self.out, "access.RoleAudit")
        sys_rollouts = RolloutAudit.objects.get(scope_key="sys").pk
        assert sys_rollouts not in _exported_pks(self.out, "access.RolloutAudit")

    @pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
    def test_files_and_directory_are_readable_by_the_owner_only(self):
        with self.assertNumQueries(QUERIES):
            export_league(self.a, self.out)
        assert stat.S_IMODE(self.out.stat().st_mode) == 0o700
        for path in self.out.iterdir():
            assert stat.S_IMODE(path.stat().st_mode) == 0o600, path.name

    def test_an_empty_league_exports_empty_files(self):
        empty = League.objects.create(name="Empty")
        # no rows, so no prefetch queries: one per model, the league's rollout
        # rows prefetch nothing, plus the savepoint pair, the Person query and
        # the team-id lookups of RoleAudit and DenialAudit
        with self.assertNumQueries(len(EXPORTED) + 2 + len(REFERENCED) + 2):
            manifest = export_league(empty, self.out)
        assert (
            manifest["total_rows"] == LeagueRollout.objects.filter(league=empty).count()
        )
        assert manifest["models"]["gamedays.Team"]["rows"] == 0

    def test_a_failed_export_removes_its_files(self):
        from access.service import export_league as module

        real = module._dump
        calls = []

        def failing(rows, path):
            if calls:
                raise RuntimeError("disk full")
            calls.append(path)
            return real(rows, path)

        # the first model's query; savepoint, rollback to it and release
        with self.assertNumQueries(4), mock.patch.object(module, "_dump", failing):
            with pytest.raises(RuntimeError):
                export_league(self.a, self.out)
        assert list(self.out.iterdir()) == []

    def test_an_interrupted_manifest_write_removes_the_data_files(self):
        from access.service import export_league as module

        real = module._private

        def interrupted(path):
            if path.name == "manifest.json":
                raise KeyboardInterrupt
            return real(path)

        with (
            self.assertNumQueries(QUERIES),
            mock.patch.object(module, "_private", interrupted),
        ):
            with pytest.raises(KeyboardInterrupt):
                export_league(self.a, self.out)
        assert list(self.out.iterdir()) == []

    # query-assertion-exempt: the refusal happens before any query
    def test_a_non_empty_output_is_refused(self):
        self.out.mkdir(parents=True)
        (self.out / "keep.txt").write_text("x")
        with pytest.raises(FileExistsError):
            export_league(self.a, self.out)
        assert [p.name for p in self.out.iterdir()] == ["keep.txt"]


class TestPersonalData(ExportBase):
    def test_personal_fields_are_flagged(self):
        with self.assertNumQueries(QUERIES):
            manifest = export_league(self.a, self.out)
        flagged = {label: e["personal_data"] for label, e in manifest["models"].items()}
        assert {"first_name", "last_name", "external_id"} <= set(
            flagged["officials.Official"]
        )
        assert {"firstname", "lastname", "birth_date", "user"} <= set(
            flagged["gamedays.UserProfile"]
        )
        assert "author" in flagged["gamedays.Gameday"]  # a foreign key to a user
        assert "person" in flagged["roster.Player"]
        assert {"player", "input"} <= set(flagged["gamedays.TeamLog"])
        assert {"client_id", "player", "payload"} <= set(
            flagged["gameevents.GameEvent"]
        )
        assert {"qbHome", "qbAway", "device_id"} <= set(flagged["gamedays.GameSetup"])
        assert flagged["gamedays.GameLogSubmission"] == ["client_id"]
        assert "official" in flagged["gamedays.GameOfficial"]
        assert "user" in flagged["access.Grant"]
        assert {"subject", "subject_label"} <= set(flagged["access.RoleAudit"])
        assert flagged["gamedays.Team"] == []
        assert flagged["gamedays.Gameinfo"] == []
        assert manifest["personal_data_models"] == sorted(
            [label for label, fields in flagged.items() if fields] + ["gamedays.Person"]
        )

    def test_players_persons_are_copied_flagged_and_only_the_leagues(self):
        with self.assertNumQueries(QUERIES):
            manifest = export_league(self.a, self.out)
        entry = manifest["referenced_global"]["gamedays.Person"]
        assert entry["referenced_by"] == "roster.Player.person"
        assert {"first_name", "last_name", "year_of_birth"} <= set(
            entry["personal_data"]
        )
        own = set(Person.objects.filter(last_name="A").values_list("pk", flat=True))
        assert _exported_pks(self.out, "referenced.gamedays.Person") == own
        assert entry["rows"] == len(own) == 1
        assert "gamedays.Person" not in manifest["models"]

    # query-assertion-exempt: checks model metadata, no database access
    def test_every_name_like_field_is_classified(self):
        """A new text field that may name a person must be flagged or listed here."""
        not_personal = {
            "gamedays.Team.name",
            "gamedays.Team.description",
            "gamedays.Team.display_name",  # fan-facing brand, not a person
            "gamedays.TeamNameHistory.name",
            "gamedays.TeamNameHistory.description",
            "gamedays.TeamNameHistory.display_name",  # former fan-facing name
            "gamedays.Club.display_name",  # fan-facing brand, not a person
            "gamedays.Gameday.name",
            "gamedays.Gameday.address",
            "league_table.LeagueGroup.name",
            "league_table.LeagueRuleset.name",
            "officials.CrewPosition.label",
            "gamedays.ResourceUrl.description",
            "gameevents.GameState.reconciliation_note",  # written by the projector
        }
        words = ("name", "first", "last", "birth", "mail", "phone", "address")
        words += ("captain", "reporter", "note", "comment", "description")
        missing = []
        for label in EXPORTED:
            model = apps.get_model(label)
            flagged = set(personal_fields(model))
            for field in model._meta.concrete_fields:
                text = ("CharField", "TextField", "JSONField")
                if field.get_internal_type() not in text and field.name != "player":
                    continue
                key = f"{label}.{field.name}"
                lowered = field.name.lower()
                if any(w in lowered for w in words) and field.name not in flagged:
                    if key not in not_personal:
                        missing.append(key)
        assert missing == []


class TestCoverage(TestCase):
    # query-assertion-exempt: checks the model registry, no database access
    def test_every_project_model_is_exported_or_left_out_with_a_reason(self):
        labels = set()
        for config in apps.get_app_configs():
            path = Path(config.path).resolve()
            if path.is_relative_to(REPO) and ".venv" not in path.parts:
                labels.update(m._meta.label for m in config.get_models())
        assert not set(EXPORTED) & set(NOT_EXPORTED)
        assert labels == set(EXPORTED) | set(NOT_EXPORTED)

    @pytest.mark.query_assertion_exempt("reads a text file, no database access")
    def test_tenant_paths_agree_with_the_tenancy_matrix(self):
        for line in MATRIX.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            label, path, _visibility = (part.strip() for part in line.split("|"))
            if path == "global":
                assert NOT_EXPORTED.get(label, "").startswith("global"), label
            elif label in EXPORTED:
                assert EXPORTED[label][0] == path, label
            else:
                reason = NOT_EXPORTED[label]
                assert not reason.startswith("global"), label


class TestCommand(ExportBase):
    # query-assertion-exempt: argument parsing refuses before any query
    def test_without_league_it_fails_loudly(self):
        with pytest.raises(CommandError, match="--league"):
            call_command("export_league", "--output", str(self.out))
        assert not self.out.exists()

    def test_an_unknown_league_is_refused(self):
        with self.assertNumQueries(1), pytest.raises(CommandError, match="no league"):
            call_command("export_league", "--league", "nope", "--output", str(self.out))

    def test_a_non_empty_output_is_refused(self):
        self.out.mkdir(parents=True)
        (self.out / "keep.txt").write_text("x")
        with self.assertNumQueries(1), pytest.raises(CommandError, match="not empty"):
            call_command(
                "export_league", "--league", self.a.slug, "--output", str(self.out)
            )

    def test_it_writes_the_export_and_reports_counts(self):
        stdout = StringIO()
        with self.assertNumQueries(1 + QUERIES):
            call_command(
                "export_league",
                "--league",
                self.a.slug,
                "--output",
                str(self.out),
                stdout=stdout,
            )
        total = sum(len(v) for v in self.rows_a.values())
        assert stdout.getvalue().startswith(
            f"{total} row(s) of {len(EXPORTED)} model(s)"
        )
        assert (self.out / "manifest.json").exists()
