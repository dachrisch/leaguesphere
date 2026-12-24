from http import HTTPStatus

from django.urls import reverse
from django.test import TestCase
from django_webtest import WebTest, DjangoWebtestResponse

from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from gamedays.tests.setup_factories.factories import TeamFactory
from roster.models import Playerlist, PlayerlistTransfer
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster
from roster.constants import (
    ROSTER_PLAYER_GAMES_LIST,
    ROSTER_LIST,
    ROSTER_PLAYER_CREATE,
    ROSTER_PLAYER_UPDATE,
    ROSTER_PLAYER_TRANSFER,
    ROSTER_TRANSFER_LIST,
)


def team_page(team, season=None):
    if season is None:
        return reverse(
            "club-team-dashboard", kwargs={"slug": team.club.slug, "pk": team.pk}
        )
    return reverse(
        "club-team-dashboard-season",
        kwargs={"slug": team.club.slug, "pk": team.pk, "season_id": season.pk},
    )


def _form_with_fields(response, *fields):
    """Pick the player form, not the site-header forms around it."""
    for form in response.forms.values():
        if all(field in form.fields for field in fields):
            return form
    raise AssertionError(f"no form with fields {fields!r}")


class TestPasscheckPlayerGamesList(WebTest):
    # query-assertion-exempt: a redirect reads no page data, and its auth/menu count depends on caches warmed by test order
    def test_the_retired_games_list_redirects_to_the_player_page(self):
        user = DBSetup().create_new_user("some staff user", is_staff=True)
        self.app.set_user(user)
        DbSetupRoster.create_playerlist_for_team()
        playerlist = Playerlist.objects.first()
        response: DjangoWebtestResponse = self.app.get(
            reverse(ROSTER_PLAYER_GAMES_LIST, kwargs={"pk": playerlist.pk})
        )
        assert response.status_code == HTTPStatus.FOUND
        assert "/roster/player/" in response.url


class TestRosterView(WebTest):
    def test_display_team_roster(self):
        user = DBSetup().create_new_user("some staff user", is_staff=True)
        self.app.set_user(user)
        team, _, _, _ = DbSetupRoster.create_playerlist_for_team()
        response: DjangoWebtestResponse = self.app.get(team_page(team))
        assert response.status_code == HTTPStatus.OK

    def test_unknown_team_returns_not_found(self):
        user = DBSetup().create_new_user("some staff user", is_staff=True)
        self.app.set_user(user)
        response: DjangoWebtestResponse = self.app.get(
            reverse(ROSTER_LIST, kwargs={"pk": 513}),
            expect_errors=True,
        )
        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_anonymous_visitor_does_not_see_pass_numbers(self):
        team, _, _, _ = DbSetupRoster.create_playerlist_for_team()
        response: DjangoWebtestResponse = self.app.get(team_page(team))
        assert response.status_code == HTTPStatus.OK
        content = response.text
        assert "Passnummer" not in content
        assert "7777777" not in content

    def test_staff_user_sees_pass_numbers(self):
        user = DBSetup().create_new_user("some staff user", is_staff=True)
        self.app.set_user(user)
        team, _, _, _ = DbSetupRoster.create_playerlist_for_team()
        response: DjangoWebtestResponse = self.app.get(team_page(team))
        assert response.status_code == HTTPStatus.OK
        content = response.text
        assert "Passnummer" in content
        assert "7777777" in content


class TestPlayerlistDeleteView(WebTest):
    # query-assertion-exempt: pre-existing test, not changed by R0-5 (file touched for the transfer approval gate)
    def test_display_team_roster(self):
        user = DBSetup().create_new_user("some staff user", is_staff=True)
        self.app.set_user(user)
        team, female, _, _ = DbSetupRoster.create_playerlist_for_team()
        from roster.constants import ROSTER_PLAYER_DELETE

        response: DjangoWebtestResponse = self.app.get(
            reverse(ROSTER_PLAYER_DELETE, kwargs={"pk": female.pk})
        )
        assert response.status_code == HTTPStatus.FOUND
        # Delete is a soft delete now: it hands over to the leave flow instead
        # of deleting the player (plan Phase 1, kept by the R2 move).
        assert response.url == f"/roster/player/{female.pk}/leave/"
        assert Playerlist.objects.filter(pk=female.pk).exists() is True


