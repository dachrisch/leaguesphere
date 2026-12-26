from datetime import date, time

from django.http import QueryDict
from django.test import TestCase

from gamedays.forms import (
    GameinfoForm,
    get_gameday_format_formset,
    GamedayFormatForm,
    GamedayForm,
    GamedayFormContext,
    ResourceUrlFormSet,
)
from gamedays.models import Gameday
from gamedays.tests.setup_factories.factories import (
    TeamFactory,
    GameinfoFactory,
    GameresultFactory,
    GamedayFactory,
    SeasonFactory,
    LeagueFactory,
    UserFactory,
)


class TestGamedayForm(TestCase):

    def test_gameday_form_has_expected_fields(self):
        with self.assertNumQueries(1):  # QA:test_gameday_form_has_expected_fields
            form = GamedayForm()
            expected = [
                "name",
                "season",
                "league",
                "date",
                "start",
                "address",
                "venue",
                "application_opens_at",
                "application_closes_at",
                "allow_teams_to_apply_override",
            ]
            assert list(form.fields.keys()) == expected

            assert form.fields["league"].empty_label == "Bitte auswählen"
            assert form.fields["address"].widget.attrs["class"] == "form-control"

    def test_gameday_form_labels_are_german(self):
        with self.assertNumQueries(1):  # the initial season
            form = GamedayForm()
        labels = {name: str(field.label) for name, field in form.fields.items()}

        assert labels == {
            "name": "Name",
            "season": "Saison",
            "league": "Liga",
            "date": "Datum",
            "start": "Beginn",
            "address": "Adresse",
            "venue": "Spielort (Verein)",
            "application_opens_at": "Anmeldung ab",
            "application_closes_at": "Anmeldung bis",
            "allow_teams_to_apply_override": (
                "Teams dürfen sich anmelden (abweichend von der Liga)"
            ),
        }
        link_fields = ResourceUrlFormSet().empty_form.fields
        assert str(link_fields["url"].label) == "Link"
        assert str(link_fields["description"].label) == "Beschreibung"

    def test_gameday_form_sets_last_season_initial(self):
        with self.assertNumQueries(11):  # QA:test_gameday_form_sets_last_season_initial
            SeasonFactory(name="2023")
            last = SeasonFactory(name="2024")
            form = GamedayForm()
            assert form.fields["season"].initial == last.id

    def test_gameday_form_sets_default_format_if_none(self):
        with self.assertNumQueries(
            30
        ):  # QA:test_gameday_form_sets_default_format_if_none
            season = SeasonFactory(name="2024")
            league = LeagueFactory(name="Premier League")
            user = UserFactory(username="LeagueOrgA")

            data = {
                "name": "Gameday 1",
                "season": season.id,
                "league": league.id,
                "date": date.today(),
                "start": time(10, 0),
                "address": "Some address",
            }

            form = GamedayForm(
                data=data, context=GamedayFormContext(user, init_format=True)
            )
            assert form.is_valid(), form.errors

            gameday = form.save()
            assert gameday.name == "Gameday 1"
            assert gameday.season == season
            assert gameday.league == league
            assert gameday.date == date.today()
            assert gameday.start == time(10, 0)
            assert gameday.address == "Some address"
            assert gameday.format == "INITIAL_EMPTY"
            assert gameday.author == user
            assert Gameday.objects.count() == 1

    def test_gameday_form_respects_existing_format(self):
        with self.assertNumQueries(29):  # QA:test_gameday_form_respects_existing_format
            season = SeasonFactory(name="2025")
            league = LeagueFactory(name="League B")
            user = UserFactory(username="LeagueOrgB")

            data = {
                "name": "Gameday with Format",
                "season": season.id,
                "league": league.id,
                "date": date.today(),
                "start": time(9, 30),
                "address": "Arena",
            }

            form = GamedayForm(
                data=data, context=GamedayFormContext(user, init_format=False)
            )
            form.author = user
            assert form.is_valid()
            gameday = form.save()
            assert gameday.author == user
            assert gameday.format == "6_2"

    def test_gameday_form_publishes_new_gameday(self):
        with self.assertNumQueries(29):  # QA:test_gameday_form_publishes_new_gameday
            season = SeasonFactory(name="2026")
            league = LeagueFactory(name="League C")
            user = UserFactory(username="LeagueOrgC")

            data = {
                "name": "New Gameday",
                "season": season.id,
                "league": league.id,
                "date": date.today(),
                "start": time(10, 0),
                "address": "Stadium",
            }

            form = GamedayForm(
                data=data, context=GamedayFormContext(user, init_format=True)
            )
            assert form.is_valid(), form.errors
            gameday = form.save()

            assert gameday.status == Gameday.STATUS_PUBLISHED
            assert gameday.published_at is not None

    def test_gameday_form_does_not_republish_existing_gameday(self):
        with self.assertNumQueries(
            34
        ):  # QA:test_gameday_form_does_not_republish_existing_gameday
            season = SeasonFactory(name="2027")
            league = LeagueFactory(name="League D")
            user = UserFactory(username="LeagueOrgD")
            existing = GamedayFactory(
                season=season,
                league=league,
                status=Gameday.STATUS_IN_PROGRESS,
                published_at=None,
            )

            data = {
                "name": "Renamed Gameday",
                "season": season.id,
                "league": league.id,
                "date": date.today(),
                "start": time(11, 0),
                "address": "New Address",
            }

            form = GamedayForm(
                data=data,
                instance=existing,
                context=GamedayFormContext(user, init_format=False),
            )
            assert form.is_valid(), form.errors
            gameday = form.save()

            assert gameday.name == "Renamed Gameday"
            assert gameday.status == Gameday.STATUS_IN_PROGRESS
            assert gameday.published_at is None


