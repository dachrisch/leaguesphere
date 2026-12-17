"""Characterization pins for gameday_designer's template and Swiss views.

Companion to the existing per-endpoint suites: this file pins the response
shapes, the error branches and the query counts that the N4 BE2 extraction
(service functions + a separate Swiss module) must not change.
"""

from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.core.cache import cache
from rest_framework import status

from gamedays.models import Gameday, Season, League
from gameday_designer.models import ScheduleTemplate
from gameday_designer.views import ScheduleTemplateViewSet
from gameday_designer.service.template_application_service import ApplicationError
from league_manager.constants import MAINTENANCE_CONFIG_CACHE_KEY

# Query-count pins (see the assertions below).
Q_APPLY = 34  # + the apply gate's rollout rows and its gameday (C-87)
Q_APPLY_BAD_PAYLOAD = 2  # the gate's rollout rows before the serializer
Q_APPLY_UNKNOWN_GAMEDAY = 3
Q_APPLY_SERVICE_ERROR = 5
Q_CLONE = 8
Q_CLONE_NAMED = 8
Q_VALIDATE = 2
Q_PREVIEW = 2
Q_USAGE = 3
Q_SAVE = 6  # savepoint, insert, release (+ the pre-existing three)
Q_SAVE_BAD = 0
Q_SAVE_FALLBACK = 6  # the same, with an unknown sharing falling back
Q_SAVE_NON_STAFF = 1  # the rollout rows (R3-8)
Q_SWISS_AUTHOR = 2  # the gameday with its author, the rollout rows (R3-8)


@pytest.fixture(autouse=True)
def _pin_maintenance_cache():
    """Keep the maintenance middleware's config cached and stable.

    Its cache entry has a short TTL, so without this the two
    ``SiteConfiguration`` queries appear or disappear depending on how long
    the surrounding test took — which would make the query-count pins flaky.
    """
    cache.set(MAINTENANCE_CONFIG_CACHE_KEY, {"scope": "off", "patterns": []}, 3600)
    # The database guard caches a successful ``SELECT 1`` for 10 seconds.
    cache.set("db_connection_status", True, 3600)


def _apply_payload(gameday, teams, count=6):
    return {
        "gameday_id": gameday.pk,
        "team_mapping": {f"0_{i}": teams[i].pk for i in range(count)},
    }


@pytest.mark.django_db
class TestApplyCharacterization:
    def test_apply_response_shape_and_query_count(
        self,
        api_client,
        staff_user,
        template_with_slots,
        gameday,
        teams,
        django_assert_num_queries,
    ):
        api_client.force_authenticate(user=staff_user)

        with django_assert_num_queries(Q_APPLY):
            response = api_client.post(
                f"/api/designer/templates/{template_with_slots.pk}/apply/",
                _apply_payload(gameday, teams),
                format="json",
            )

        assert response.status_code == status.HTTP_200_OK
        assert set(response.data) == {"success", "gameinfos_created", "message"}
        assert response.data["success"] is True
        assert response.data["gameinfos_created"] == 2

    def test_apply_missing_gameday_is_a_serializer_400(
        self,
        api_client,
        staff_user,
        template_with_slots,
        teams,
        django_assert_num_queries,
    ):
        api_client.force_authenticate(user=staff_user)

        with django_assert_num_queries(Q_APPLY_BAD_PAYLOAD):
            response = api_client.post(
                f"/api/designer/templates/{template_with_slots.pk}/apply/",
                {"team_mapping": {f"0_{i}": teams[i].pk for i in range(6)}},
                format="json",
            )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "gameday_id" in response.data

    def test_apply_unknown_gameday_is_a_serializer_400(
        self,
        api_client,
        staff_user,
        template_with_slots,
        teams,
        django_assert_num_queries,
    ):
        api_client.force_authenticate(user=staff_user)

        with django_assert_num_queries(Q_APPLY_UNKNOWN_GAMEDAY):
            response = api_client.post(
                f"/api/designer/templates/{template_with_slots.pk}/apply/",
                {
                    "gameday_id": 999999,
                    "team_mapping": {f"0_{i}": teams[i].pk for i in range(6)},
                },
                format="json",
            )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "gameday_id" in response.data

    def test_apply_application_error_is_a_generic_400(
        self,
        api_client,
        staff_user,
        template_with_slots,
        gameday,
        teams,
        django_assert_num_queries,
    ):
        api_client.force_authenticate(user=staff_user)

        with patch(
            "gameday_designer.service.template_application_service."
            "TemplateApplicationService.apply",
            side_effect=ApplicationError("kaputt"),
        ):
            with django_assert_num_queries(Q_APPLY_SERVICE_ERROR):
                response = api_client.post(
                    f"/api/designer/templates/{template_with_slots.pk}/apply/",
                    _apply_payload(gameday, teams),
                    format="json",
                )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data == {"error": "Failed to apply template"}