class TestPlayerlistCreateView(WebTest):

    # query-assertion-exempt: pre-existing test, not changed by R0-5 (file touched for the transfer approval gate)
    def test_create_player(self):
        user = DBSetup().create_new_user("CreatorTeam1", is_staff=False)
        team = DBSetup().create_teams("CreatorTeam", 1)[0]
        self.app.set_user(user)
        response: DjangoWebtestResponse = self.app.get(reverse(ROSTER_PLAYER_CREATE))
        assert response.status_code == HTTPStatus.OK
        form = _form_with_fields(response, "first_name")
        form["first_name"] = "Created First"
        form["last_name"] = "Created Last"
        form["pass_number"] = 7777777
        form["year_of_birth"] = 1982
        form["jersey_number"] = 5
        form["sex"] = 1
        response: DjangoWebtestResponse = form.submit().follow()
        assert response.status_code == HTTPStatus.OK
        assert response.request.path == reverse(ROSTER_PLAYER_CREATE)
        assert Playerlist.objects.filter(team=team).count() == 1


class TestCreatePageTeamPrefill(WebTest):

    # query-assertion-exempt: asserts an unknown team query is ignored, not a budget
    def test_an_unknown_team_query_is_ignored(self):
        user = DBSetup().create_new_user("prefill-bad-staff", is_staff=True)
        self.app.set_user(user)
        response = self.app.get(reverse(ROSTER_PLAYER_CREATE) + "?team=999999")
        assert response.status_code == HTTPStatus.OK
        assert response.context["form"].fields["team"].initial is None

    # query-assertion-exempt: asserts a non-numeric team query is ignored, not a budget
    def test_a_non_numeric_team_query_is_ignored(self):
        user = DBSetup().create_new_user("prefill-abc-staff", is_staff=True)
        self.app.set_user(user)
        response = self.app.get(reverse(ROSTER_PLAYER_CREATE) + "?team=abc")
        assert response.status_code == HTTPStatus.OK
        assert response.context["form"].fields["team"].initial is None

    # query-assertion-exempt: asserts the prefilled team field, not a budget
    def test_staff_gets_the_team_prefilled_from_the_roster_page_query(self):
        user = DBSetup().create_new_user("prefill-staff", is_staff=True)
        team = TeamFactory(name="Prefill Team", description="Prefill Team")
        self.app.set_user(user)
        roster_body = self.app.get(team_page(team)).text
        assert f"?team={team.pk}" in roster_body
        response = self.app.get(reverse(ROSTER_PLAYER_CREATE) + f"?team={team.pk}")
        assert response.status_code == HTTPStatus.OK
        assert response.context["form"].fields["team"].initial.pk == team.pk


class TestPlayerlistUpdateView(WebTest):
    # query-assertion-exempt: pre-existing test, not changed by R0-5 (file touched for the transfer approval gate)
    def test_update_player(self):
        user = DBSetup().create_new_user("CreatorTeam1", is_staff=False)
        team = DBSetup().create_teams("CreatorTeam", 1)[0]
        DbSetupRoster.create_playerlist_for_team(team)
        player = Playerlist.objects.first()
        self.app.set_user(user)
        response: DjangoWebtestResponse = self.app.get(
            reverse(ROSTER_PLAYER_UPDATE, kwargs={"pk": player.pk})
        )
        assert response.status_code == HTTPStatus.OK
        form = _form_with_fields(response, "first_name")
        form["first_name"] = "First Created"
        form["last_name"] = "Last Created"
        form["year_of_birth"] = 1982
        form["jersey_number"] = 5
        form["sex"] = 1
        response: DjangoWebtestResponse = form.submit().follow()
        assert response.status_code == HTTPStatus.OK
        assert response.request.path == team_page(team)
        first_player = Playerlist.objects.filter(team=team).first()
        assert first_player.player.person.first_name == "First Created"
        assert first_player.pk == player.pk


class TestPlayerlistTransferView(WebTest):

    # query-assertion-exempt: pre-existing test, not changed by R0-5 (file touched for the transfer approval gate)
    def test_init_transfer(self):
        user = DBSetup().create_new_user("CreatorTeam1", is_staff=False)
        team = DBSetup().create_teams("CreatorTeam", 1)[0]
        receiving_team = TeamFactory(name="Receiving Team")

        DbSetupRoster.create_playerlist_for_team(team)
        player = Playerlist.objects.first()
        self.app.set_user(user)
        response: DjangoWebtestResponse = self.app.get(
            reverse(ROSTER_PLAYER_TRANSFER, kwargs={"pk": player.pk})
        )
        assert response.status_code == HTTPStatus.OK
        form = _form_with_fields(response, "first_name")
        assert "disabled" in form.fields["first_name"][0].attrs
        form["new_team"].force_value([receiving_team.pk])
        form["confirm_landesverband"] = True
        response: DjangoWebtestResponse = form.submit(
            "action_type", value="pending"
        ).follow()
        assert response.status_code == HTTPStatus.OK
        assert response.request.path == reverse(ROSTER_TRANSFER_LIST)
        transfer_entry = PlayerlistTransfer.objects.filter(new_team=receiving_team.pk)
        assert transfer_entry.count() == 1


