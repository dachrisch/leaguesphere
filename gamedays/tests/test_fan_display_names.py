"""Fan-facing display names: team/club brand hierarchy and disambiguation (#3267)."""

import importlib
import json
from datetime import timedelta
from http import HTTPStatus
from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import override

from gamedays.constants import LEAGUE_GAMEDAY_GAME_DETAIL
from gamedays.models import Club, ClubHistoryEntry, Gameday, Team, TeamCategory
from gamedays.service.club_history_service import ClubHistoryService
from gamedays.service.fan_display import (
    FanDisplay,
    _roman,
    fan_base_name,
    resolve_fan_displays,
    team_display_label,
)
from gamedays.service.fan_display_service import update_team_display_name
from gamedays.service.placeholder_team import get_or_create_placeholder_team
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    GamedayFactory,
    GameresultFactory,
    GameinfoFactory,
    TeamFactory,
)


class TestDisplayNameFields(TestCase):
    def test_display_name_defaults_blank_and_strips_on_save(self):
        with self.assertNumQueries(2):
            club = Club.objects.create(name="No Brand")
        assert club.display_name == ""
        with self.assertNumQueries(3):  # standalone club + team
            team = Team.objects.create(
                name="No Team Brand",
                description="No Team Brand",
                location="x",
                club=ClubFactory(name="No Team Brand Club"),
            )
        assert team.display_name == ""

        club.display_name = "  Brand Club  "
        with self.assertNumQueries(1):
            club.save()
        assert club.display_name == "Brand Club"

        team.display_name = "  Brand Team  "
        with self.assertNumQueries(1):
            team.save()
        assert team.display_name == "Brand Team"

    def test_display_name_max_length_is_validated_on_save(self):
        with self.assertNumQueries(1):
            with pytest.raises(ValidationError):
                Club(name="Long Club", display_name="x" * 256).save()
            with pytest.raises(ValidationError):
                Team(
                    name="Long Team",
                    description="Long Team",
                    location="x",
                    display_name="x" * 256,
                ).save()

    def test_display_name_edits_bump_updated_at(self):
        club = ClubFactory(name="Stamp Club")
        team = TeamFactory(name="Stamp Team", description="Stamp Team", club=club)
        old = timezone.now() - timedelta(days=1)
        Club.objects.filter(pk=club.pk).update(updated_at=old)
        Team.objects.filter(pk=team.pk).update(updated_at=old)
        club.refresh_from_db()
        team.refresh_from_db()

        with self.assertNumQueries(1):
            club.save(update_fields=["display_name"])
        with self.assertNumQueries(1):
            team.save(update_fields=["display_name"])

        assert Club.objects.get(pk=club.pk).updated_at > old
        assert Team.objects.get(pk=team.pk).updated_at > old


class TestTeamDisplayLabel(SimpleTestCase):
    def test_prefers_the_explicit_display_name_then_the_description(self):
        team = SimpleNamespace(
            display_name="  Lichtenberg Lions  ",
            description="SV BVB 49 e.V. Herren",
        )
        assert team_display_label(team) == "Lichtenberg Lions"

        team.display_name = "   "
        assert team_display_label(team) == "SV BVB 49 e.V. Herren"