class TestGamedayFormatForm(TestCase):

    def test_gameday_format_form_renders_correctly(self):
        with self.assertNumQueries(0):  # QA:test_gameday_format_form_renders_correctly
            form = GamedayFormatForm()

            assert "group" in form.fields
            field = form.fields["group"]
            assert field.required
            assert "required" in field.widget.attrs
            assert field.widget.attrs["required"] is True

    def test_gameday_format_form_accepts_valid_group(self):
        with self.assertNumQueries(
            8
        ):  # QA:test_gameday_format_form_accepts_valid_group
            team = TeamFactory(name="Team A")
            data = QueryDict(mutable=True)
            data.setlist("group", [str(team.pk)])
            form = GamedayFormatForm(data=data, needed_teams=1)

            assert form.is_valid(), form.errors

    def test_gameday_keeps_input_order(self):
        with self.assertNumQueries(22):  # QA:test_gameday_keeps_input_order
            team_a = TeamFactory(name="Team A")
            team_b = TeamFactory(name="Team B")
            team_c = TeamFactory(name="Team C")
            data = QueryDict(mutable=True)
            data.setlist("group", [str(team_b.pk), str(team_c.pk), str(team_a.pk)])

            form = GamedayFormatForm(data=data, needed_teams=3)

            assert form.is_valid(), form.errors
            ordered_ids = [t.id for t in form.cleaned_data["group"]]
            assert ordered_ids == [team_b.id, team_c.id, team_a.id]


