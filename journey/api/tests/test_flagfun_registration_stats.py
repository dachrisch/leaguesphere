import json
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from access.service.rollout import set_rollout
from access.tests.world import World
from gamedays.models import Association, FlagFunEvent
from gamedays.service.club_visibility import public_teams
from gamedays.tests.setup_factories.factories import TeamFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

URL = "/api/journey/flagfun-registration-stats/"


def _event(
    *,
    action,
    outcome="success",
    reason="",
    metadata=None,
    actor_user=None,
    days_ago=0,
):
    event = FlagFunEvent.objects.create(
        action=action,
        outcome=outcome,
        reason=reason,
        metadata=metadata if metadata is not None else {},
        actor_user=actor_user,
    )
    if days_ago:
        FlagFunEvent.objects.filter(pk=event.pk).update(
            created_at=timezone.now() - timedelta(days=days_ago)
        )
    return event


class FlagFunRegistrationStatsTest(TestCase):
    def setUp(self):
        pin_request_path_caches()
        self.staff = User.objects.create_user("flagfun-stats-staff", is_staff=True)
        self.client = APIClient()
        self.client.force_authenticate(self.staff)

    # query-assertion-exempt: permission semantics; query counts are asserted in the reporting tests
    def test_staff_with_legacy_fallback_reads_stats(self):
        assert self.client.get(URL).status_code == 200

    # query-assertion-exempt: permission semantics; query counts are asserted in the reporting tests
    def test_regular_user_is_refused_with_staff_legacy_fallback(self):
        self.client.force_authenticate(
            User.objects.create_user("flagfun-stats-regular")
        )

        assert self.client.get(URL).status_code == 403

    # query-assertion-exempt: permission semantics; query counts are asserted in the reporting tests
    def test_platform_switch_requires_analytics_read_and_staff_fallback_is_off(self):
        world = World()
        sysadmin = world.user_with("flagfun-stats-sa", preset="SYSTEM_ADMIN").user
        reader = world.user_with("flagfun-stats-reader", action="analytics.read").user
        set_rollout(league="platform", area="misc", mode="on")

        assert self.client.get(URL).status_code == 403

        self.client.force_authenticate(reader)
        assert self.client.get(URL).status_code == 200

        self.client.force_authenticate(sysadmin)
        assert self.client.get(URL).status_code == 200

    # query-assertion-exempt: permission semantics; query counts are asserted in the reporting tests
    def test_anonymous_is_refused(self):
        self.client.force_authenticate(None)
        assert self.client.get(URL).status_code in (401, 403)

    def test_empty_data_returns_zero_filled_windows(self):
        with self.assertNumQueries(4):
            response = self.client.get(URL)

        assert response.status_code == 200
        data = response.json()
        assert data["eligible_teams"] == 0
        assert set(data["windows"]) == {"7", "30", "90"}
        for window in data["windows"].values():
            assert window["events"] == {
                "created": 0,
                "edited": 0,
                "withdrawn": 0,
                "blocked": 0,
                "distinct_teams": 0,
                "distinct_submitters": 0,
            }
            assert window["withdrawal_rate"] == 0.0
            assert window["adoption"] == {
                "teams_adopted": 0,
                "eligible_teams": 0,
                "adoption_rate": 0.0,
            }
            assert window["name_kinds"] == {
                "exact_existing": 0,
                "variant_existing": 0,
                "new": 0,
            }
            assert window["variant_rate"] == 0.0
            assert window["new_rate"] == 0.0
            assert window["free_text"] == {
                "additional_teams_known": 0,
                "additional_teams_free_text": 0,
                "additional_referees_known": 0,
                "additional_referees_free_text": 0,
                "free_text_share": 0.0,
            }
            assert window["lead_time"] == {
                "average_lead_days": 0.0,
                "median_lead_days": None,
            }
            assert window["by_association"] == []

    # query-assertion-exempt: window parsing/validation; query counts are asserted in the reporting tests
    def test_subset_of_windows_and_invalid_days(self):
        response = self.client.get(URL, {"days": "30"})
        assert response.status_code == 200
        assert set(response.json()["windows"]) == {"30"}

        for bad in ("12", "abc", ","):
            assert self.client.get(URL, {"days": bad}).status_code == 400

    def test_counts_metrics_rates_and_per_association_breakdown(self):
        for index in range(5):
            TeamFactory(
                name=f"Stats Team {index}",
                description=f"Stats Team {index} description",
            )
        TeamFactory(name="Dummy Stats", description="Dummy Stats", location="dummy")
        association_a = Association.objects.create(abbr="AL", name="Alpha Association")
        association_b = Association.objects.create(abbr="BE", name="Beta Association")
        user_one = User.objects.create_user("flagfun-stats-one")
        user_two = User.objects.create_user("flagfun-stats-two")

        _event(
            action="created",
            actor_user=user_one,
            days_ago=1,
            metadata={
                "association_id": association_a.pk,
                "team_id": 101,
                "is_international": True,
                "additional_teams_known": 1,
                "additional_teams_free_text": 1,
                "additional_referees_known": 1,
                "additional_referees_free_text": 1,
                "lead_days": 10,
                "name_kind": "new",
                "actor_role": "team",
            },
        )
        _event(
            action="created",
            actor_user=user_two,
            days_ago=2,
            metadata={
                "association_id": association_a.pk,
                "team_id": 102,
                "additional_teams_known": 2,
                "additional_referees_known": 1,
                "lead_days": 20,
                "name_kind": "variant_existing",
                "actor_role": "team",
            },
        )
        _event(
            action="created",
            actor_user=user_one,
            days_ago=3,
            metadata={
                "association_id": association_b.pk,
                "team_id": 103,
                "additional_teams_free_text": 2,
                "lead_days": 30,
                "name_kind": "exact_existing",
                "actor_role": "association",
            },
        )
        _event(
            action="edited",
            actor_user=user_one,
            days_ago=4,
            metadata={
                "association_id": association_a.pk,
                "team_id": 101,
                "changed_fields": ["comment"],
            },
        )
        _event(
            action="withdrawn",
            actor_user=user_two,
            days_ago=5,
            metadata={
                "association_id": association_a.pk,
                "team_id": 102,
                "name_kind": "variant_existing",
            },
        )
        _event(
            action="created",
            outcome="blocked",
            reason="not_allowed",
            actor_user=user_two,
            days_ago=1,
            metadata={"team_id": 104},
        )
        # Non-dict metadata and unknown actions/outcomes are ignored safely.
        _event(action="edited", days_ago=1, metadata=[])
        _event(action="other", days_ago=1, metadata={"team_id": "not-an-int"})
        _event(action="created", outcome="skipped", days_ago=1, metadata={})
        _event(
            action="created",
            actor_user=User.objects.create_user("flagfun-stats-three"),
            days_ago=20,
            metadata={
                "association_id": association_b.pk,
                "team_id": 201,
                "lead_days": 30,
                "name_kind": "new",
            },
        )
        _event(
            action="created",
            actor_user=user_one,
            days_ago=60,
            metadata={
                "association_id": association_a.pk,
                "team_id": 301,
                "lead_days": 40,
                "name_kind": "new",
            },
        )
        _event(
            action="created",
            actor_user=user_one,
            days_ago=120,
            metadata={
                "association_id": association_a.pk,
                "team_id": 401,
                "lead_days": 1,
                "name_kind": "new",
            },
        )

        assert public_teams().count() == 5
        with self.assertNumQueries(4):
            response = self.client.get(URL, {"days": "7,30,90"})

        assert response.status_code == 200
        data = response.json()
        assert data["eligible_teams"] == 5

        seven = data["windows"]["7"]
        assert seven["events"] == {
            "created": 3,
            "edited": 2,
            "withdrawn": 1,
            "blocked": 1,
            "distinct_teams": 4,
            "distinct_submitters": 2,
        }
        assert seven["withdrawal_rate"] == 33.3
        assert seven["adoption"] == {
            "teams_adopted": 3,
            "eligible_teams": 5,
            "adoption_rate": 60.0,
        }
        assert seven["name_kinds"] == {
            "exact_existing": 1,
            "variant_existing": 1,
            "new": 1,
        }
        assert seven["variant_rate"] == 33.3
        assert seven["new_rate"] == 33.3
        assert seven["free_text"] == {
            "additional_teams_known": 3,
            "additional_teams_free_text": 3,
            "additional_referees_known": 2,
            "additional_referees_free_text": 1,
            "free_text_share": 44.4,
        }
        assert seven["lead_time"] == {
            "average_lead_days": 20.0,
            "median_lead_days": 20.0,
        }
        assert seven["by_association"] == [
            {
                "association_id": association_a.pk,
                "abbr": "AL",
                "name": "Alpha Association",
                "created": 2,
                "edited": 1,
                "withdrawn": 1,
                "teams": 2,
                "withdrawal_rate": 50.0,
            },
            {
                "association_id": association_b.pk,
                "abbr": "BE",
                "name": "Beta Association",
                "created": 1,
                "edited": 0,
                "withdrawn": 0,
                "teams": 1,
                "withdrawal_rate": 0.0,
            },
        ]

        thirty = data["windows"]["30"]
        assert thirty["events"]["created"] == 4
        assert thirty["events"]["edited"] == 2
        assert thirty["events"]["withdrawn"] == 1
        assert thirty["events"]["blocked"] == 1
        assert thirty["events"]["distinct_teams"] == 5
        assert thirty["events"]["distinct_submitters"] == 3
        assert thirty["withdrawal_rate"] == 25.0
        assert thirty["adoption"] == {
            "teams_adopted": 4,
            "eligible_teams": 5,
            "adoption_rate": 80.0,
        }
        assert thirty["name_kinds"] == {
            "exact_existing": 1,
            "variant_existing": 1,
            "new": 2,
        }
        assert thirty["variant_rate"] == 25.0
        assert thirty["new_rate"] == 50.0
        assert thirty["lead_time"] == {
            "average_lead_days": 22.5,
            "median_lead_days": 25.0,
        }
        assert thirty["by_association"][0]["created"] == 2
        assert thirty["by_association"][1]["created"] == 2
        assert thirty["by_association"][1]["teams"] == 2

        ninety = data["windows"]["90"]
        assert ninety["events"]["created"] == 5
        assert ninety["events"]["withdrawn"] == 1
        assert ninety["events"]["distinct_teams"] == 6
        assert ninety["adoption"] == {
            "teams_adopted": 5,
            "eligible_teams": 5,
            "adoption_rate": 100.0,
        }
        assert ninety["name_kinds"] == {
            "exact_existing": 1,
            "variant_existing": 1,
            "new": 3,
        }
        assert ninety["variant_rate"] == 20.0
        assert ninety["new_rate"] == 60.0
        assert ninety["lead_time"] == {
            "average_lead_days": 26.0,
            "median_lead_days": 30.0,
        }
        assert ninety["by_association"][0]["created"] == 3
        assert ninety["by_association"][0]["teams"] == 3

    def test_created_event_without_metadata_keeps_counts_but_skips_quality(self):
        association = Association.objects.create(abbr="NO", name="No Metadata")
        _event(
            action="created",
            metadata={"association_id": association.pk},
        )
        _event(action="created", metadata={})
        _event(action="withdrawn", metadata={})

        with self.assertNumQueries(4):
            response = self.client.get(URL, {"days": "7"})

        window = response.json()["windows"]["7"]
        assert window["events"]["created"] == 2
        assert window["events"]["withdrawn"] == 1
        assert window["events"]["distinct_teams"] == 0
        assert window["adoption"]["teams_adopted"] == 0
        assert window["name_kinds"] == {
            "exact_existing": 0,
            "variant_existing": 0,
            "new": 0,
        }
        assert window["lead_time"] == {
            "average_lead_days": 0.0,
            "median_lead_days": None,
        }
        assert window["by_association"] == [
            {
                "association_id": association.pk,
                "abbr": "NO",
                "name": "No Metadata",
                "created": 1,
                "edited": 0,
                "withdrawn": 0,
                "teams": 0,
                "withdrawal_rate": 0.0,
            }
        ]

    def test_unknown_association_id_falls_back_to_blank_label(self):
        _event(
            action="created",
            metadata={"association_id": 987654, "team_id": 1},
        )

        with self.assertNumQueries(4):
            response = self.client.get(URL, {"days": "7"})

        assert response.json()["windows"]["7"]["by_association"] == [
            {
                "association_id": 987654,
                "abbr": "",
                "name": "",
                "created": 1,
                "edited": 0,
                "withdrawn": 0,
                "teams": 1,
                "withdrawal_rate": 0.0,
            }
        ]

    def test_privacy_sensitive_values_are_never_returned(self):
        _event(
            action="created",
            actor_user=self.staff,
            metadata={
                "association_id": 1,
                "team_id": 2,
                "name_kind": "new",
                # Unknown keys are ignored by the aggregation.
                "tournament_name": "Secret Cup",
                "comment": "secret comment",
                "contact_name": "Secret Person",
                "team_name": "Secret Team",
                "free_text_name": "Guest FC",
            },
        )

        with self.assertNumQueries(4):
            response = self.client.get(URL)

        payload = json.dumps(response.json())
        for secret in (
            "Secret Cup",
            "secret comment",
            "Secret Person",
            "Secret Team",
            "Guest FC",
        ):
            assert secret not in payload

    def test_query_count_is_flat_with_event_volume(self):
        def create_events(count):
            for _ in range(count):
                _event(
                    action="created",
                    actor_user=self.staff,
                    metadata={
                        "association_id": 1,
                        "team_id": 7,
                        "name_kind": "new",
                        "additional_teams_free_text": 1,
                        "lead_days": 12,
                    },
                )

        create_events(2)
        with self.assertNumQueries(4):
            first = self.client.get(URL)
        assert first.status_code == 200

        create_events(40)
        with self.assertNumQueries(4):
            second = self.client.get(URL)
        assert second.status_code == 200