class TestFanDisplayResolution(TestCase):
    def setUp(self):
        self.club = ClubFactory(name="SV BVB 49 e.V.")

    # query-assertion-exempt: resolver truth table over DB fixtures, not a query budget
    def test_hierarchy_team_then_club_then_club_name_then_description(self):
        team = TeamFactory(
            name="T1", description="SV BVB 49 e.V. Herren", club=self.club
        )
        assert fan_base_name(team) == "SV BVB 49 e.V."

        self.club.display_name = "Lichtenberg Lions"
        self.club.save()
        team.refresh_from_db()
        assert fan_base_name(team) == "Lichtenberg Lions"

        team.display_name = "Lichtenberg Lions II"
        team.save()
        assert fan_base_name(team) == "Lichtenberg Lions II"

    # query-assertion-exempt: resolver truth table over DB fixtures, not a query budget
    def test_missing_club_relation_or_name_falls_back_to_description(self):
        no_relation = SimpleNamespace(
            pk=1,
            description="No Relation",
            display_name="",
            is_sg=False,
            club_id=99,
            club=None,
            category="",
        )
        blank_club = SimpleNamespace(
            pk=2,
            description="Blank Club",
            display_name="",
            is_sg=False,
            club_id=99,
            club=SimpleNamespace(name="", display_name=""),
            category="",
        )

        assert fan_base_name(no_relation) == "No Relation"
        assert fan_base_name(blank_club) == "Blank Club"

    # query-assertion-exempt: resolver truth table over DB fixtures, not a query budget
    def test_roman_falls_back_for_out_of_range_numbers(self):
        assert _roman(0) == "0"
        assert _roman(4000) == "4000"

    # query-assertion-exempt: resolver truth table over DB fixtures, not a query budget
    def test_sg_and_clubless_teams_keep_own_fallback_and_never_member_club(self):
        member_a = ClubFactory(name="Member A", display_name="Brand A")
        member_b = ClubFactory(name="Member B", display_name="Brand B")
        sg = TeamFactory(
            name="SG One",
            description="Spielgemeinschaft One",
            is_sg=True,
            category=TeamCategory.ADULTS,
        )
        sg.sg_clubs.add(member_a, member_b)
        clubless = TeamFactory(
            name="Bare",
            description="Bare Team",
            category=TeamCategory.WOMEN,
        )
        assert fan_base_name(sg) == "Spielgemeinschaft One"
        assert fan_base_name(clubless) == "Bare Team"
        sg.display_name = "SG Brand"
        sg.save()
        assert fan_base_name(sg) == "SG Brand"

    # query-assertion-exempt: resolver truth table over DB fixtures, not a query budget
    def test_unique_team_needs_no_badge(self):
        team = TeamFactory(
            name="Augsburg U13",
            description="Augsburg Centurions U13",
            club=self.club,
            category=TeamCategory.YOUTH_U13,
        )
        self.club.name = "Augsburg Centurions"
        self.club.save()
        team.refresh_from_db()
        display = resolve_fan_displays([team])[team.pk]
        assert display.name == "Augsburg Centurions"
        assert display.badge == "U13"
        assert display.full_name == "Augsburg Centurions U13"

    # query-assertion-exempt: resolver truth table over DB fixtures, not a query budget
    def test_duplicate_base_uses_unique_category_badges(self):
        adults = TeamFactory(
            name="AC Adults",
            description="Augsburg Centurions Herren",
            club=self.club,
            category=TeamCategory.ADULTS,
        )
        youth = TeamFactory(
            name="AC U13",
            description="Augsburg Centurions U13",
            club=self.club,
            category=TeamCategory.YOUTH_U13,
        )
        self.club.name = "Augsburg Centurions"
        self.club.save()
        adults.refresh_from_db()
        youth.refresh_from_db()

        with override("de"):
            displays = resolve_fan_displays([adults, youth])
            assert displays[adults.pk].full_name == "Augsburg Centurions Erwachsene"
            assert displays[youth.pk].full_name == "Augsburg Centurions U13"
            assert displays[youth.pk].category == TeamCategory.YOUTH_U13
        with override("en"):
            assert resolve_fan_displays([adults, youth])[adults.pk].full_name == (
                "Augsburg Centurions Adults"
            )

    # query-assertion-exempt: resolver truth table over DB fixtures, not a query budget
    def test_own_team_display_names_keep_both_lichtenberg_teams_apart(self):
        self.club.display_name = "Lichtenberg Lions"
        self.club.save()
        first = TeamFactory(
            name="LL I",
            description="Lichtenberg Lions",
            club=self.club,
            category=TeamCategory.ADULTS,
            display_name="Lichtenberg Lions",
        )
        second = TeamFactory(
            name="LL II",
            description="Lichtenberg Lions II",
            club=self.club,
            category=TeamCategory.ADULTS,
            display_name="Lichtenberg Lions II",
        )
        displays = resolve_fan_displays([first, second])
        assert displays[first.pk].full_name == "Lichtenberg Lions"
        assert displays[second.pk].full_name == "Lichtenberg Lions II"

    # query-assertion-exempt: resolver truth table over DB fixtures, not a query budget
    def test_legal_suffix_drops_through_club_display_name(self):
        club = ClubFactory(
            name="Nürnberg Renegades e.V.", display_name="Nürnberg Renegades"
        )
        team = TeamFactory(
            name="NR Herren",
            description="Nürnberg Renegades e.V. Herren",
            club=club,
            category=TeamCategory.ADULTS,
        )
        display = resolve_fan_displays([team])[team.pk].full_name
        assert display == "Nürnberg Renegades Erwachsene"
        assert "e.V." not in display

    # query-assertion-exempt: resolver truth table over DB fixtures, not a query budget
    def test_duplicate_without_unique_categories_gets_deterministic_suffix(self):
        published = TeamFactory(
            name="Same A",
            description="Club Same A",
            club=self.club,
            category=TeamCategory.ADULTS,
        )
        second = TeamFactory(
            name="Same B",
            description="Club Same B",
            club=self.club,
            category=TeamCategory.ADULTS,
        )
        self.club.name = "Club Same"
        self.club.save()
        published.refresh_from_db()
        second.refresh_from_db()

        displays = resolve_fan_displays([published, second])
        # every colliding peer carries its stable team-id suffix
        assert displays[published.pk].name == "Club Same"
        assert displays[published.pk].badge == ""
        assert displays[published.pk].suffix == _roman(published.pk)
        assert displays[second.pk].suffix == _roman(second.pk)
        assert displays[published.pk].full_name == f"Club Same {_roman(published.pk)}"
        assert displays[second.pk].full_name == f"Club Same {_roman(second.pk)}"
        # input order must not change the result
        reversed_displays = resolve_fan_displays([second, published])
        assert reversed_displays[published.pk] == displays[published.pk]
        assert reversed_displays[second.pk] == displays[second.pk]

        third = TeamFactory(
            name="Same C",
            description="Club Same C",
            club=self.club,
            category=TeamCategory.ADULTS,
        )
        third.refresh_from_db()
        expanded = resolve_fan_displays([third, second, published])
        assert expanded[published.pk].suffix == displays[published.pk].suffix
        assert expanded[second.pk].suffix == displays[second.pk].suffix
        assert expanded[third.pk].suffix == _roman(third.pk)
        # removing the newly added peer leaves the remaining suffixes unchanged
        without_third = resolve_fan_displays([second, published])
        assert without_third[published.pk].suffix == displays[published.pk].suffix
        assert without_third[second.pk].suffix == displays[second.pk].suffix

    # query-assertion-exempt: resolver truth table over DB fixtures, not a query budget
    def test_duplicate_falls_back_to_suffix_when_category_is_missing(self):
        first = TeamFactory(
            name="NoCat A",
            description="NoCat A",
            club=self.club,
            category="",
        )
        second = TeamFactory(
            name="NoCat B",
            description="NoCat B",
            club=self.club,
            category=TeamCategory.ADULTS,
        )
        self.club.name = "NoCat Club"
        self.club.save()
        first.refresh_from_db()
        second.refresh_from_db()
        displays = resolve_fan_displays([first, second])
        assert displays[first.pk].full_name == f"NoCat Club {_roman(first.pk)}"
        assert displays[second.pk].suffix == _roman(second.pk)
        assert displays[second.pk].full_name == f"NoCat Club {_roman(second.pk)}"

    # query-assertion-exempt: resolver truth table over DB fixtures, not a query budget
    def test_duplicate_base_equal_to_category_label_falls_back_to_suffix(self):
        club = ClubFactory(name="Legal U13", display_name="U13")
        first = TeamFactory(
            name="U13 A",
            description="U13 A",
            club=club,
            category=TeamCategory.YOUTH_U13,
        )
        second = TeamFactory(
            name="U13 B",
            description="U13 B",
            club=club,
            category=TeamCategory.YOUTH_U13,
        )

        displays = resolve_fan_displays([first, second])

        assert displays[first.pk].full_name == f"U13 {_roman(first.pk)}"
        assert displays[second.pk].full_name == f"U13 {_roman(second.pk)}"

    # query-assertion-exempt: resolver truth table over DB fixtures, not a query budget
    def test_same_display_name_override_disambiguated_by_badge(self):
        first = TeamFactory(
            name="Dup A",
            description="Dup A",
            club=self.club,
            category=TeamCategory.ADULTS,
            display_name="Lions",
        )
        second = TeamFactory(
            name="Dup B",
            description="Dup B",
            club=self.club,
            category=TeamCategory.YOUTH_U13,
            display_name="Lions",
        )
        with override("de"):
            displays = resolve_fan_displays([first, second])
            assert displays[first.pk].full_name == "Lions Erwachsene"
            assert displays[second.pk].full_name == "Lions U13"

    def test_placeholder_teams_show_their_own_name_not_the_dummy_club(self):
        first, _created = get_or_create_placeholder_team("Gewinner SF1")
        second, _created = get_or_create_placeholder_team("Gewinner SF2")
        assert first.club_id == second.club_id

        with self.assertNumQueries(0):
            displays = resolve_fan_displays([first, second])

        assert displays[first.pk] == FanDisplay(name="Gewinner SF1")
        assert displays[second.pk].full_name == "Gewinner SF2"
        assert first.fan_display_name == "Gewinner SF1"

    # query-assertion-exempt: resolver truth table over DB fixtures, not a query budget
    def test_placeholder_keeps_an_explicit_name_and_never_shows_a_category(self):
        team, _created = get_or_create_placeholder_team("Gewinner HF1")
        team.category = TeamCategory.ADULTS
        team.save()
        assert team.fan_display_name == "Gewinner HF1"

        team.display_name = "Winner HF1"
        team.save()
        assert team.fan_display_name == "Winner HF1"