class TestGameinfoForm(TestCase):

    def test_gameinfo_form_renders_required_fields(self):
        with self.assertNumQueries(0):  # QA:test_gameinfo_form_renders_required_fields
            form = GameinfoForm()
            assert "home" in form.fields
            assert form.fields["home"].required is True
            assert form.fields["away"].required is True
            assert form.fields["officials"].required is True

    def test_gameinfo_form_sets_placeholder_choices_for_multiple_entries(self):
        with self.assertNumQueries(
            0
        ):  # QA:test_gameinfo_form_sets_placeholder_choices_for_multiple_entries
            form = GameinfoForm(
                group_choices=[("A", "Group A")],
                field_choices=[("1", "Field 1"), ("2", "Field 2")],
            )
            assert form.fields["field"].choices[0] == ("", "Bitte auswählen")
            assert ("2", "Field 2") in form.fields["field"].choices

    def test_gameinfo_form_sets_placeholder_choices_for_one_entry(self):
        with self.assertNumQueries(
            0
        ):  # QA:test_gameinfo_form_sets_placeholder_choices_for_one_entry
            form = GameinfoForm(
                group_choices=[("A", "Group A")], field_choices=[("1", "Field 1")]
            )
            assert form.fields["standing"].choices[0] == ("A", "Group A")

    def test_gameinfo_form_initializes_from_instance(self):
        with self.assertNumQueries(
            42
        ):  # QA:test_gameinfo_form_initializes_from_instance
            home_team = TeamFactory(name="Team A")
            away_team = TeamFactory(name="Team B")
            gameinfo = GameinfoFactory(scheduled="10:00", field=1, standing="A")
            GameresultFactory(
                gameinfo=gameinfo, team=home_team, isHome=True, fh=6, sh=12
            )
            GameresultFactory(
                gameinfo=gameinfo, team=away_team, isHome=False, fh=0, sh=6
            )

            form = GameinfoForm(instance=gameinfo)

            assert form.fields["home"].initial == home_team
            assert form.fields["fh_home"].initial == 6
            assert form.fields["sh_home"].initial == 12
            assert form.fields["away"].initial == away_team
            assert form.fields["fh_away"].initial == 0
            assert form.fields["sh_away"].initial == 6

    def test_gameinfo_form_valid_submission(self):
        with self.assertNumQueries(18):  # QA:test_gameinfo_form_valid_submission
            team_a = TeamFactory(name="A")
            team_b = TeamFactory(name="B")
            data = {
                "home": team_a.pk,
                "away": team_b.pk,
                "field": "1",
                "standing": "A",
                "stage": "Hauptrunde",
                "officials": team_a.pk,
                "scheduled": "10:00",
                "status": "Geplant",
                "gameStarted": "10:00",
                "gameHalftime": "10:15",
                "gameFinished": "10:30",
            }
            form = GameinfoForm(
                data=data,
                group_choices=[("A", "Group A")],
                field_choices=[("1", "Field 1")],
            )
            assert form.is_valid(), form.errors


def test_get_formset_creates_correct_number_of_forms():
    formset = get_gameday_format_formset(
        extra=2,
        needed_teams_list=[0, 0],
    )
    assert len(formset.forms) == 2


class TestGamedayFormSaveContract(TestCase):
    """`GamedayForm.save` honours the `ModelForm.save(commit)` contract (LSP)."""

    def _form(self):
        user = UserFactory(username="LeagueOrgCommit")
        data = {
            "name": "Commit Gameday",
            "season": SeasonFactory(name="2027").id,
            "league": LeagueFactory(name="League Commit").id,
            "date": date.today(),
            "start": time(10, 0),
            "address": "Field",
        }
        form = GamedayForm(
            data=data, context=GamedayFormContext(user, init_format=True)
        )
        assert form.is_valid(), form.errors
        return form, user

    def test_save_commit_false_does_not_persist(self):
        with self.assertNumQueries(29):  # QA:test_save_commit_false_does_not_persist
            form, user = self._form()
            gameday = form.save(commit=False)
            assert gameday.pk is None
            assert Gameday.objects.count() == 0
            assert gameday.author == user
            assert gameday.format == "INITIAL_EMPTY"
            assert gameday.status == Gameday.STATUS_PUBLISHED

    def test_save_commit_false_then_save_persists(self):
        with self.assertNumQueries(30):  # QA:test_save_commit_false_then_save_persists
            form, _ = self._form()
            gameday = form.save(commit=False)
            gameday.save()
            assert Gameday.objects.count() == 1
