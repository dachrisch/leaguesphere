"""``seed_roles`` (R2-4, D7, D13, D38, D41, D42) and the seed provenance (D55).

The CSVs here are fixtures built in a temporary directory; real ones hold
usernames and are never committed.
"""

import csv
import datetime
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase

from access import actions as catalogue
from access.management.commands import report_authz_disagreements as report
from access.models import SYSTEM, Grant, LeagueRollout, RoleAudit
from access.policy import DelegationError
from access.service import seed as seeding
from access.service.rollout import expected_rows
from gamedays.models import (
    Association,
    Gameday,
    Gameinfo,
    League,
    Permissions,
    Season,
    SeasonLeagueTeam,
    Team,
    TeamLog,
    UserPermissions,
    UserProfile,
)
from gameevents.models import GameEvent
from passcheck.models import PasscheckVerification
from passcheck.models import Player as FrozenPlayer
from passcheck.models import Playerlist as FrozenPlayerlist
from passcheck.models import PlayerlistTransfer as FrozenPlayerlistTransfer
from roster.models import Player, Playerlist, PlayerlistTransfer

HEADER = "username,preset,team,source,evidence,verdict"


def _gameday(season, league, author):
    return Gameday.objects.create(
        name="gd",
        season=season,
        league=league,
        date=datetime.date(2031, 5, 4),
        start=datetime.time(10),
        author=author,
    )


class World:
    """League A (teams T1, T2) and league B (T3) in season 2031; 2030 is older.

    One account per proposal source, named after it.
    """

    def __init__(self):
        mk_user = lambda name, **kw: User.objects.create_user(name, **kw)
        self.user_one = User.objects.get_or_create(
            pk=seeding.USER_ONE, defaults={"username": "user-one", "is_staff": True}
        )[0]
        self.old = Season.objects.create(name="2030")
        self.season = Season.objects.create(name="2031")
        self.a = League.objects.create(name="Liga A")
        self.b = League.objects.create(name="Liga B")
        mk_team = lambda n: Team.objects.create(name=n, description=n, location="x")
        self.t1, self.t2, self.t3 = mk_team("T1"), mk_team("T2"), mk_team("T3")
        for league, teams in ((self.a, (self.t1, self.t2)), (self.b, (self.t3,))):
            slt = SeasonLeagueTeam.objects.create(season=self.season, league=league)
            slt.teams.add(*teams)
        Association.objects.create(abbr="AFVX", name="Verband")

        self.offd = mk_user("offd")
        self.association = mk_user("AFVX")
        self.team_account = mk_user("T1")
        self.manager = mk_user("manager")
        self.profile_user = mk_user("profile")
        self.author = mk_user("author")
        self.logger = mk_user("logger")
        self.eventer = mk_user("eventer")
        self.approver = mk_user("approver")
        self.checker = mk_user("checker")
        self.staff = mk_user("staff", is_staff=True)
        self.boss = mk_user("boss", is_superuser=True)
        self.outsider = mk_user("outsider")  # league B and 2030 only

        tm = Permissions.objects.create(name="Teammanager")
        profile = UserProfile.objects.create(user=self.manager, team=self.t2)
        UserPermissions.objects.create(permission=tm, user=profile)
        UserProfile.objects.create(user=self.profile_user, team=self.t1)
        # an orphan profile with a "Teammanager" row: its NULL user must not
        # hide every D41 user
        orphan = UserProfile.objects.create(user=None, team=self.t1)
        UserPermissions.objects.create(permission=tm, user=orphan)
        # the team account T1 also has a "Teammanager" row (D42: still no
        # people.manage), and "t2" names team T2 in another case (MySQL _ci)
        own = UserProfile.objects.create(user=self.team_account, team=self.t1)
        UserPermissions.objects.create(permission=tm, user=own)
        self.lower_account = mk_user("t2")

        self.gameday = _gameday(self.season, self.a, self.author)
        # user 1 is Gameday.author's default; a team account authoring one
        # stays a team account
        _gameday(self.season, self.a, self.user_one)
        _gameday(self.season, self.a, self.team_account)
        self.game = Gameinfo.objects.create(
            gameday=self.gameday,
            scheduled=datetime.time(10),
            field=1,
            officials=self.t2,
            gameFinished=datetime.time(12),
        )
        for author in (self.logger, self.team_account, self.user_one):
            TeamLog.objects.create(
                gameinfo=self.game, sequence=1, event="TD", half=1, author=author
            )
        for seq, author in enumerate((self.eventer, None), start=1):
            GameEvent.objects.create(
                game=self.game,
                seq=seq,
                client_id="c",
                client_at=datetime.datetime(
                    2031, 5, 4, 10, tzinfo=datetime.timezone.utc
                ),
                author=author,
                type="score",
                code="TD",
            )
        player = Player.objects.create(person=self._person(), pass_number="1")
        entry = Playerlist.objects.create(team=self.t3, player=player)
        PlayerlistTransfer.objects.create(
            current_team=entry, new_team=self.t1, approved_by=self.approver
        )
        PlayerlistTransfer.objects.create(current_team=entry, new_team=self.t1)
        PasscheckVerification.objects.create(
            user=self.checker, official_name="x", team=self.t1, gameday=self.gameday
        )
        # outside league A's 2031: another league, an older season
        _gameday(self.season, self.b, self.outsider)
        _gameday(self.old, self.a, self.outsider)

    def _person(self):
        from gamedays.models import Person

        return Person.objects.create(first_name="P", last_name="Q")