class TestTeamDisplayNameService(TestCase):
    def setUp(self):
        self.club = ClubFactory(name="Audit Brand Club")
        self.other_club = ClubFactory(name="Other Brand Club")
        self.actor = DBSetup().create_new_user("brand-actor", is_staff=True)

    def test_own_team_update_records_history_and_noop_is_silent(self):
        team = TeamFactory(
            name="Brand Team",
            description="Brand Team Herren",
            club=self.club,
            category=TeamCategory.ADULTS,
        )
        with self.assertNumQueries(4):  # savepoint, update, history, release
            changed = update_team_display_name(
                team, "  Lions  ", actor=self.actor, note="Brand"
            )
        assert changed is True
        team.refresh_from_db()
        assert team.display_name == "Lions"
        entry = ClubHistoryEntry.objects.get(club=self.club)
        assert entry.action == "updated"
        assert entry.actor == self.actor
        assert entry.note == "Brand"
        assert entry.changes == {
            "team": {"id": team.pk, "name": "Brand Team Herren"},
            "display_name": {"old": "", "new": "Lions"},
        }

        with self.assertNumQueries(0):
            assert update_team_display_name(team, "Lions", actor=self.actor) is False
        assert ClubHistoryEntry.objects.filter(club=self.club).count() == 1

    def test_sg_team_update_records_every_member_club(self):
        sg = TeamFactory(
            name="SG Brand",
            description="SG Brand",
            is_sg=True,
            category=TeamCategory.ADULTS,
        )
        sg.sg_clubs.add(self.club, self.other_club)
        with self.assertNumQueries(6):  # members, savepoint, save, two entries, release
            assert update_team_display_name(sg, "SG Lions", actor=self.actor) is True
        assert set(
            ClubHistoryEntry.objects.filter(action="updated").values_list(
                "club_id", flat=True
            )
        ) == {self.club.pk, self.other_club.pk}

    def test_unsaved_team_cannot_get_a_display_name(self):
        team = Team(
            name="Unsaved Brand",
            description="Unsaved Brand",
            location="x",
            club=self.club,
            display_name="Old",
        )
        with self.assertNumQueries(0):
            with pytest.raises(ValidationError):
                update_team_display_name(team, "New", actor=self.actor)

    def test_clubless_team_cannot_be_updated(self):
        team = TeamFactory(
            name="Lonely Brand",
            description="Lonely Brand",
            is_sg=True,
        )
        with self.assertNumQueries(1):  # the SG membership lookup
            with pytest.raises(ValidationError):
                update_team_display_name(team, "Nowhere", actor=self.actor)
        team.refresh_from_db()
        assert team.display_name == ""

    def test_invalid_display_name_is_rejected_without_writing(self):
        team = TeamFactory(
            name="Valid Brand", description="Valid Brand", club=self.club
        )
        with self.assertNumQueries(0):
            with pytest.raises(ValidationError):
                update_team_display_name(team, "x" * 256, actor=self.actor)
        team.refresh_from_db()
        assert team.display_name == ""
        assert not ClubHistoryEntry.objects.exists()

    # query-assertion-exempt: history label and catalog outcome, not a query budget
    def test_club_display_name_history_label_is_available_in_both_languages(self):
        with override("de"):
            assert str(
                ClubHistoryEntry._meta.get_field("changes").verbose_name
            )  # catalog entry exists below
        ClubHistoryService.record(
            actor=self.actor,
            action="updated",
            club=self.club,
            changes={
                "team": {"id": 7, "name": "Lions Herren"},
                "display_name": {"old": "", "new": "Brand"},
            },
        )
        from teammanager.club_history import history_changes

        entry = ClubHistoryEntry.objects.get(club=self.club)
        with override("de"):
            rows = {label: rest for label, *rest in history_changes(entry)}
            assert rows["Team"][1] == "Lions Herren (#7)"
            assert "Anzeigename" in rows
        with override("en"):
            rows = {label: rest for label, *rest in history_changes(entry)}
            assert rows["Team"][1] == "Lions Herren (#7)"
            assert "Display name" in rows