class TestTransferApprovalGate(TestCase):
    """R0-5: a team account cannot approve a transfer, its own included."""

    def _setup(self):
        user = DBSetup().create_new_user("CreatorTeam1", is_staff=False)
        team = DBSetup().create_teams("CreatorTeam", 1)[0]
        receiving_team = TeamFactory(name="Receiving Team")
        DbSetupRoster.create_playerlist_for_team(team)
        player = Playerlist.objects.first()
        url = reverse(ROSTER_PLAYER_TRANSFER, kwargs={"pk": player.pk})
        return user, receiving_team, player, url

    def test_a_team_account_cannot_approve_its_own_transfer(self):
        user, receiving_team, player, url = self._setup()
        PlayerlistTransfer.objects.create(current_team=player, new_team=receiving_team)
        self.client.force_login(user)
        pin_request_path_caches()
        with self.assertNumQueries(11):
            response = self.client.post(
                url, {"new_team": receiving_team.pk, "action_type": "approved"}
            )
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert PlayerlistTransfer.objects.get().status == "pending"

    def test_staff_still_approves(self):
        user, receiving_team, player, url = self._setup()
        staff = DBSetup().create_new_user("transfer-staff", is_staff=True)
        PlayerlistTransfer.objects.create(current_team=player, new_team=receiving_team)
        self.client.force_login(staff)
        pin_request_path_caches()
        # 36: the history payload records the status change, not team names.
        with self.assertNumQueries(39):
            response = self.client.post(
                url, {"new_team": receiving_team.pk, "action_type": "approved"}
            )
        assert response.status_code == HTTPStatus.FOUND
        assert PlayerlistTransfer.objects.get().status == "approved"


class TestTransferListView(WebTest):
    def test_display_pending_transfers(self):
        playerlist_transfer = DbSetupRoster.create_player_transfer(2)
        response: DjangoWebtestResponse = self.app.get(reverse(ROSTER_TRANSFER_LIST))
        assert response.status_code == HTTPStatus.OK
        assert len(response.context["object_list"]) == 2
        # newest first: the inbox shows the latest release on top
        assert response.context["object_list"].first().pk == playerlist_transfer[1].pk
        assert "****" in response.text


class TestRosterListMarkersAndPendingBadge(TestCase):
    def setUp(self):
        pin_request_path_caches()
        self.team = DBSetup().create_teams("MarkerListTeam", 1)[0]
        self.staff = DBSetup().create_new_user("marker-list-staff", is_staff=True)
        from roster.tests.setup_factories.factories_roster import PlayerlistFactory

        self.row = PlayerlistFactory(
            team=self.team,
            jersey_number=7,
            player__pass_number="12345",
            player__person__first_name="Mara",
            player__person__last_name="Marker",
        )
        self.player = self.row.player
        self.player.foreigner_marker = True
        self.player.has_youth_pass = True
        self.player.save(update_fields=["foreigner_marker", "has_youth_pass"])
        self.url = team_page(self.team)

    # query-assertion-exempt: asserts the rendered markers and badge, not a budget
    def test_markers_are_visible_and_pending_badge_vanishes_after_approval(self):
        from roster.service.pass_number_service import PassNumberService

        request = PassNumberService().request_change(
            self.row,
            number="99999",
            note="Wechsel",
            actor=DBSetup().create_new_user(self.team.name, is_staff=False),
        )
        self.client.force_login(self.staff)
        body = self.client.get(self.url).content.decode()
        assert "Änderung offen" in body
        assert 'title="A – Ausländerkennzeichnung">A</span>' in body
        assert 'title="J – Jugendpass">J</span>' in body
        assert '<th scope="col">A</th>' in body
        assert '<th scope="col">J</th>' in body
        PassNumberService().decide(request, self.staff, True, note="ok")
        body = self.client.get(self.url).content.decode()
        assert "Änderung offen" not in body
        assert "99999" in body