def _write(rows, header=HEADER):
    handle = StringIO(header + "\n" + "\n".join(rows) + "\n")
    return handle


# --- the preset ---------------------------------------------------------------


class TeamAccountPresetTest(SimpleTestCase):
    def test_is_the_team_manager_without_people_manage(self):
        tm = catalogue.PRESETS["TEAM_MANAGER"]
        account = catalogue.PRESETS["TEAM_ACCOUNT"]
        assert account.actions == tm.actions - {"people.manage"}
        assert account.scope == tm.scope == catalogue.TEAM


# --- propose -------------------------------------------------------------------

# teams, offd, associations, team accounts, Teammanager rows, profile users,
# five activity sources, staff, usernames
PROPOSE_QUERIES = 13


class ProposeTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def propose(self):
        return seeding.propose(self.w.a, self.w.season)

    def by_user(self, rows):
        return {name: (p, team) for p, name, team in rows}

    def test_every_proposal_source_produces_a_row(self):
        with self.assertNumQueries(PROPOSE_QUERIES):
            rows = self.propose()
        sources = {s for proposal, _, _ in rows for s in proposal.sources}
        assert sources == set(seeding.PROPOSED_SOURCES)

    def test_each_source_proposes_its_grant(self):
        with self.assertNumQueries(PROPOSE_QUERIES):
            rows = self.propose()
        found = {
            name: (p.preset, team, p.source, p.verdict)
            for p, name, team in rows
            if p.source != "staff"
        }
        assert found == {
            "offd": ("OFFICIALS_COORDINATOR", "", "offd", "grant"),
            "AFVX": ("OFFICIALS_COORDINATOR", "", "association_account", "grant"),
            "T1": ("TEAM_ACCOUNT", "T1", "team_account", "grant"),
            "t2": ("TEAM_ACCOUNT", "T2", "team_account", "grant"),
            "manager": ("TEAM_MANAGER", "T2", "teammanager_row", "grant"),
            "author": ("LEAGUE_ADMIN", "", "gameday_author", "grant"),
            "logger": ("LEAGUE_ADMIN", "", "teamlog_author", ""),
            "eventer": ("LEAGUE_ADMIN", "", "event_author", ""),
            "approver": ("LEAGUE_ADMIN", "", "transfer_approver", ""),
            "checker": ("LEAGUE_ADMIN", "", "passcheck_user", ""),
            "profile": ("TEAM_MANAGER", "T1", "profile_team", ""),
        }

    def test_a_frozen_transfer_proposes_nobody(self):
        # passcheck's transfers are frozen since R2; the seed reads the roster
        frozen_entry = FrozenPlayerlist.objects.create(
            team=self.w.t3,
            player=FrozenPlayer.objects.create(
                person=self.w._person(), pass_number="2"
            ),
        )
        FrozenPlayerlistTransfer.objects.create(
            current_team=frozen_entry, new_team=self.w.t1, approved_by=self.w.manager
        )
        with self.assertNumQueries(PROPOSE_QUERIES):
            rows = self.propose()
        # the manager's own Teammanager row is the only source a transfer adds on top
        assert [p.sources for p, name, _ in rows if name == "manager"] == [
            ["teammanager_row"]
        ]

    def test_team_accounts_get_no_people_manage(self):
        with self.assertNumQueries(PROPOSE_QUERIES):
            rows = self.propose()
        # T1's own "Teammanager" row, its gameday and its game log propose
        # nothing else: no row of a team account holds people.manage
        for account in ("T1", "t2"):
            held = [(p.preset, p.sources) for p, name, _ in rows if name == account]
            assert held == [("TEAM_ACCOUNT", ["team_account"])], account
        assert "people.manage" not in catalogue.PRESETS["TEAM_ACCOUNT"].actions

    def test_every_staff_user_needs_a_verdict(self):
        with self.assertNumQueries(PROPOSE_QUERIES):
            rows = self.propose()
        staff = {
            name: (p.preset, p.verdict) for p, name, _ in rows if p.source == "staff"
        }
        assert staff == {"staff": ("", ""), "boss": ("", "")}

    def test_user_one_is_never_proposed(self):
        with self.assertNumQueries(PROPOSE_QUERIES):
            rows = self.propose()
        # user 1 is staff, authored a game log and is every default author
        assert all(p.user_id != seeding.USER_ONE for p, _, _ in rows)

    def test_only_the_league_and_season_count(self):
        with self.assertNumQueries(PROPOSE_QUERIES):
            rows = self.propose()
        assert "outsider" not in self.by_user(rows)

    def test_sources_of_one_grant_merge_into_one_row(self):
        TeamLog.objects.create(
            gameinfo=self.w.game, sequence=2, event="TD", half=1, author=self.w.author
        )
        with self.assertNumQueries(PROPOSE_QUERIES):
            rows = self.propose()
        proposal, _ = self.by_user(rows)["author"]
        assert proposal.sources == ["gameday_author", "teamlog_author"]
        assert proposal.source == "gameday_author"

    def test_latest_season_has_a_finished_game(self):
        Season.objects.create(name="2032")  # created, nothing played
        with self.assertNumQueries(1):
            assert seeding.latest_season() == self.w.season

    def test_the_proposal_is_written_outside_the_repo_only(self):
        with self.assertNumQueries(PROPOSE_QUERIES):
            rows = self.propose()
        with self.assertNumQueries(0):
            with pytest.raises(seeding.SeedError, match="inside the repository"):
                seeding.write_proposal(rows, seeding.REPO_ROOT / "proposal.csv")
        assert not (seeding.REPO_ROOT / "proposal.csv").exists()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertNumQueries(0):
                path = seeding.write_proposal(rows, Path(tmp) / "a.csv")
            with path.open(encoding="utf-8") as handle:
                written = list(csv.DictReader(handle))
        assert len(written) == len(rows)
        assert written[0] == {
            "username": "offd",
            "preset": "OFFICIALS_COORDINATOR",
            "team": "",
            "source": "offd",
            "evidence": "offd",
            "verdict": "grant",
        }


