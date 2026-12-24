"""§60a quote, ban creation, override and lift (plan Phase 4)."""

from datetime import date, datetime, timedelta

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from gamedays.tests.setup_factories.urls import team_page

from gamedays.models import Person
from gamedays.models import SeasonLeagueTeam
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
)
from league_table.models import LeagueSeasonConfig
from roster.models import PlayerBan, PlayerlistGameday
from roster.service.transfer_ban_service import (
    BanInfo,
    BanQuery,
    TransferBanService,
    TransferClassifier,
)
from roster.service.transfer_service import TransferService
from roster.tests.setup_factories.ban_setup import create_ban_scenario
from roster.tests.setup_factories.factories_roster import (
    PlayerFactory,
    PlayerlistFactory,
    PlayerlistTransferFactory,
)

DAYS = [date(2030, 1, 10), date(2030, 1, 20), date(2030, 2, 1), date(2030, 2, 10)]


class TestTransferBanQuote(TestCase):
    def test_prior_eligible_adult_male_is_banned_three_gamedays(self):
        scenario = create_ban_scenario(receiving_dates=DAYS)
        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.is_transfer is True
        assert quote.ban_gamedays == 3
        assert quote.ban_end == DAYS[2]
        assert quote.first_eligible_gameday == DAYS[3]
        assert quote.rule_reference == "§60a"
        assert quote.overridden is False

    def test_an_explicit_config_value_is_used(self):
        scenario = create_ban_scenario(
            receiving_dates=DAYS,
            sex=Person.FEMALE,
            config={"transfer_ban_gamedays": 2},
        )
        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.ban_gamedays == 2
        assert quote.ban_end == DAYS[1]
        assert quote.first_eligible_gameday == DAYS[2]

    def test_an_adult_male_explicit_value_is_floored_at_three(self):
        scenario = create_ban_scenario(
            receiving_dates=DAYS, config={"transfer_ban_gamedays": 1}
        )
        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.ban_gamedays == 3

    def test_a_youth_value_shortens_the_ban(self):
        scenario = create_ban_scenario(
            receiving_dates=DAYS,
            age=16,
            config={"transfer_ban_gamedays": 3, "transfer_ban_gamedays_youth": 1},
        )
        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.ban_gamedays == 1
        assert quote.ban_end == DAYS[0]
        assert quote.first_eligible_gameday == DAYS[1]

    def test_age_19_is_still_youth(self):
        # RC-9(a), owner decision 2026-12-16: youth is <= 19 inclusive.
        scenario = create_ban_scenario(
            receiving_dates=DAYS,
            age=19,
            config={"transfer_ban_gamedays": 3, "transfer_ban_gamedays_youth": 1},
        )
        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.ban_gamedays == 1

    def test_age_20_is_an_adult_male_floored_at_three(self):
        scenario = create_ban_scenario(
            receiving_dates=DAYS,
            age=20,
            config={"transfer_ban_gamedays": 1},
        )
        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.ban_gamedays == 3

    def test_a_female_adult_keeps_the_config_value(self):
        scenario = create_ban_scenario(
            receiving_dates=DAYS,
            sex=Person.FEMALE,
            config={"transfer_ban_gamedays": 1},
        )
        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.ban_gamedays == 1

    def test_no_prior_roster_eligibility_means_no_ban(self):
        scenario = create_ban_scenario(receiving_dates=DAYS, prior=False)
        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.is_transfer is True
        assert quote.ban_gamedays == 0

    def test_no_scheduled_gameday_is_an_open_end(self):
        scenario = create_ban_scenario(receiving_dates=())
        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.ban_gamedays == 3
        assert quote.ban_end is None
        assert quote.first_eligible_gameday is None

    def test_fewer_scheduled_gamedays_than_the_ban_is_an_open_end(self):
        scenario = create_ban_scenario(receiving_dates=DAYS[:2])
        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.ban_end is None
        assert quote.first_eligible_gameday is None

    def test_a_season_that_has_not_started_has_no_ban(self):
        scenario = create_ban_scenario(
            receiving_dates=DAYS, season_started=False, prior=False
        )
        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.ban_gamedays == 0

    def test_an_awarded_gameday_counts(self):
        scenario = create_ban_scenario(receiving_dates=DAYS)
        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.ban_end == DAYS[2]
        # the gameday the receiving team has a result on is the only source
        assert scenario.gamedays[2].date == DAYS[2]

    def test_a_schedule_change_moves_the_end_without_a_data_change(self):
        scenario = create_ban_scenario(receiving_dates=DAYS)
        with self.assertNumQueries(11):
            before = TransferBanService(scenario.transfer).quote()
        gameday = scenario.gamedays[2]
        gameday.date = date(2030, 2, 5)
        gameday.save(update_fields=["date"])
        # the transfer's relations are warm from the quote above
        with self.assertNumQueries(10):
            after = TransferBanService(scenario.transfer).quote()
        assert before.ban_end == DAYS[2]
        assert after.ban_end == date(2030, 2, 5)

    def test_same_club_upward_has_no_ban(self):
        from passcheck.models import EligibilityRule
        from gamedays.models import Club, Team
        from gamedays.tests.setup_factories.factories import (
            LeagueFactory,
            SeasonLeagueTeamFactory,
        )

        scenario = create_ban_scenario(receiving_dates=DAYS)
        higher = LeagueFactory(name="Higher League")
        SeasonLeagueTeamFactory(
            season=scenario.season,
            league=higher,
            teams=[scenario.receiving_team],
        )
        club = Club.objects.create(name="Transfer Ban Club")
        Team.objects.filter(
            pk__in=[scenario.source_team.pk, scenario.receiving_team.pk]
        ).update(club=club)
        rule = EligibilityRule.objects.create(
            league=higher, max_gamedays=3, minimum_player_strength=0
        )
        rule.eligible_in.add(scenario.league)
        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.is_transfer is False
        assert quote.ban_gamedays == 0

    def test_the_quote_is_flat_over_a_batch(self):
        scenarios = [create_ban_scenario(receiving_dates=DAYS) for _ in range(4)]
        transfers = [scenario.transfer for scenario in scenarios]
        with self.assertNumQueries(11):
            one = TransferBanService.quotes(transfers[:1])
        with self.assertNumQueries(11):
            four = TransferBanService.quotes(transfers)
        assert set(one) <= set(four)
        assert {quote.ban_end for quote in four.values()} == {DAYS[2]}


