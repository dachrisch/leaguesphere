"""The platform ``associations`` rollout area (#3557)."""

from django.test import TestCase

from access import actions as catalogue
from access.models import LeagueRollout
from access.service import rollout
from access.tests.world import World
from core.authz import OFF, ON, SHADOW, Actor


class AssociationRolloutAreaTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    # query-assertion-exempt: rollout rule outcomes; the lookup budget is pinned in test_rollout
    def test_platform_area_exists_with_its_sys_row_and_expected_rows(self):
        assert "associations" in catalogue.PLATFORM_AREAS
        assert catalogue.ACTION_AREA["association.manage"] == "associations"
        row = LeagueRollout.objects.get(scope_key="sys", area="associations")
        assert row.league_id is None and row.mode == OFF
        assert (None, "associations") in rollout.expected_rows()
        assert rollout.missing_rows() == []

    # query-assertion-exempt: rollout rule outcome; the lookup budget is pinned in test_rollout
    def test_association_object_follows_the_associations_platform_area(self):
        for mode in (OFF, SHADOW, ON):
            rollout.set_rollout(league="platform", area="associations", mode=mode)
            actor = Actor()
            assert (
                rollout.rollout_mode_for(
                    actor, "association.manage", self.w.association, None
                )
                == mode
            )
            assert (
                rollout.rollout_mode_for(
                    actor, "people.manage", self.w.association, None
                )
                == mode
            )

    # query-assertion-exempt: rollout rule outcome; the lookup budget is pinned in test_rollout
    def test_seed_rows_restores_a_missing_associations_row(self):
        LeagueRollout.objects.filter(scope_key="sys", area="associations").delete()
        assert (None, "associations") in rollout.missing_rows()
        rollout.seed_rows()
        assert rollout.missing_rows() == []
        assert (
            LeagueRollout.objects.get(scope_key="sys", area="associations").mode == OFF
        )
