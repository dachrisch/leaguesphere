"""Association scope on invitations and access requests (#3567)."""

from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from access.models import AccessRequest, Invitation
from access.tests.world import World


class AssociationInvitationRequestTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.user = User.objects.create_user("assoc-invite-user")

    @pytest.mark.django_db
    def test_invitation_and_request_derive_association_scope_key(self):
        invitation = Invitation(
            email="new@example.org",
            preset="ASSOCIATION_MANAGER",
            association=self.w.association,
            created_by=self.user,
        )
        invitation.new_token()
        with self.assertNumQueries(1):
            invitation.save()
        assert invitation.scope_key == f"association:{self.w.association.pk}"
        assert invitation.scope == self.w.association

        request = AccessRequest(
            requester=self.user,
            preset="ASSOCIATION_MANAGER",
            association=self.w.association,
        )
        with self.assertNumQueries(1):
            request.save()
        assert request.scope_key == f"association:{self.w.association.pk}"
        assert request.scope == self.w.association

    @pytest.mark.django_db
    # query-assertion-exempt: branches of the scope property, not a query budget
    def test_scope_property_prefers_club_team_association_and_league(self):
        now = timezone.now()
        common = dict(
            email="scope@example.org",
            preset="ASSOCIATION_MANAGER",
            created_by=self.user,
            expires_at=now + timedelta(days=1),
            token_hash="scope-hash",
        )
        invitation = Invitation.objects.create(
            **{**common, "association": self.w.association}
        )
        assert invitation.scope == self.w.association
        club_invitation = Invitation.objects.create(
            **{
                **common,
                "token_hash": "club-hash",
                "preset": "CLUB_MANAGER",
                "association": None,
                "club": self.w.club_a,
            }
        )
        assert club_invitation.scope == self.w.club_a
        league_invitation = Invitation.objects.create(
            **{
                **common,
                "token_hash": "league-hash",
                "preset": "LEAGUE_ADMIN",
                "association": None,
                "league": self.w.a,
            }
        )
        assert league_invitation.scope == self.w.a

        request = AccessRequest.objects.create(
            requester=self.user,
            preset="ASSOCIATION_MANAGER",
            association=self.w.association,
        )
        assert request.scope == self.w.association
        club_request = AccessRequest.objects.create(
            requester=self.user,
            preset="CLUB_MANAGER",
            club=self.w.club_a,
        )
        assert club_request.scope == self.w.club_a
        league_request = AccessRequest.objects.create(
            requester=self.user,
            preset="LEAGUE_ADMIN",
            league=self.w.a,
        )
        assert league_request.scope == self.w.a

    @pytest.mark.django_db
    # query-assertion-exempt: asserts DB constraints, not a query budget
    def test_invalid_association_shapes_are_rejected_by_constraints(self):
        base = Invitation.objects.model._base_manager
        wrong = (
            dict(
                email="a@example.org",
                preset="ASSOCIATION_MANAGER",
                association=self.w.association,
                scope_key=f"association:{self.w.association.pk + 99}",
                token_hash="bad-hash",
                created_by=self.user,
                expires_at=timezone.now() + timedelta(days=1),
            ),
            dict(
                email="a@example.org",
                preset="TEAM_MANAGER",
                association=self.w.association,
                scope_key=f"association:{self.w.association.pk}",
                token_hash="bad-hash-2",
                created_by=self.user,
                expires_at=timezone.now() + timedelta(days=1),
            ),
            dict(
                email="a@example.org",
                preset="ASSOCIATION_MANAGER",
                association=self.w.association,
                league=self.w.a,
                scope_key=f"association:{self.w.association.pk}",
                token_hash="bad-hash-3",
                created_by=self.user,
                expires_at=timezone.now() + timedelta(days=1),
            ),
        )
        for row in wrong:
            with (
                self.subTest(row=row),
                pytest.raises(IntegrityError),
                transaction.atomic(),
            ):
                base.bulk_create([Invitation(**row)])

        request_base = AccessRequest.objects.model._base_manager
        wrong_requests = (
            dict(
                requester=self.user,
                preset="ASSOCIATION_MANAGER",
                association=self.w.association,
                scope_key=f"association:{self.w.association.pk + 99}",
            ),
            dict(
                requester=self.user,
                preset="TEAM_MANAGER",
                association=self.w.association,
                scope_key=f"association:{self.w.association.pk}",
            ),
            dict(
                requester=self.user,
                preset="ASSOCIATION_MANAGER",
                association=self.w.association,
                club=self.w.club_a,
                scope_key=f"association:{self.w.association.pk}",
            ),
        )
        for row in wrong_requests:
            with (
                self.subTest(row=row),
                pytest.raises(IntegrityError),
                transaction.atomic(),
            ):
                request_base.bulk_create([AccessRequest(**row)])

    @pytest.mark.django_db
    # query-assertion-exempt: cascade outcome, not a query budget
    def test_deleting_association_cascades_invitations_and_requests(self):
        invitation = Invitation.objects.create(
            email="cascade@example.org",
            preset="ASSOCIATION_MANAGER",
            association=self.w.association,
            created_by=self.user,
            expires_at=timezone.now() + timedelta(days=1),
            token_hash="cascade-hash",
        )
        request = AccessRequest.objects.create(
            requester=self.user,
            preset="ASSOCIATION_MANAGER",
            association=self.w.association,
        )
        self.w.association.delete()
        assert not Invitation.objects.filter(pk=invitation.pk).exists()
        assert not AccessRequest.objects.filter(pk=request.pk).exists()
