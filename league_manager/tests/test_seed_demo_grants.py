"""The demo seeds write grants and rollout rows too (R2-4, regression check §2)."""

from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings

from access import actions as catalogue
from access.models import Grant, LeagueRollout, RoleAudit
from access.service.rollout import expected_rows
from gamedays.models import League, Team
from league_manager.management.commands.seed_scorecard_demo import DEMO_LEAGUE


def _held():
    """The preset grants (single actions are checked on their own)."""
    return set(
        Grant.objects.filter(preset__isnull=False).values_list(
            "user__username", "preset", "league_id", "team_id"
        )
    )


class SeedScorecardDemoGrantsTest(TestCase):
    # query-assertion-exempt: a whole demo seed; seed_demo's own queries are asserted in access/tests/test_seed_roles.py
    def test_the_demo_user_is_a_team_account_running_the_league(self):
        call_command("seed_scorecard_demo", stdout=StringIO())
        league = League.objects.get(name=DEMO_LEAGUE)
        crew = Team.objects.get(name="scorecard-test")
        assert _held() == {("scorecard-test", "TEAM_ACCOUNT", None, crew.pk)}
        # a league admin's actions one by one, never people.manage (D42)
        actions = set(
            Grant.objects.filter(league=league).values_list("action", flat=True)
        )
        assert actions == catalogue.PRESETS["LEAGUE_ADMIN"].actions - {"people.manage"}
        assert set(RoleAudit.objects.values_list("source", flat=True)) == {"demo"}
        assert LeagueRollout.objects.count() == len(expected_rows())
        assert set(LeagueRollout.objects.values_list("mode", flat=True)) == {"off"}
        # the team account cannot hand out grants (D42)
        assert "people.manage" not in catalogue.PRESETS["TEAM_ACCOUNT"].actions

    # query-assertion-exempt: a whole demo seed run twice; the grant writes are asserted in access/tests/test_seed_roles.py
    def test_reseeding_adds_no_grant(self):
        # runs cleanly twice under the kernel's D42 rule (idempotent)
        call_command("seed_scorecard_demo", stdout=StringIO())
        audits, grants = RoleAudit.objects.count(), Grant.objects.count()
        call_command("seed_scorecard_demo", stdout=StringIO())
        assert (RoleAudit.objects.count(), Grant.objects.count()) == (audits, grants)


@override_settings(DEMO_MODE=True)
class SeedDemoDataGrantsTest(TestCase):
    # query-assertion-exempt: a whole demo seed; seed_demo's own queries are asserted in access/tests/test_seed_roles.py
    def test_admin_and_manager_get_grants_and_every_league_its_rollout_rows(self):
        out = StringIO()
        call_command("seed_demo_data", stdout=out)
        first = Team.objects.get(name="Phoenix United")
        assert _held() == {
            ("admin@demo.local", "SYSTEM_ADMIN", None, None),
            ("manager@demo.local", "TEAM_MANAGER", None, first.pk),
        }
        assert set(RoleAudit.objects.values_list("source", flat=True)) == {"demo"}
        assert LeagueRollout.objects.count() == len(expected_rows())
        assert "✓ Created 2 demo grants and the rollout rows" in out.getvalue()
        # is_staff stays as the seed set it (D7)
        assert list(
            User.objects.filter(username__endswith="@demo.local")
            .order_by("username")
            .values_list("username", "is_staff")
        ) == [
            ("admin@demo.local", True),
            ("manager@demo.local", False),
            ("referee@demo.local", False),
            ("user@demo.local", False),
        ]

    # query-assertion-exempt: whole demo seed with the live game command stubbed; the main seed test covers the rows
    def test_seed_completes_when_the_live_game_teams_are_absent(self):
        out = StringIO()
        with patch("league_manager.management.commands.seed_demo_data.call_command"):
            call_command("seed_demo_data", stdout=out)
        assert "Demo data seeding completed successfully" in out.getvalue()
