"""D38: association accounts become ASSOCIATION_OFFICIALS, not platform coordinators."""

import csv
import importlib
import tempfile
from datetime import date
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import User
from django.db.models.signals import post_delete
from django.test import TestCase
from django.urls import reverse

from access.models import SYSTEM, Grant, RoleAudit
from access.models.grant import audit_removed_grant
from access.service import seed as seeding
from gamedays.models import (
    Association,
    Club,
    League,
    Season,
    SeasonLeagueTeam,
    Team,
)
from officials.models import Official, OfficialLicense, OfficialLicenseHistory


class D38Fixture:
    @classmethod
    def setUpTestData(cls):
        cls.user_one = User.objects.get_or_create(
            pk=seeding.USER_ONE, defaults={"username": "user-one"}
        )[0]
        cls.season = Season.objects.create(name="2031")
        cls.league = League.objects.create(name="Liga")
        cls.team = Team.objects.create(name="T1", description="T1", location="x")
        SeasonLeagueTeam.objects.create(season=cls.season, league=cls.league).teams.add(
            cls.team
        )
        cls.association = Association.objects.create(abbr="AFVX", name="Verband X")
        cls.other_association = Association.objects.create(
            abbr="AFVD2", name="Verband Y"
        )
        cls.association_user = User.objects.create_user("AFVX")
        cls.offd = User.objects.create_user("offd")

    def _write(self, rows):
        return StringIO(",".join(seeding.FIELDS) + "\n" + "\n".join(rows) + "\n")


class D38World(D38Fixture, TestCase):
    # query-assertion-exempt: proposal shape outcome; the proposal cost is pinned in test_seed_roles
    def test_association_account_proposes_association_officials_with_association(self):
        rows = seeding.propose(self.league, self.season)
        by_name = {name: proposal for proposal, name, _team in rows}
        proposal = by_name["AFVX"]
        assert proposal.preset == "ASSOCIATION_OFFICIALS"
        assert proposal.association_id == self.association.pk
        assert proposal.association_label == "AFVX"
        assert proposal.source == "association_account"
        assert proposal.verdict == "grant"
        assert by_name["offd"].preset == "OFFICIALS_COORDINATOR"
        assert by_name["offd"].association_id is None

        with tempfile.TemporaryDirectory() as tmp:
            path = seeding.write_proposal(rows, Path(tmp) / "proposal.csv")
            with path.open(encoding="utf-8") as handle:
                written = list(csv.DictReader(handle))
        row = next(r for r in written if r["username"] == "AFVX")
        assert row["preset"] == "ASSOCIATION_OFFICIALS"
        assert row["association"] == "AFVX"
        assert next(r for r in written if r["username"] == "offd")["association"] == ""

    # query-assertion-exempt: CSV validation outcome; query budgets are pinned in test_seed_roles
    def test_csv_reads_association_by_abbr_or_pk_and_seeds_the_scope(self):
        rows = [
            "AFVX,ASSOCIATION_OFFICIALS,,association_account,association_account,grant,AFVX",
            "offd,OFFICIALS_COORDINATOR,,offd,offd,grant,",
        ]
        handle = self._write(rows)
        read = seeding.read_csv(self.league, handle)
        assert len(read) == 2
        afvx = next(row for row in read if row.user == self.association_user)
        assert afvx.association == self.association
        assert afvx.key()[2] == f"association:{self.association.pk}"
        result = seeding.seed(read)
        assert len(result.created) == 2
        grant = Grant.objects.get(
            user=self.association_user, preset="ASSOCIATION_OFFICIALS"
        )
        assert grant.association == self.association
        assert grant.scope_key == f"association:{self.association.pk}"
        assert RoleAudit.objects.filter(
            subject=self.association_user, source="association_account"
        ).exists()
        # pk in the association column resolves too
        by_pk = seeding.read_csv(
            self.league,
            self._write(
                [
                    f"AFVX,ASSOCIATION_OFFICIALS,,association_account,association_account,grant,{self.association.pk}",
                    "offd,OFFICIALS_COORDINATOR,,offd,offd,grant,",
                ]
            ),
        )
        assert next(
            r for r in by_pk if r.user == self.association_user
        ).association == (self.association)

    # query-assertion-exempt: CSV validation outcome; query budgets are pinned in test_seed_roles
    def test_csv_refuses_missing_or_bad_association_and_shared_admin(self):
        bad = [
            "AFVX,ASSOCIATION_OFFICIALS,,association_account,association_account,grant,NOPE",
            "AFVX,LEAGUE_ADMIN,,named,,grant,AFVX",
            "AFVX,ASSOCIATION_ADMIN,,named,,grant,AFVX",
            "offd,OFFICIALS_COORDINATOR,,offd,offd,grant,",
        ]
        with pytest.raises(seeding.SeedError) as refused:
            seeding.read_csv(self.league, self._write(bad))
        text = str(refused.value)
        assert "ASSOCIATION_OFFICIALS needs an association, not 'NOPE'" in text
        assert "LEAGUE_ADMIN takes no association" in text
        assert (
            "ASSOCIATION_ADMIN holds people.manage; an association account gets "
            "ASSOCIATION_OFFICIALS (D42)"
        ) in text
        assert not Grant.objects.exists()