@pytest.mark.django_db
class TestCloneCharacterization:
    def test_clone_default_name_status_and_shape(
        self, api_client, staff_user, template_with_slots, django_assert_num_queries
    ):
        api_client.force_authenticate(user=staff_user)

        with django_assert_num_queries(Q_CLONE):
            response = api_client.post(
                f"/api/designer/templates/{template_with_slots.pk}/clone/",
                {},
                format="json",
            )

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["name"] == f"Copy of {template_with_slots.name}"
        assert response.data["sharing"] == ScheduleTemplate.SHARING_PRIVATE
        assert ScheduleTemplate.objects.count() == 2

    def test_clone_copies_slots_and_query_count(
        self, api_client, staff_user, template_with_slots, django_assert_num_queries
    ):
        api_client.force_authenticate(user=staff_user)

        with django_assert_num_queries(Q_CLONE_NAMED):
            response = api_client.post(
                f"/api/designer/templates/{template_with_slots.pk}/clone/",
                {"new_name": "Mein Klon"},
                format="json",
            )

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["name"] == "Mein Klon"
        clone = ScheduleTemplate.objects.get(name="Mein Klon")
        assert clone.slots.count() == template_with_slots.slots.count()


@pytest.mark.django_db
class TestReadActionsCharacterization:
    def test_validate_payload(
        self, api_client, staff_user, template_with_slots, django_assert_num_queries
    ):
        api_client.force_authenticate(user=staff_user)

        with django_assert_num_queries(Q_VALIDATE):
            response = api_client.get(
                f"/api/designer/templates/{template_with_slots.pk}/validate/"
            )

        assert response.status_code == status.HTTP_200_OK
        assert set(response.data) == {"is_valid", "errors", "warnings"}
        assert isinstance(response.data["errors"], list)

    def test_preview_payload_and_slot_order(
        self, api_client, staff_user, template_with_slots, django_assert_num_queries
    ):
        api_client.force_authenticate(user=staff_user)

        with django_assert_num_queries(Q_PREVIEW):
            response = api_client.get(
                f"/api/designer/templates/{template_with_slots.pk}/preview/"
            )

        assert response.status_code == status.HTTP_200_OK
        assert set(response.data) == {"slots"}
        orders = [slot["slot_order"] for slot in response.data["slots"]]
        assert orders == sorted(orders)

    def test_usage_payload(
        self, api_client, staff_user, template_with_slots, django_assert_num_queries
    ):
        api_client.force_authenticate(user=staff_user)

        with django_assert_num_queries(Q_USAGE):
            response = api_client.get(
                f"/api/designer/templates/{template_with_slots.pk}/usage/"
            )

        assert response.status_code == status.HTTP_200_OK
        assert set(response.data) == {"applications_count", "recent_applications"}
        assert response.data["applications_count"] == 0


