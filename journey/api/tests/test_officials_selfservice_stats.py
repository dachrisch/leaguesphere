from datetime import date, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from access.service.rollout import set_rollout
from access.tests.world import World
from gamedays.models import Association
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameOfficialFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.models import OfficialExternalGames, OfficialSelfServiceEvent
from officials.tests.setup_factories.factories_officials import OfficialFactory

URL = "/api/journey/officials-selfservice-stats/"


def _event(
    official,
    *,
    action,
    outcome="success",
    role="self",
    reason="",
    metadata=None,
    days_ago=0,
):
    event = OfficialSelfServiceEvent.objects.create(
        official=official,
        role=role,
        action=action,
        outcome=outcome,
        reason=reason,
        metadata=metadata or {},
    )
    if days_ago:
        OfficialSelfServiceEvent.objects.filter(pk=event.pk).update(
            created_at=timezone.now() - timedelta(days=days_ago)
        )
    return event


class OfficialsSelfServiceStatsTest(TestCase):
    def setUp(self):
        pin_request_path_caches()
        self.team = TeamFactory(name="Stats Team")
        self.official = OfficialFactory(
            first_name="Max", last_name="Mustermann", team=self.team
        )
        self.other = OfficialFactory(
            first_name="Erika", last_name="Musterfrau", team=self.team
        )
        self.staff = User.objects.create_user("stats-staff", is_staff=True)
        self.client = APIClient()
        self.client.force_authenticate(self.staff)

    # query-assertion-exempt: aggregate semantics; test_query_count_is_flat_with_event_volume asserts the fixed query count
    # query-assertion-exempt: aggregate semantics; test_query_count_is_flat_with_event_volume asserts the fixed query count
    def test_staff_with_legacy_fallback_reads_stats(self):
        response = self.client.get(URL)

        assert response.status_code == 200

    # query-assertion-exempt: aggregate semantics; test_query_count_is_flat_with_event_volume asserts the fixed query count
    def test_regular_user_is_refused_with_staff_legacy_fallback(self):
        self.client.force_authenticate(User.objects.create_user("stats-regular"))

        assert self.client.get(URL).status_code == 403

    # query-assertion-exempt: aggregate semantics; test_query_count_is_flat_with_event_volume asserts the fixed query count
    def test_platform_switch_requires_analytics_read_and_staff_fallback_is_off(self):
        world = World()
        sysadmin = world.user_with("stats-sa", preset="SYSTEM_ADMIN").user
        reader = world.user_with("stats-reader", action="analytics.read").user
        set_rollout(league="platform", area="misc", mode="on")

        staff_response = self.client.get(URL)
        assert staff_response.status_code == 403

        self.client.force_authenticate(reader)
        assert self.client.get(URL).status_code == 200

        self.client.force_authenticate(sysadmin)
        assert self.client.get(URL).status_code == 200

    # query-assertion-exempt: aggregate semantics; test_query_count_is_flat_with_event_volume asserts the fixed query count
    def test_anonymous_is_refused(self):
        self.client.force_authenticate(None)
        assert self.client.get(URL).status_code in (401, 403)

    # query-assertion-exempt: aggregate semantics; test_query_count_is_flat_with_event_volume asserts the fixed query count
    def test_empty_data_returns_zero_filled_windows_and_gauges(self):
        response = self.client.get(URL)

        assert response.status_code == 200
        data = response.json()
        assert data["season"] == date.today().year
        assert data["eligible_officials"] == 0
        assert data["open_unassigned_rows"] == 0
        assert set(data["windows"]) == {"7", "30", "90"}
        window = data["windows"]["7"]
        assert window["sign_ins"] == {"count": 0, "officials": 0}
        assert window["reach"] == 0
        assert window["active_self_service_officials"] == 0
        assert window["activation_rate"] == 0.0
        assert window["reach_to_write_conversion"] == 0.0
        assert window["claims"] == {
            "unassigned": {"self": 0, "on_behalf": 0},
            "mapped": {"self": 0, "on_behalf": 0},
        }
        assert window["assignments_added"] == {"self": 0, "on_behalf": 0}
        assert window["external_games"]["added_rows"] == {
            "self": 0,
            "on_behalf": 0,
        }
        assert window["external_games"]["multi_add_submissions"] == {
            "self": 0,
            "on_behalf": 0,
        }
        assert window["external_games"]["edited"] == {"self": 0, "on_behalf": 0}
        assert window["external_games"]["deleted"] == {"self": 0, "on_behalf": 0}
        assert window["dffl_cleared"] == {"self": 0, "on_behalf": 0}
        assert window["owner_handled_share"] == 0.0
        assert window["on_behalf_actions"]["claim"] == 0
        assert window["blocked"]["claim"]["success"] == 0
        assert window["blocked"]["claim"]["blocked"] == 0
        assert window["blocked"]["claim"]["rate"] == 0.0
        assert window["blocked"]["claim"]["reasons"]["name_mismatch"] == 0
        assert window["blocked"]["login"]["reasons"]["invalid_credentials"] == 0

    # query-assertion-exempt: aggregate semantics; test_query_count_is_flat_with_event_volume asserts the fixed query count
    def test_counts_metrics_splits_and_rates(self):
        # Sign-in, then two owner writes and one on-behalf write inside 7 days.
        _event(self.official, action="login")
        _event(
            self.official,
            action="claim",
            metadata={"row_kind": "unassigned"},
        )
        _event(
            self.official,
            action="add_assignment",
        )
        _event(
            self.other,
            action="claim",
            role="on_behalf",
            metadata={"row_kind": "mapped"},
        )
        _event(
            self.official,
            action="external_add",
            metadata={"rows": 3},
        )
        _event(
            self.official,
            action="external_add",
            metadata={"rows": 1},
        )
        _event(self.other, action="external_edit", role="on_behalf")
        _event(self.official, action="external_delete")
        _event(self.official, action="dffl_clear")
        _event(
            self.official,
            action="claim",
            outcome="blocked",
            reason="name_mismatch",
            metadata={"row_kind": "unassigned"},
        )
        _event(
            None,
            action="login",
            outcome="blocked",
            reason="invalid_credentials",
        )
        # Season denominator: two eligible officials in the current year.
        gameday = GamedayFactory(date=date(date.today().year, 5, 1))
        gameinfo = GameinfoFactory(gameday=gameday)
        GameOfficialFactory(gameinfo=gameinfo, official=self.official)
        GameOfficialFactory(gameinfo=gameinfo, official=self.other)
        GameOfficialFactory(
            gameinfo=gameinfo, official=self.other, position="Scorecard Judge"
        )

        response = self.client.get(URL)
        assert response.status_code == 200
        data = response.json()
        assert data["eligible_officials"] == 2
        window = data["windows"]["7"]
        assert window["sign_ins"] == {"count": 1, "officials": 1}
        assert window["reach"] == 1
        assert window["active_self_service_officials"] == 1
        assert window["activation_rate"] == 50.0
        assert window["reach_to_write_conversion"] == 100.0
        assert window["owner_handled_share"] == 75.0
        assert window["claims"] == {
            "unassigned": {"self": 1, "on_behalf": 0},
            "mapped": {"self": 0, "on_behalf": 1},
        }
        assert window["assignments_added"] == {"self": 1, "on_behalf": 0}
        assert window["external_games"]["added_rows"] == {
            "self": 4,
            "on_behalf": 0,
        }
        assert window["external_games"]["multi_add_submissions"] == {
            "self": 1,
            "on_behalf": 0,
        }
        assert window["external_games"]["edited"] == {"self": 0, "on_behalf": 1}
        assert window["external_games"]["deleted"] == {"self": 1, "on_behalf": 0}
        assert window["dffl_cleared"] == {"self": 1, "on_behalf": 0}
        assert window["on_behalf_actions"]["claim"] == 1
        assert window["on_behalf_actions"]["external_edit"] == 1
        assert window["blocked"]["claim"] == {
            "success": 2,
            "blocked": 1,
            "rate": 33.3,
            "reasons": {"name_mismatch": 1, "row_changed": 0},
        }
        assert window["blocked"]["login"] == {
            "success": 1,
            "blocked": 1,
            "rate": 50.0,
            "reasons": {
                "invalid_credentials": 1,
                "no_official": 0,
                "moodle_unavailable": 0,
            },
        }

    # query-assertion-exempt: aggregate semantics; test_query_count_is_flat_with_event_volume asserts the fixed query count
    def test_rolling_windows_filter_old_events(self):
        _event(self.official, action="login", days_ago=20)
        _event(self.official, action="login", days_ago=60)

        response = self.client.get(URL, {"days": "7,30,90"})
        data = response.json()
        assert data["windows"]["7"]["sign_ins"]["count"] == 0
        assert data["windows"]["30"]["sign_ins"]["count"] == 1
        assert data["windows"]["90"]["sign_ins"]["count"] == 2

    # query-assertion-exempt: aggregate semantics; test_query_count_is_flat_with_event_volume asserts the fixed query count
    def test_subset_of_windows_and_invalid_days(self):
        response = self.client.get(URL, {"days": "30"})
        assert response.status_code == 200
        assert set(response.json()["windows"]) == {"30"}

        invalid = self.client.get(URL, {"days": "12"})
        assert invalid.status_code == 400
        invalid_text = self.client.get(URL, {"days": "abc"})
        assert invalid_text.status_code == 400

        invalid_season = self.client.get(URL, {"season": "not-a-year"})
        assert invalid_season.status_code == 400

    # query-assertion-exempt: aggregate semantics; test_query_count_is_flat_with_event_volume asserts the fixed query count
    def test_season_gauges_exclude_scorecard_judge_and_other_years(self):
        this_year = date.today().year
        gameday = GamedayFactory(date=date(this_year, 5, 1))
        gameinfo = GameinfoFactory(gameday=gameday)
        GameOfficialFactory(gameinfo=gameinfo, official=None, position="Referee")
        GameOfficialFactory(
            gameinfo=gameinfo, official=None, position="Scorecard Judge"
        )
        old_gameday = GamedayFactory(date=date(this_year - 1, 5, 1))
        old_game = GameinfoFactory(gameday=old_gameday)
        GameOfficialFactory(gameinfo=old_game, official=None, position="Referee")

        association, _ = Association.objects.get_or_create(
            abbr="STATS", defaults={"name": "Stats Association"}
        )
        OfficialExternalGames.objects.create(
            official=self.official,
            number_games=1,
            date=date(this_year, 4, 1),
            notification_date=date(this_year, 4, 1),
            position="Referee",
            association=association,
            halftime_duration=20,
            reporter_name="",
            comment="",
        )
        # Only the current open Referee row is in the backlog.
        response = self.client.get(URL, {"season": str(this_year)})
        data = response.json()
        assert data["open_unassigned_rows"] == 1
        assert data["eligible_officials"] == 1

    def test_query_count_is_flat_with_event_volume(self):
        def create_events(count):
            for _ in range(count):
                _event(
                    self.official, action="claim", metadata={"row_kind": "unassigned"}
                )

        create_events(2)
        with self.assertNumQueries(6):
            first = self.client.get(URL)
        assert first.status_code == 200

        create_events(40)
        with self.assertNumQueries(6):
            second = self.client.get(URL)
        assert second.status_code == 200