class D38MigrationTest(D38Fixture, TestCase):
    def setUp(self):
        self.grant, _ = Grant.objects.grant(
            self.association_user, preset="OFFICIALS_COORDINATOR", by=SYSTEM
        )
        self.offd_grant, _ = Grant.objects.grant(
            self.offd, preset="OFFICIALS_COORDINATOR", by=SYSTEM
        )
        self.migration = importlib.import_module(
            "access.migrations.0015_associations_rollout_area"
        )
        self.schema_editor = SimpleNamespace(
            connection=SimpleNamespace(alias="default")
        )

    def migrate(self):
        return self.migration.migrate_association_accounts(
            SimpleNamespace(get_model=lambda app, model: self._model(app, model)),
            self.schema_editor,
        )

    @staticmethod
    def _model(app, model):
        from django.apps import apps

        return apps.get_model(app, model)

    # query-assertion-exempt: migration data step outcome; the migration runs once at deploy
    def test_migration_revokes_platform_and_grants_association_officials_audited(self):
        post_delete.disconnect(
            audit_removed_grant,
            sender=Grant,
            dispatch_uid="access.audit_removed_grant",
        )
        try:
            self.migrate()
        finally:
            post_delete.connect(
                audit_removed_grant,
                sender=Grant,
                dispatch_uid="access.audit_removed_grant",
            )
        assert not Grant.objects.filter(pk=self.grant.pk).exists()
        assert Grant.objects.filter(pk=self.offd_grant.pk).exists()
        moved = Grant.objects.get(
            user=self.association_user, preset="ASSOCIATION_OFFICIALS"
        )
        assert moved.association == self.association
        assert moved.scope_key == f"association:{self.association.pk}"
        audits = list(
            RoleAudit.objects.filter(subject=self.association_user)
            .order_by("pk")
            .values_list(
                "change", "preset_or_action", "scope_key", "source", "actor_id"
            )
        )
        assert audits == [
            ("grant", "OFFICIALS_COORDINATOR", "sys", "", None),
            ("revoke", "OFFICIALS_COORDINATOR", "sys", "", None),
            (
                "grant",
                "ASSOCIATION_OFFICIALS",
                f"association:{self.association.pk}",
                "seed_roles",
                None,
            ),
        ]
        # offd keeps its platform grant and has no new audit row
        assert not Grant.objects.filter(
            user=self.offd, association__isnull=False
        ).exists()
        assert RoleAudit.objects.filter(subject=self.offd).count() == 1
        audit_count = RoleAudit.objects.count()
        self.migrate()
        assert RoleAudit.objects.count() == audit_count

    # query-assertion-exempt: migration data step outcome; an existing association grant is kept
    def test_existing_association_grant_is_not_duplicated(self):
        existing, _ = Grant.objects.grant(
            self.association_user,
            preset="ASSOCIATION_OFFICIALS",
            association=self.association,
            by=SYSTEM,
        )
        post_delete.disconnect(
            audit_removed_grant,
            sender=Grant,
            dispatch_uid="access.audit_removed_grant",
        )
        try:
            self.migrate()
        finally:
            post_delete.connect(
                audit_removed_grant,
                sender=Grant,
                dispatch_uid="access.audit_removed_grant",
            )
        assert not Grant.objects.filter(pk=self.grant.pk).exists()
        assert list(
            Grant.objects.filter(
                user=self.association_user, preset="ASSOCIATION_OFFICIALS"
            ).values_list("pk", flat=True)
        ) == [existing.pk]
        assert (
            RoleAudit.objects.filter(
                subject=self.association_user,
                change=RoleAudit.REVOKE,
                preset_or_action="OFFICIALS_COORDINATOR",
            ).count()
            == 1
        )
        assert (
            RoleAudit.objects.filter(
                subject=self.association_user,
                change=RoleAudit.GRANT,
                preset_or_action="ASSOCIATION_OFFICIALS",
            ).count()
            == 1
        )

    # query-assertion-exempt: A13 officials view outcome after migration; budgets pinned in officials tests
    def test_migrated_account_sees_own_officials_unmasked_other_masked(self):
        licence = OfficialLicense.objects.create(name="F1")
        for association, first, last in (
            (self.association, "Anna", "Muster"),
            (self.other_association, "Emil", "Fremd"),
        ):
            club = Club.objects.create(
                name=f"Club {association.abbr}", association=association
            )
            team = Team.objects.create(
                name=f"Team {association.abbr}",
                description=f"Team {association.abbr}",
                location="x",
                club=club,
                association=association,
            )
            official = Official.objects.create(
                first_name=first,
                last_name=last,
                team=team,
                association=association,
            )
            OfficialLicenseHistory.objects.create(
                official=official, license=licence, created_at=date.today()
            )
        post_delete.disconnect(
            audit_removed_grant,
            sender=Grant,
            dispatch_uid="access.audit_removed_grant",
        )
        try:
            self.migrate()
        finally:
            post_delete.connect(
                audit_removed_grant,
                sender=Grant,
                dispatch_uid="access.audit_removed_grant",
            )
        self.client.force_login(self.association_user)
        own = self.client.get(
            reverse("association-officials", kwargs={"slug": self.association.slug})
        )
        assert own.status_code == 200
        assert own.context["reveals"] is True
        self.assertContains(own, "Anna Muster")
        other = self.client.get(
            reverse(
                "association-officials",
                kwargs={"slug": self.other_association.slug},
            )
        )
        assert other.status_code == 200
        assert other.context["reveals"] is False
        self.assertNotContains(other, "Emil Fremd")
        self.assertContains(other, "F****")