# --- seed ----------------------------------------------------------------------

# the CSV's users, the league's teams, every team name (D42), the staff check
READ_QUERIES = 4
# the users' grants, then the SYSTEM_ADMINs
SEED_CHECK_QUERIES = 2
# per new grant: the existing-grant lookup, savepoint, insert, audit, release
PER_GRANT = 5
# D42: one shared-account check per grant that carries people.manage or is a
# TEAM_ACCOUNT (access.models.grant.refuse_shared_people_manage)
D42_CHECK = 1
# the outer transaction
ATOMIC = 2
# per revoke: the stored row, delete, audit
PER_REVOKE = 3

REVIEWED = [
    "boss,SYSTEM_ADMIN,,named,,grant",
    "staff,SYSTEM_ADMIN,,staff,staff,grant",
    "offd,OFFICIALS_COORDINATOR,,offd,offd,grant",
    "T1,TEAM_ACCOUNT,T1,team_account,team_account,grant",
    "manager,TEAM_MANAGER,T2,teammanager_row,teammanager_row,grant",
    "author,LEAGUE_ADMIN,,gameday_author,gameday_author,grant",
    "logger,LEAGUE_ADMIN,,teamlog_author,teamlog_author,skip",
    "profile,,,staff,,skip",
]
GRANTED = 6
PLATFORM_GRANTED = 3  # boss, staff, offd
# every staff account needs a verdict row (B4)
STAFF = ["boss,,,staff,staff,skip", "staff,,,staff,staff,skip"]


class SeedTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def read(self, rows):
        with self.assertNumQueries(READ_QUERIES):
            return seeding.read_csv(self.w.a, _write(rows))

    def held(self):
        return set(Grant.objects.values_list("user__username", "preset", "scope_key"))

    def test_seeds_the_reviewed_grants_and_their_sources(self):
        rows = self.read(REVIEWED)
        staff_before = list(User.objects.order_by("pk").values_list("is_staff"))
        with self.assertNumQueries(
            SEED_CHECK_QUERIES + ATOMIC + GRANTED * PER_GRANT + 5 * D42_CHECK
        ):
            result = seeding.seed(rows)
        a, t1, t2 = self.w.a.pk, self.w.t1.pk, self.w.t2.pk
        assert self.held() == {
            ("boss", "SYSTEM_ADMIN", "sys"),
            ("staff", "SYSTEM_ADMIN", "sys"),
            ("offd", "OFFICIALS_COORDINATOR", "sys"),
            ("T1", "TEAM_ACCOUNT", f"team:{t1}"),
            ("manager", "TEAM_MANAGER", f"team:{t2}"),
            ("author", "LEAGUE_ADMIN", f"league:{a}"),
        }
        assert len(result.created) == GRANTED and result.system_admins == 2
        assert set(
            RoleAudit.objects.values_list(
                "subject__username", "preset_or_action", "source", "actor"
            )
        ) == {
            ("boss", "SYSTEM_ADMIN", "named", None),
            ("staff", "SYSTEM_ADMIN", "staff", None),
            ("offd", "OFFICIALS_COORDINATOR", "offd", None),
            ("T1", "TEAM_ACCOUNT", "team_account", None),
            ("manager", "TEAM_MANAGER", "teammanager_row", None),
            ("author", "LEAGUE_ADMIN", "gameday_author", None),
        }
        # D7: is_staff is neither read for a decision nor written
        assert list(User.objects.order_by("pk").values_list("is_staff")) == (
            staff_before
        )

    def test_is_idempotent(self):
        seeding.seed(self.read(REVIEWED))
        audits = RoleAudit.objects.count()
        rows = self.read(REVIEWED)
        with self.assertNumQueries(SEED_CHECK_QUERIES):
            result = seeding.seed(rows)
        assert result.created == () and len(result.existing) == GRANTED
        assert RoleAudit.objects.count() == audits

    def test_dry_run_writes_nothing(self):
        rows = self.read(REVIEWED)
        with self.assertNumQueries(SEED_CHECK_QUERIES):
            result = seeding.seed(rows, dry_run=True)
        assert len(result.created) == GRANTED
        assert result.system_admins == 2  # the two it would add
        assert not Grant.objects.exists() and not RoleAudit.objects.exists()

    def test_a_row_twice_is_granted_once(self):
        rows = self.read(REVIEWED[:1] * 2 + STAFF)
        with self.assertNumQueries(SEED_CHECK_QUERIES + ATOMIC + PER_GRANT + D42_CHECK):
            result = seeding.seed(rows)
        assert (len(result.created), len(result.existing)) == (1, 1)

    def test_a_team_account_cannot_grant(self):
        seeding.seed(self.read(REVIEWED))
        helper = User.objects.create_user("helper")
        # the existing-grant lookup, the grantor's grants
        with self.assertNumQueries(2):
            with pytest.raises(DelegationError, match="people.manage"):
                Grant.objects.grant(
                    helper, by=self.w.team_account, preset="SCOREKEEPER", team=self.w.t1
                )
        assert not Grant.objects.filter(user=helper).exists()

    def test_other_grant_paths_leave_the_source_empty(self):
        with self.assertNumQueries(5 + D42_CHECK):
            grant, _ = Grant.objects.grant(
                self.w.staff, by=SYSTEM, preset="SYSTEM_ADMIN"
            )
        with self.assertNumQueries(PER_REVOKE):
            Grant.objects.revoke(grant, by=SYSTEM)
        with self.assertNumQueries(4 + D42_CHECK):
            Grant.objects.bulk_create([Grant(user=self.w.boss, preset="SYSTEM_ADMIN")])
        assert set(RoleAudit.objects.values_list("change", "source")) == {
            ("grant", ""),
            ("revoke", ""),
        }

    def test_a_revoke_of_a_seeded_grant_carries_no_source(self):
        seeding.seed(self.read(REVIEWED[:1] + STAFF))
        grant = Grant.objects.get()
        with self.assertNumQueries(PER_REVOKE):
            Grant.objects.revoke(grant, by=SYSTEM)
        assert list(
            RoleAudit.objects.order_by("pk").values_list("change", "source")
        ) == [("grant", "named"), ("revoke", "")]

    def test_revoke_is_the_rollback(self):
        seeding.seed(self.read(REVIEWED))
        # granted by hand: the rollback leaves it
        Grant.objects.grant(
            self.w.logger, by=SYSTEM, preset="LEAGUE_ADMIN", league=self.w.a
        )
        rows = self.read(REVIEWED + ["logger,LEAGUE_ADMIN,,named,,grant"])
        league_rows = GRANTED - PLATFORM_GRANTED
        # the seeded sources, the users' grants, then one revoke each
        with self.assertNumQueries(2 + ATOMIC + league_rows * PER_REVOKE):
            assert seeding.unseed(rows) == league_rows
        # the platform grants every league's CSV shares stay, and the hand-made one
        assert self.held() == {
            ("boss", "SYSTEM_ADMIN", "sys"),
            ("staff", "SYSTEM_ADMIN", "sys"),
            ("offd", "OFFICIALS_COORDINATOR", "sys"),
            ("logger", "LEAGUE_ADMIN", f"league:{self.w.a.pk}"),
        }
        with self.assertNumQueries(2 + ATOMIC + PLATFORM_GRANTED * PER_REVOKE):
            assert seeding.unseed(rows, platform=True) == PLATFORM_GRANTED
        assert self.held() == {("logger", "LEAGUE_ADMIN", f"league:{self.w.a.pk}")}

    def test_every_error_is_reported_and_nothing_is_written(self):
        bad = [
            "nobody,SYSTEM_ADMIN,,named,,grant",
            "user-one,SYSTEM_ADMIN,,named,,grant",
            "boss,KING,,named,,grant",
            "boss,SYSTEM_ADMIN,,guess,,grant",
            "boss,SYSTEM_ADMIN,,named,,",
            "boss,,,staff,,grant",
            "manager,TEAM_MANAGER,T3,named,,grant",
            "manager,TEAM_MANAGER,,named,,grant",
            "author,LEAGUE_ADMIN,T1,named,,grant",
            "boss,SYSTEM_ADMIN,,demo,,grant",
            "T1,TEAM_MANAGER,T1,named,,grant",
            "t2,LEAGUE_ADMIN,,named,,grant",
            "staff,,,staff,,skip",
        ]
        with self.assertNumQueries(READ_QUERIES):
            with pytest.raises(seeding.SeedError) as refused:
                seeding.read_csv(self.w.a, _write(bad))
        assert str(refused.value).splitlines() == [
            "refused, nothing written:",
            "line 2: unknown user 'nobody'",
            "line 3: user 1 is never seeded",
            "line 4: unknown preset 'KING'",
            "line 5: unknown source 'guess'",
            "line 6: verdict must be grant or skip, not ''",
            "line 7: a grant needs a preset",
            "line 8: TEAM_MANAGER needs a team of this league, not 'T3'",
            "line 9: TEAM_MANAGER needs a team of this league, not ''",
            "line 10: LEAGUE_ADMIN takes no team",
            "line 11: unknown source 'demo'",
            "line 12: TEAM_MANAGER holds people.manage; a team account gets "
            "TEAM_ACCOUNT (D42)",
            "line 13: LEAGUE_ADMIN holds people.manage; a team account gets "
            "TEAM_ACCOUNT (D42)",
        ]
        assert not Grant.objects.exists()

    def test_a_staff_account_without_a_row_is_refused(self):
        with self.assertNumQueries(READ_QUERIES):
            with pytest.raises(seeding.SeedError) as refused:
                seeding.read_csv(self.w.a, _write(REVIEWED[2:3]))
        assert str(refused.value).splitlines()[1:] == [
            "staff account 'boss' has no row: give it a verdict",
            "staff account 'staff' has no row: give it a verdict",
        ]

    def test_missing_columns_are_refused(self):
        with self.assertNumQueries(0):
            with pytest.raises(seeding.SeedError, match="missing columns: verdict"):
                seeding.read_csv(
                    self.w.a, _write([], header="username,preset,team,source")
                )


class SeedCommandTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def csv_file(self, rows):
        path = Path(self.tmp.name) / "reviewed.csv"
        path.write_text(HEADER + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
        return str(path)

    def run_command(self, *args):
        out = StringIO()
        call_command("seed_roles", "--league", self.w.a.slug, *args, stdout=out)
        return out.getvalue().strip().splitlines()

    def test_seeds_and_prints_ids_only(self):
        path = self.csv_file(REVIEWED[:1] + STAFF)
        with self.assertNumQueries(
            1 + READ_QUERIES + SEED_CHECK_QUERIES + ATOMIC + 5 + D42_CHECK
        ):
            lines = self.run_command("--csv", path)
        assert lines == [
            f"created user={self.w.boss.pk} SYSTEM_ADMIN sys source=named",
            f"league {self.w.a.slug}: created=1 exists=0; system admins=1",
            "fewer than two SYSTEM_ADMINs: name them in the CSV "
            "(the admin area refuses to go on without two)",
        ]
        assert "boss" not in "\n".join(lines)

    def test_dry_run_and_revoke(self):
        path = self.csv_file(REVIEWED)
        with self.assertNumQueries(1 + READ_QUERIES + SEED_CHECK_QUERIES):
            lines = self.run_command("--csv", path, "--dry-run")
        assert lines[-1] == (
            f"league {self.w.a.slug}: would create=6 exists=0; system admins=2"
        )
        assert not Grant.objects.exists()
        self.run_command("--csv", path)
        league_rows = GRANTED - PLATFORM_GRANTED
        with self.assertNumQueries(
            1 + READ_QUERIES + 2 + ATOMIC + league_rows * PER_REVOKE
        ):
            lines = self.run_command("--csv", path, "--revoke")
        assert lines == [f"league {self.w.a.slug}: revoked=3"]
        with self.assertNumQueries(
            1 + READ_QUERIES + 2 + ATOMIC + PLATFORM_GRANTED * PER_REVOKE
        ):
            lines = self.run_command("--csv", path, "--revoke", "--platform")
        assert lines == [f"league {self.w.a.slug}: revoked=3"]

    def test_a_refused_csv_fails_the_command(self):
        path = self.csv_file(["nobody,SYSTEM_ADMIN,,named,,grant"] + STAFF)
        with self.assertNumQueries(1 + READ_QUERIES):
            with pytest.raises(CommandError, match="unknown user 'nobody'"):
                self.run_command("--csv", path)

    def test_propose_writes_outside_the_repo(self):
        target = Path(self.tmp.name) / "proposal.csv"
        with self.assertNumQueries(1 + 1 + PROPOSE_QUERIES):
            lines = self.run_command("--propose", str(target))
        assert lines == [
            f"league {self.w.a.slug} season {self.w.season.slug}: proposed=13 "
            f"to review=7 -> {target.resolve()}"
        ]
        with self.assertNumQueries(1 + 1 + PROPOSE_QUERIES):
            with pytest.raises(CommandError, match="inside the repository"):
                self.run_command("--propose", str(seeding.REPO_ROOT / "p.csv"))
        with self.assertNumQueries(1 + 1 + PROPOSE_QUERIES):
            self.run_command("--propose", str(target), "--season", self.w.season.slug)

    def test_bad_arguments(self):
        path = self.csv_file([])
        for args, message in (
            (("--propose", "x", "--dry-run"), "go with --csv"),
            (("--csv", path, "--season", "2031"), "--season goes with --propose"),
            (("--csv", path, "--platform"), "--platform goes with --revoke"),
        ):
            with self.assertNumQueries(0):
                with pytest.raises(CommandError, match=message):
                    self.run_command(*args)
        with self.assertNumQueries(1):
            with pytest.raises(CommandError, match="no league 'nope'"):
                call_command("seed_roles", "--league", "nope", "--csv", path)
        with self.assertNumQueries(2):
            with pytest.raises(CommandError, match="no season 'nope'"):
                self.run_command("--propose", "x", "--season", "nope")
        with self.assertNumQueries(1):
            with pytest.raises(CommandError, match="cannot read"):
                self.run_command("--csv", str(Path(self.tmp.name) / "missing.csv"))

    def test_propose_needs_a_finished_season(self):
        Gameinfo.objects.update(gameFinished=None)
        with self.assertNumQueries(2):
            with pytest.raises(CommandError, match="no season with a finished game"):
                self.run_command("--propose", "x")


# --- the report's intended/unintended split (D55) --------------------------------


def _widening(rule, user, league="1", intended="-", area="gamedays"):
    return (
        f"authz shadow disagreement kind=widening intended={intended} rule={rule}"
        f" league={league} area={area} action=gameday.edit legacy=False new=True"
        f" user={user} official=- obj=Gameday:2"
    )


class ReportProvenanceTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        rows = seeding.read_csv(
            cls.w.a, _write(REVIEWED[2:6] + STAFF)  # offd, T1, manager, author
        )
        seeding.seed(rows)
        # granted by hand, not by the seed: the shadow log calls it "D7-author"
        Grant.objects.grant(
            cls.w.logger, by=SYSTEM, preset="LEAGUE_ADMIN", league=cls.w.a
        )

    def run_report(self, lines, *args):
        out = StringIO()
        with mock.patch("sys.stdin", StringIO("\n".join(lines))):
            try:
                call_command("report_authz_disagreements", "-", *args, stdout=out)
            except SystemExit as stop:
                return out.getvalue(), stop.code
        return out.getvalue(), 0

    def split(self, output, area):
        """``[unintended, intended]`` of the area's row (its last columns)."""
        row = next(l for l in output.splitlines() if l.startswith(area + " "))
        return row.split()[-3:-1]

    def status(self, output, area):
        return next(l for l in output.splitlines() if l.startswith(area + " "))

    def test_seeded_widenings_are_intended_by_their_source(self):
        a = self.w.a.pk
        lines = [
            _widening("league:LEAGUE_ADMIN", self.w.author.pk, league=f"{a}"),
            _widening(
                "team:TEAM_ACCOUNT", self.w.team_account.pk, f"{a}", area="scoring"
            ),
            _widening("team:passcheck", self.w.manager.pk, f"{a}", area="rosters"),
        ]
        # the seeded sources, then the seeded teams' leagues
        with self.assertNumQueries(2):
            out, code = self.run_report(lines)
        assert code == 0
        assert self.split(out, "gamedays") == ["0", "1"]
        assert self.split(out, "scoring") == ["0", "1"]
        assert self.split(out, "rosters") == ["0", "1"]
        assert "intended widenings by seed source (source: count):" in out
        for source in ("gameday_author", "team_account", "teammanager_row"):
            assert f"  {source}: 1" in out

    def test_a_grant_the_seed_did_not_make_is_unintended(self):
        line = _widening(
            "league:LEAGUE_ADMIN",
            self.w.logger.pk,
            league=f"{self.w.a.pk}",
            intended="D7-author",
        )
        with self.assertNumQueries(1):
            out, code = self.run_report([line])
        assert code == 1
        assert "FAIL" in self.status(out, "gamedays")
        assert self.split(out, "gamedays") == ["1", "0"]
        # --no-db trusts the log line
        with self.assertNumQueries(0):
            out, code = self.run_report([line], "--no-db")
        assert code == 0

    def test_a_seeded_grant_in_another_league_does_not_count(self):
        line = _widening(
            "league:LEAGUE_ADMIN", self.w.author.pk, league=f"{self.w.b.pk}"
        )
        with self.assertNumQueries(1):
            _, code = self.run_report([line])
        assert code == 1

    def test_a_revoked_seeded_grant_is_unintended(self):
        Grant.objects.revoke(Grant.objects.get(user=self.w.team_account), by=SYSTEM)
        line = _widening("team:TEAM_ACCOUNT", self.w.team_account.pk, f"{self.w.a.pk}")
        with self.assertNumQueries(1):  # nothing seeded is left: no team lookup
            _, code = self.run_report([line])
        assert code == 1

    def test_a_seeded_team_grant_counts_only_in_its_teams_leagues(self):
        # the manager's seeded TEAM_MANAGER(T2) is in league A; TEAM_MANAGER(T3)
        # in league B was added by hand
        Grant.objects.grant(
            self.w.manager, by=SYSTEM, preset="TEAM_MANAGER", team=self.w.t3
        )
        for league, rule, code in (
            (self.w.a, "team:TEAM_MANAGER", 0),
            (self.w.b, "team:TEAM_MANAGER", 1),
            (self.w.b, "team:passcheck", 1),
        ):
            line = _widening(rule, self.w.manager.pk, f"{league.pk}", area="rosters")
            with self.assertNumQueries(2):
                _, exit_code = self.run_report([line])
            assert exit_code == code, (league.name, rule)

    def test_a_mixed_log_judges_each_line_on_its_own(self):
        lines = [
            _widening("sys:OFFICIALS_COORDINATOR", self.w.offd.pk, area="officials"),
            _widening("referee", "-", intended="D30", area="officials"),
            _widening("sys:SYSTEM_ADMIN", "-", area="officials"),
        ]
        with self.assertNumQueries(1):
            out, code = self.run_report(lines)
        assert code == 1
        assert self.split(out, "officials") == ["1", "2"]
        assert "  offd: 1" in out

    def test_rules_without_a_grant_keep_the_log_verdict(self):
        lines = [
            _widening("referee", "-", intended="D30"),
            _widening("author", self.w.logger.pk, intended="D36"),
            _widening("sys:SYSTEM_ADMIN", "-"),  # no user on the line
        ]
        with self.assertNumQueries(0):
            out, code = self.run_report(lines[:2])
        assert code == 0 and self.split(out, "gamedays") == ["0", "2"]
        with self.assertNumQueries(0):
            _, code = self.run_report(lines[2:])
        assert code == 1

    def test_a_log_only_report_counts_a_team_account_widening_as_intended(self):
        from access import shadow

        rule = "team:TEAM_ACCOUNT"
        assert shadow.intended(rule) == "D42"
        line = _widening(rule, self.w.team_account.pk, intended=shadow.intended(rule))
        with self.assertNumQueries(0):
            out, code = self.run_report([line], "--no-db")
        assert code == 0 and self.split(out, "gamedays") == ["0", "1"]

    def test_seeded_sources_reads_the_latest_row_per_grant(self):
        with self.assertNumQueries(1):
            seeded = report.seeded_sources({self.w.author.pk, self.w.logger.pk})
        assert seeded == {
            (self.w.author.pk, "LEAGUE_ADMIN", f"league:{self.w.a.pk}"): (
                "gameday_author"
            )
        }


class SeedDemoTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def test_grants_as_demo_and_fills_the_rollout_rows(self):
        LeagueRollout.objects.all().delete()
        rows = len(expected_rows())  # every league's eight, three platform rows
        specs = [
            {"subject": self.w.boss, "preset": "SYSTEM_ADMIN"},
            {
                "subject": self.w.team_account,
                "preset": "TEAM_ACCOUNT",
                "team": self.w.t1,
            },
        ]
        # leagues, rollout rows, one insert per missing row, then per grant
        with self.assertNumQueries(2 + rows + 2 * PER_GRANT + 2 * D42_CHECK):
            assert seeding.seed_demo(specs) == 2
        assert set(RoleAudit.objects.values_list("source", flat=True)) == {"demo"}
        assert LeagueRollout.objects.count() == rows
        with self.assertNumQueries(2 + 2):  # nothing missing, both grants exist
            assert seeding.seed_demo(specs) == 0