@pytest.mark.django_db
class TestSaveFromDesignerCharacterization:
    @staticmethod
    def _payload(**overrides):
        payload = {
            "name": "Aus dem Designer",
            "num_teams": 6,
            "num_fields": 2,
            "num_groups": 1,
            "game_duration": 70,
            "slots": [{"field": 1, "slot_order": 1, "stage": "Vorrunde"}],
        }
        payload.update(overrides)
        return payload

    def test_success_shape(self, api_client, staff_user, django_assert_num_queries):
        api_client.force_authenticate(user=staff_user)

        with django_assert_num_queries(Q_SAVE):
            response = api_client.post(
                "/api/designer/templates/save-from-designer/",
                self._payload(),
                format="json",
            )

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["name"] == "Aus dem Designer"
        template = ScheduleTemplate.objects.get(name="Aus dem Designer")
        assert template.slots.count() == 1

    def test_missing_required_field(
        self, api_client, staff_user, django_assert_num_queries
    ):
        api_client.force_authenticate(user=staff_user)
        payload = self._payload()
        payload.pop("slots")

        with django_assert_num_queries(Q_SAVE_BAD):
            response = api_client.post(
                "/api/designer/templates/save-from-designer/", payload, format="json"
            )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data == {"error": "Missing required field: slots"}

    def test_unknown_sharing_falls_back_to_private(
        self, api_client, staff_user, django_assert_num_queries
    ):
        api_client.force_authenticate(user=staff_user)

        with django_assert_num_queries(Q_SAVE_FALLBACK):
            response = api_client.post(
                "/api/designer/templates/save-from-designer/",
                self._payload(sharing="nonsense"),
                format="json",
            )

        assert response.status_code == status.HTTP_201_CREATED
        template = ScheduleTemplate.objects.get(name="Aus dem Designer")
        assert template.sharing == ScheduleTemplate.SHARING_PRIVATE

    def test_non_staff_cannot_save_shared(
        self, api_client, association_user, django_assert_num_queries
    ):
        api_client.force_authenticate(user=association_user)

        with django_assert_num_queries(Q_SAVE_NON_STAFF):
            response = api_client.post(
                "/api/designer/templates/save-from-designer/",
                self._payload(sharing=ScheduleTemplate.SHARING_GLOBAL),
                format="json",
            )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data == {
            "error": "Only staff can save templates as association or global."
        }


@pytest.mark.django_db
class TestSwissWriteGateCharacterization:
    def test_author_without_staff_may_set_up(
        self, api_client, django_assert_num_queries
    ):
        """The owner check has a non-staff branch: the author may mutate."""
        season = Season.objects.create(name="2027")
        league = League.objects.create(name="Autor-Liga")
        author = User.objects.create(username="autor")
        gameday = Gameday.objects.create(
            name="Autor Spieltag",
            season=season,
            league=league,
            date="2027-05-01",
            start="09:00",
            format="swiss",
            author=author,
        )
        api_client.force_authenticate(user=author)

        with django_assert_num_queries(Q_SWISS_AUTHOR):
            response = api_client.post(
                f"/api/designer/gamedays/{gameday.pk}/swiss/setup/",
                {
                    "seed_team_ids": [],
                    "rounds": 2,
                    "fields": 1,
                    "game_duration": 30,
                },
                format="json",
            )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        # Reaching serializer validation (not 403) proves the non-staff author
        # branch of the write gate admitted the request.
        assert "seed_team_ids" in response.data


@pytest.mark.django_db
class TestCloneWithUpdateRules:
    def test_clone_copies_update_rules_and_team_rules(
        self, api_client, staff_user, template, django_assert_num_queries
    ):
        from gameday_designer.models import (
            TemplateSlot,
            TemplateUpdateRule,
            TemplateUpdateRuleTeam,
        )

        slot = TemplateSlot.objects.create(
            template=template,
            field=1,
            slot_order=1,
            stage="Finalrunde",
            standing="Finale",
        )
        rule = TemplateUpdateRule.objects.create(
            template=template, slot=slot, pre_finished="Halbfinale"
        )
        TemplateUpdateRuleTeam.objects.create(
            update_rule=rule, role="home", standing="HF1", place=1
        )
        api_client.force_authenticate(user=staff_user)

        with django_assert_num_queries(12):
            response = api_client.post(
                f"/api/designer/templates/{template.pk}/clone/", {}, format="json"
            )

        assert response.status_code == status.HTTP_201_CREATED
        clone = ScheduleTemplate.objects.get(name=f"Copy of {template.name}")
        cloned_rule = clone.update_rules.get()
        assert cloned_rule.pre_finished == "Halbfinale"
        assert cloned_rule.slot.template_id == clone.pk
        # Pinned actual behaviour: the clone aliases ``update_rule`` and saves
        # it with pk=None before reading its team_rules, so the related manager
        # is empty by then and no team rule is copied. Keeping the pin here so
        # the extraction cannot accidentally "fix" (i.e. change) it.
        assert cloned_rule.team_rules.count() == 0