class TestDisplayNameMigration(SimpleTestCase):
    def test_migration_adds_only_optional_display_name_fields(self):
        migration = importlib.import_module("gamedays.migrations.0062_display_names")
        operations = list(migration.Migration.operations)
        assert [type(op).__name__ for op in operations] == ["AddField", "AddField"]
        assert {op.name for op in operations} == {"display_name"}
        assert {op.model_name for op in operations} == {"club", "team"}
        assert all(
            op.field.blank is True and op.field.default == "" for op in operations
        )


class TestGameDetailJsonLdFanDisplay(TestCase):
    # query-assertion-exempt: public JSON-LD fallback outcome, not a query budget
    def test_json_ld_skips_missing_team_and_omits_absent_address(self):
        gameday = GamedayFactory(status=Gameday.STATUS_PUBLISHED, address="")
        gameinfo = GameinfoFactory(gameday=gameday)
        away = TeamFactory(name="Away JSON-LD", description="Away JSON-LD")
        GameresultFactory(gameinfo=gameinfo, team=None, isHome=True)
        GameresultFactory(gameinfo=gameinfo, team=away, isHome=False)

        resp = self.client.get(
            reverse(
                LEAGUE_GAMEDAY_GAME_DETAIL,
                kwargs={"gameday_pk": gameday.pk, "pk": gameinfo.pk},
            )
        )

        assert resp.status_code == HTTPStatus.OK
        payload = json.loads(resp.context_data["sports_event_ld"])
        assert "homeTeam" not in payload
        assert payload["awayTeam"]["name"] == away.description
        assert "location" not in payload

    # query-assertion-exempt: public JSON-LD location outcome, not a query budget
    def test_json_ld_includes_the_location_when_an_address_is_set(self):
        gameday = GamedayFactory(
            status=Gameday.STATUS_PUBLISHED, address="Sportpark, Musterweg 1"
        )
        gameinfo = GameinfoFactory(gameday=gameday)
        home = TeamFactory(name="Home JSON-LD", description="Home JSON-LD")
        away = TeamFactory(name="Away JSON-LD", description="Away JSON-LD")
        GameresultFactory(gameinfo=gameinfo, team=home, isHome=True)
        GameresultFactory(gameinfo=gameinfo, team=away, isHome=False)

        resp = self.client.get(
            reverse(
                LEAGUE_GAMEDAY_GAME_DETAIL,
                kwargs={"gameday_pk": gameday.pk, "pk": gameinfo.pk},
            )
        )

        assert resp.status_code == HTTPStatus.OK
        payload = json.loads(resp.context_data["sports_event_ld"])
        assert payload["location"]["address"] == "Sportpark, Musterweg 1"