class TestBanCreation(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("decider")

    def test_league_approve_creates_the_ban_and_the_history_entry(self):
        scenario = create_ban_scenario(
            receiving_dates=DAYS,
            config={"transfer_ban_gamedays": 2},
        )
        service = TransferService(
            scenario.roster_row, scenario.receiving_team, user=self.user
        )
        # 27: the history payload records the status change, not team names.
        with self.assertNumQueries(29):
            service.league_approve(note="ok")
        ban = PlayerBan.objects.get(transfer=scenario.transfer)
        assert ban.player == scenario.player
        assert ban.ban_type == "transfer"
        assert ban.start_date == date(2030, 1, 1)
        assert ban.rule_reference == "§60a"
        assert ban.end_date is None
        history = scenario.player.history.filter(action="ban_set")
        assert history.count() == 1

    def test_league_approve_creates_the_ban(self):
        scenario = create_ban_scenario(receiving_dates=DAYS)
        with self.assertNumQueries(29):
            TransferService(
                scenario.roster_row, scenario.receiving_team, user=self.user
            ).league_approve(note="override")
        assert PlayerBan.objects.filter(transfer=scenario.transfer).count() == 1

    def test_same_club_upward_creates_no_ban(self):
        from passcheck.models import EligibilityRule
        from gamedays.models import Club, Team
        from gamedays.tests.setup_factories.factories import (
            LeagueFactory,
            SeasonLeagueTeamFactory,
        )

        scenario = create_ban_scenario(receiving_dates=DAYS)
        higher = LeagueFactory(name="Higher League")
        SeasonLeagueTeamFactory(
            season=scenario.season,
            league=higher,
            teams=[scenario.receiving_team],
        )
        club = Club.objects.create(name="Transfer Ban Approval Club")
        Team.objects.filter(
            pk__in=[scenario.source_team.pk, scenario.receiving_team.pk]
        ).update(club=club)
        rule = EligibilityRule.objects.create(
            league=higher, max_gamedays=3, minimum_player_strength=0
        )
        rule.eligible_in.add(scenario.league)
        with self.assertNumQueries(27):
            TransferService(
                scenario.roster_row, scenario.receiving_team, user=self.user
            ).league_approve()
        assert PlayerBan.objects.filter(transfer=scenario.transfer).count() == 0

    def test_a_transfer_without_season_creates_no_ban(self):
        scenario = create_ban_scenario(receiving_dates=DAYS)
        scenario.transfer.season = None
        scenario.transfer.save(update_fields=["season"])
        scenario.roster_row.season = None
        scenario.roster_row.save(update_fields=["season"])
        with self.assertNumQueries(15):
            TransferService(
                scenario.roster_row, scenario.receiving_team, user=self.user
            ).league_approve()
        assert PlayerBan.objects.filter(transfer=scenario.transfer).count() == 0


class TestBanOverrideAndQuery(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("staff")
        self.scenario = create_ban_scenario(receiving_dates=DAYS)
        TransferService(
            self.scenario.roster_row, self.scenario.receiving_team, user=self.user
        ).league_approve()
        self.ban = PlayerBan.objects.get(transfer=self.scenario.transfer)

    def test_active_bans_reports_the_player(self):
        with self.assertNumQueries(12):
            bans = BanQuery.active_bans(self.scenario.receiving_team, date(2030, 1, 5))
        assert self.scenario.player.pk in bans
        assert "Gesperrt bis 01.02.2030" in bans[self.scenario.player.pk]

    def test_a_ban_is_not_active_after_its_end(self):
        with self.assertNumQueries(12):
            bans = BanQuery.active_bans(self.scenario.receiving_team, date(2030, 2, 2))
        assert bans == {}

    def test_an_override_changes_the_end(self):
        self.ban.end_date = date(2030, 1, 15)
        self.ban.note = "Härtefall"
        self.ban.save(update_fields=["end_date", "note"])
        with self.assertNumQueries(11):
            quote = TransferBanService(self.scenario.transfer).quote()
        assert quote.overridden is True
        assert quote.ban_end == date(2030, 1, 15)
        assert quote.first_eligible_gameday == DAYS[1]
        with self.assertNumQueries(12):
            bans = BanQuery.active_bans(self.scenario.receiving_team, date(2030, 1, 20))
        assert bans == {}

    def test_a_lifted_ban_is_not_active(self):
        self.ban.lifted_at = timezone.now()
        self.ban.save(update_fields=["lifted_at"])
        with self.assertNumQueries(2):
            assert (
                BanQuery.active_bans(self.scenario.receiving_team, date(2030, 1, 5))
                == {}
            )
        with self.assertNumQueries(11):
            quote = TransferBanService(self.scenario.transfer).quote()
        assert quote.ban_gamedays == 0

    def test_the_port_exposes_the_active_bans(self):
        from core.roster_port import active_bans

        with self.assertNumQueries(12):
            bans = active_bans(self.scenario.receiving_team.pk, date(2030, 1, 5))
        assert self.scenario.player.pk in bans

    def test_the_rest_api_exposes_the_active_bans(self):
        from django.urls import reverse

        from gamedays.tests.setup_factories.request_caches import (
            pin_request_path_caches,
        )

        self.client.force_login(User.objects.create_user("api-reader"))
        pin_request_path_caches()
        url = reverse(
            "roster-api-active-bans",
            kwargs={"team_id": self.scenario.receiving_team.pk},
        )
        with self.assertNumQueries(15):
            response = self.client.get(url, {"date": "2030-01-05"})
        assert response.status_code == 200
        data = response.json()
        assert data[0]["player_id"] == self.scenario.player.pk
        assert data[0]["rule"] == "§60a"
        assert "Gesperrt bis 01.02.2030" in data[0]["message"]

    def test_the_api_defaults_to_today(self):
        from django.urls import reverse

        from gamedays.tests.setup_factories.request_caches import (
            pin_request_path_caches,
        )

        self.client.force_login(User.objects.create_user("api-reader"))
        pin_request_path_caches()
        url = reverse(
            "roster-api-active-bans",
            kwargs={"team_id": self.scenario.receiving_team.pk},
        )
        with self.assertNumQueries(5):
            response = self.client.get(url)
        assert response.status_code == 200
        assert response.json() == []

    def test_the_api_rejects_an_invalid_date(self):
        from django.urls import reverse

        from gamedays.tests.setup_factories.request_caches import (
            pin_request_path_caches,
        )

        self.client.force_login(User.objects.create_user("api-reader"))
        pin_request_path_caches()
        url = reverse(
            "roster-api-active-bans",
            kwargs={"team_id": self.scenario.receiving_team.pk},
        )
        with self.assertNumQueries(3):
            response = self.client.get(url, {"date": "not-a-date"})
        assert response.status_code == 404


class TestBanMessageAndForm(SimpleTestCase):
    def test_the_message_with_an_open_end(self):
        info = BanInfo(1, 1, "§60a", "Grund", None, None, False)
        assert info.message == "Gesperrt (§60a), Ende offen."

    def test_the_message_without_a_first_eligible_gameday(self):
        info = BanInfo(1, 1, "§60a", "Grund", date(2030, 1, 10), None, False)
        assert info.message == "Gesperrt bis 10.01.2030 (§60a)."

    def test_the_message_falls_back_to_the_generic_rule(self):
        info = BanInfo(1, 1, "", "", date(2030, 1, 10), None, False)
        assert info.message == "Gesperrt bis 10.01.2030 (Sperre)."

    def test_the_override_form_works_without_an_instance(self):
        from roster.forms import BanOverrideForm

        form = BanOverrideForm()
        assert "end_date" in form.fields
        assert "note" in form.fields


class TestBanQueryKinds(TestCase):
    def setUp(self):
        self.team = TeamFactory(name="Query Team")
        self.player = PlayerFactory(person__first_name="Q")
        PlayerlistFactory(
            team=self.team, player=self.player, joined_on=date(2029, 1, 1)
        )

    def test_a_disciplinary_ban_is_active_until_its_end(self):
        PlayerBan.objects.create(
            player=self.player,
            ban_type="disciplinary",
            start_date=date(2030, 1, 1),
            end_date=date(2030, 2, 1),
            note="Unsportliches Verhalten",
            rule_reference="§147",
        )
        with self.assertNumQueries(1):
            infos = BanQuery.bans_for_players([self.player.pk], date(2030, 1, 15))
        info = infos[self.player.pk]
        assert info.ban_type == "disciplinary"
        assert info.message.startswith("Gesperrt bis 01.02.2030")
        assert info.reason == "Unsportliches Verhalten"

    def test_an_ended_disciplinary_ban_is_not_active(self):
        PlayerBan.objects.create(
            player=self.player,
            ban_type="disciplinary",
            start_date=date(2030, 1, 1),
            end_date=date(2030, 1, 5),
        )
        with self.assertNumQueries(1):
            assert BanQuery.bans_for_players([self.player.pk], date(2030, 1, 15)) == {}

    def test_a_transfer_ban_without_a_transfer_is_skipped(self):
        PlayerBan.objects.create(
            player=self.player,
            ban_type="transfer",
            transfer=None,
            start_date=date(2030, 1, 1),
        )
        with self.assertNumQueries(1):
            assert BanQuery.bans_for_players([self.player.pk], date(2030, 1, 15)) == {}

    def test_active_bans_can_be_narrowed_to_players(self):
        with self.assertNumQueries(2):
            infos = BanQuery.active_ban_infos(
                self.team, date(2030, 1, 15), player_ids=[self.player.pk]
            )
        assert infos == {}

    def test_active_bans_with_player_ids_skips_the_roster_query(self):
        PlayerBan.objects.create(
            player=self.player,
            ban_type="disciplinary",
            start_date=date(2030, 1, 1),
            end_date=date(2030, 2, 1),
            rule_reference="§147",
        )
        with self.assertNumQueries(1):
            narrowed = BanQuery.active_bans(
                self.team, date(2030, 1, 15), player_ids=[self.player.pk]
            )
        with self.assertNumQueries(2):
            full = BanQuery.active_bans(self.team, date(2030, 1, 15))
        assert narrowed == full
        assert self.player.pk in narrowed

    def test_a_second_league_config_is_used_when_the_first_has_none(self):
        scenario = create_ban_scenario(receiving_dates=DAYS, sex=Person.FEMALE)
        second = LeagueFactory(name="Second Ban League")
        row = SeasonLeagueTeam.objects.create(season=scenario.season, league=second)
        row.teams.add(scenario.receiving_team)
        # an older season of the same team: not the newest, so it is ranked away
        older = SeasonLeagueTeam.objects.create(
            season=SeasonFactory(name="2029"), league=scenario.league
        )
        older.teams.add(scenario.receiving_team)
        LeagueSeasonConfig.objects.create(
            league=second, season=scenario.season, transfer_ban_gamedays=2
        )
        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.ban_gamedays == 2

    def test_an_unpaired_season_row_is_ignored(self):
        scenario = create_ban_scenario(receiving_dates=DAYS)
        other_season = SeasonFactory(name="2031")
        row = SeasonLeagueTeam.objects.create(
            season=other_season, league=LeagueFactory(name="Other League")
        )
        row.teams.add(scenario.receiving_team)
        other_transfer = PlayerlistTransferFactory(
            current_team=PlayerlistFactory(team=TeamFactory(name="Other Source")),
            new_team=TeamFactory(name="Other Receiving"),
            season=other_season,
        )
        with self.assertNumQueries(11):
            TransferBanService.quotes([scenario.transfer, other_transfer])


class TestRosterPageBanBadge(TestCase):
    def setUp(self):
        # a reference in the past, so the ban is active "today" (open end: the
        # receiving team has no scheduled gameday yet)
        reference = timezone.make_aware(datetime(2025, 11, 1, 12))
        self.scenario = create_ban_scenario(
            receiving_dates=(),
            reference=reference,
            season_name="2025",
            prior_date=date(2025, 10, 1),
        )
        self.user = User.objects.create_user("badge-staff", is_staff=True)
        TransferService(
            self.scenario.roster_row, self.scenario.receiving_team, user=self.user
        ).league_approve()

    def test_the_roster_page_shows_the_ban_badge(self):
        from django.urls import reverse

        self.client.force_login(self.user)
        url = team_page(self.scenario.receiving_team)
        self.client.get(url)  # warm the per-process caches
        with self.assertNumQueries(34):
            response = self.client.get(url)
        body = response.content.decode()
        assert response.status_code == 200
        assert "Gesperrt" in body
        assert "§60a" in body
        assert "Ende offen" in body


class TestTransferInboxBanPreview(TestCase):
    def setUp(self):
        # the same past reference: the pending transfer's quote is active now
        reference = timezone.make_aware(datetime(2025, 11, 1, 12))
        self.scenario = create_ban_scenario(
            receiving_dates=(),
            reference=reference,
            season_name="2025",
            prior_date=date(2025, 10, 1),
        )
        self.user = User.objects.create_user("inbox-staff", is_staff=True)

    def test_the_transfer_inbox_shows_the_ban_preview(self):
        from django.urls import reverse

        self.client.force_login(self.user)
        url = reverse("roster-transfer-list")
        self.client.get(url)  # warm the per-process caches
        with self.assertNumQueries(15):
            response = self.client.get(url)
        body = response.content.decode()
        assert response.status_code == 200
        assert "Wechselsperre 3 Spieltag(e)" in body
        assert "Ende offen" in body
        # the full quote sits in a click/tap disclosure, not a hover tooltip
        assert "<details" in body
        assert "Wechselsperre (§60a):" in body
        assert "3 Spieltag(e) des aufnehmenden Teams" in body
        assert "Grund: Anderer Verein: Transfer (§59)." in body


class TestSetGamedaySelectionRefusesBanned(TestCase):
    """The write side of Phase 5: a banned player cannot be submitted."""

    def setUp(self):
        self.team = TeamFactory(name="Write Ban Team")
        self.gameday = GamedayFactory()
        self.row = PlayerlistFactory(team=self.team)

    def select(self, *ids):
        return [{"id": pk, "jersey_number": 5} for pk in ids]

    def test_a_banned_player_is_refused_and_nothing_is_written(self):
        from core.roster_port import BannedPlayerSelected
        from roster.service.roster_service import RosterService

        PlayerBan.objects.create(
            player=self.row.player,
            ban_type="disciplinary",
            start_date=self.gameday.date - timedelta(days=1),
            end_date=self.gameday.date + timedelta(days=1),
            rule_reference="§147",
        )
        with self.assertNumQueries(3):
            with self.assertRaises(BannedPlayerSelected) as refused:
                RosterService().set_gameday_selection(
                    [self.team.pk], self.gameday.pk, self.select(self.row.pk)
                )
        assert "§147" in str(refused.exception)
        assert not PlayerlistGameday.objects.filter(gameday=self.gameday).exists()

    def test_a_clean_selection_is_written(self):
        from roster.service.roster_service import RosterService

        with self.assertNumQueries(5):
            RosterService().set_gameday_selection(
                [self.team.pk], self.gameday.pk, self.select(self.row.pk)
            )
        assert PlayerlistGameday.objects.filter(
            gameday=self.gameday, playerlist=self.row
        ).exists()

    def test_an_empty_selection_asks_no_ban_query(self):
        from roster.service.roster_service import RosterService

        with self.assertNumQueries(1):
            RosterService().set_gameday_selection([self.team.pk], self.gameday.pk, [])