@pytest.mark.django_db
class TestSwissRoundTimesSerializerBranch:
    def test_invalid_serializer_shape_is_a_flattened_400(
        self, api_client, staff_user, django_assert_num_queries
    ):
        season = Season.objects.create(name="2028")
        league = League.objects.create(name="Serializer-Liga")
        gameday = Gameday.objects.create(
            name="Serializer Spieltag",
            season=season,
            league=league,
            date="2028-05-01",
            start="09:00",
            format="swiss",
            author=staff_user,
        )
        api_client.force_authenticate(user=staff_user)

        # the gameday, the rollout rows (R3-8)
        with django_assert_num_queries(2):
            response = api_client.post(
                f"/api/designer/gamedays/{gameday.pk}/swiss/round-times/",
                {"round_start_overrides": "not-a-dict"},
                format="json",
            )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "round_start_overrides" in response.data["error"]


@pytest.mark.django_db
class TestQuerysetBranches:
    def test_anonymous_queryset_is_global_only(self, global_template):
        from types import SimpleNamespace

        from django.contrib.auth.models import AnonymousUser

        view = ScheduleTemplateViewSet()
        view.request = SimpleNamespace(user=AnonymousUser(), query_params={})

        assert list(view.get_queryset()) == [global_template]

    def test_association_query_param_widens_the_queryset(
        self, api_client, association_user, association, django_assert_num_queries
    ):
        ScheduleTemplate.objects.create(
            name="Association Template",
            num_teams=6,
            num_fields=2,
            num_groups=1,
            game_duration=70,
            sharing=ScheduleTemplate.SHARING_ASSOCIATION,
            association=association,
        )
        api_client.force_authenticate(user=association_user)

        # R5-3 adds the `visibility` switch lookup (one cached query: the
        # rollout rows) to the non-staff library query.
        with django_assert_num_queries(4):
            response = api_client.get(
                f"/api/designer/templates/?association={association.pk}"
            )

        assert response.status_code == status.HTTP_200_OK
        names = [t["name"] for t in response.data["results"]]
        assert "Association Template" in names

    def test_sharing_association_filter(
        self, api_client, staff_user, association, django_assert_num_queries
    ):
        ScheduleTemplate.objects.create(
            name="Shared With Association",
            num_teams=6,
            num_fields=2,
            num_groups=1,
            game_duration=70,
            sharing=ScheduleTemplate.SHARING_ASSOCIATION,
            association=association,
        )
        api_client.force_authenticate(user=staff_user)

        with django_assert_num_queries(2):
            response = api_client.get("/api/designer/templates/?sharing=association")

        assert response.status_code == status.HTTP_200_OK
        for template in response.data["results"]:
            assert template["sharing"] == ScheduleTemplate.SHARING_ASSOCIATION


@pytest.mark.django_db
class TestFlattenErrors:
    def test_list_and_dict_fields(self):
        from gameday_designer.views_swiss import _flatten_errors

        assert _flatten_errors({"a": ["one", "two"]}, "fallback") == "a: one; two"
        assert (
            _flatten_errors({"a": {"b": ["one"], "c": ["two"]}}, "fallback")
            == "a: b: one; c: two"
        )
        assert _flatten_errors({}, "fallback") == "fallback"
