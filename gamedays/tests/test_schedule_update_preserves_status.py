"""Concurrent result writes must not be reverted by schedule updates (#3488)."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import TestCase

from gameday_designer.models import (
    ScheduleTemplate,
    TemplateApplication,
    TemplateSlot,
    TemplateUpdateRule,
    TemplateUpdateRuleTeam,
)
from gamedays.management.schedule_update import ScheduleUpdate
from gamedays.models import Gameday, Gameresult, Gameinfo
from gamedays.service.schedule_resolution_service import (
    GamedayScheduleResolutionService,
)
from gamedays.tests.setup_factories.db_setup import DBSetup


class ScheduleUpdateStatusPreservationTest(TestCase):
    # query-assertion-exempt: integration regression for concurrent status preservation; query shape covered by schedule-update tests
    def test_schedule_update_does_not_revert_a_concurrent_finish(self):
        db_setup = DBSetup()
        db_setup.g62_qualify_finished()
        gameday = Gameday.objects.first()
        update = ScheduleUpdate(gameday.pk, gameday.format)
        original = update._update_gameresult
        finished_ids = set()

        def finish_during_update(gi, team_name, is_home):
            original(gi, team_name, is_home)
            # Another game finishing at the same moment flips this row to
            # COMPLETED after schedule_update loaded its stale object.
            Gameinfo.objects.filter(pk=gi.pk).update(status=Gameinfo.STATUS_COMPLETED)
            finished_ids.add(gi.pk)

        with patch.object(
            update, "_update_gameresult", side_effect=finish_during_update
        ):
            update.update()

        self.assertTrue(finished_ids)
        self.assertFalse(
            Gameinfo.objects.filter(pk__in=finished_ids)
            .exclude(status=Gameinfo.STATUS_COMPLETED)
            .exists()
        )

    # query-assertion-exempt: integration regression for concurrent status preservation; query shape covered by schedule-update tests
    def test_resolution_service_does_not_revert_a_concurrent_finish(self):
        db_setup = DBSetup()
        db_setup.g62_finished()
        gameday = Gameday.objects.first()
        template = ScheduleTemplate.objects.create(
            name="Status Preservation", num_teams=6, num_fields=2
        )
        TemplateApplication.objects.create(
            gameday=gameday, template=template, team_mapping={}
        )
        slot = TemplateSlot.objects.create(
            template=template,
            field=1,
            slot_order=1,
            stage="Finalrunde",
            standing="P1",
            home_reference="x",
            away_reference="y",
        )
        rule = TemplateUpdateRule.objects.create(
            template=template, slot=slot, pre_finished="Gruppe 1"
        )
        TemplateUpdateRuleTeam.objects.create(
            update_rule=rule, role="home", standing="Gruppe 1", place=1
        )
        TemplateUpdateRuleTeam.objects.create(
            update_rule=rule, role="away", standing="Gruppe 2", place=1
        )
        TemplateUpdateRuleTeam.objects.create(
            update_rule=rule, role="official", standing="Gruppe 2", place=1
        )
        service = GamedayScheduleResolutionService(gameday.pk)
        target = Gameinfo.objects.get(
            gameday=gameday, field=1, stage="Finalrunde", standing="P1"
        )
        original = service._update_gameresult

        def finish_during_update(gi, team, is_home):
            original(gi, team, is_home)
            Gameinfo.objects.filter(pk=target.pk).update(
                status=Gameinfo.STATUS_COMPLETED
            )

        with patch.object(
            service, "_update_gameresult", side_effect=finish_during_update
        ):
            service.update_participants("Gruppe 1")

        target.refresh_from_db()
        self.assertEqual(target.status, Gameinfo.STATUS_COMPLETED)
        self.assertIsNotNone(target.officials_id)
        results = Gameresult.objects.filter(gameinfo=target, isHome=True)
        self.assertTrue(results.exists())

    # query-assertion-exempt: mocked ORM unit test; no database query is issued
    def test_update_gameresult_leaves_a_matching_team_row_untouched(self):
        service = GamedayScheduleResolutionService.__new__(
            GamedayScheduleResolutionService
        )
        team = SimpleNamespace(pk=1)
        gameinfo = SimpleNamespace(pk=1)
        row = MagicMock(team=team)

        with patch(
            "gamedays.service.schedule_resolution_service.Gameresult"
        ) as gameresult:
            gameresult.objects.get_or_create.return_value = (row, False)
            service._update_gameresult(gameinfo, team, True)

        gameresult.objects.get_or_create.assert_called_once_with(
            gameinfo=gameinfo, isHome=True
        )
        gameresult.objects.filter.assert_not_called()
        row.save.assert_not_called()

    # query-assertion-exempt: mocked ORM unit test; no database query is issued
    def test_update_gameresult_writes_only_the_team_column(self):
        service = GamedayScheduleResolutionService.__new__(
            GamedayScheduleResolutionService
        )
        old_team = SimpleNamespace(pk=1)
        new_team = SimpleNamespace(pk=2)
        gameinfo = SimpleNamespace(pk=1)
        row = MagicMock(pk=5, team=old_team)

        with patch(
            "gamedays.service.schedule_resolution_service.Gameresult"
        ) as gameresult:
            gameresult.objects.get_or_create.return_value = (row, False)
            service._update_gameresult(gameinfo, new_team, False)

        self.assertIs(row.team, new_team)
        gameresult.objects.filter.assert_called_once_with(pk=5)
        update = gameresult.objects.filter.return_value.update
        update.assert_called_once()
        self.assertIs(update.call_args.kwargs["team"], new_team)
        row.save.assert_not_called()
