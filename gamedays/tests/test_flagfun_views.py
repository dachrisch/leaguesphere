"""Flag & Fun registration page tests (#3134).

Covers the signed-in index visibility, create/edit/withdraw routes, the
association overview, the team autocomplete JSON, and the association/team
permission matrix. Write paths are checked against the service's stored rows
and analytics-free views.
"""

from datetime import date
from http import HTTPStatus
from types import SimpleNamespace

from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase
from django.urls import reverse

from access.models import SYSTEM
from access.tests.world import World
from gamedays.menu import GamedaysMenuTeam
from gamedays.models import (
    FlagFunRegistration,
    FlagFunRegistrationReferee,
    FlagFunRegistrationTeam,
    Team,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.models import Official


class FlagFunViewsBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        Team.objects.filter(pk=cls.w.x.pk).update(association=cls.w.association)
        Team.objects.filter(pk=cls.w.z.pk).update(association=cls.w.association2)
        cls.w.x.association = cls.w.association
        cls.w.y.association = None
        cls.w.z.association = cls.w.association2
        cls.submitter = cls.w.user_with(
            "view-submitter", preset="TEAM_MANAGER", team=cls.w.x
        ).user
        cls.team_account = cls.w.user_with(
            "view-team-account", preset="TEAM_ACCOUNT", team=cls.w.x
        ).user
        cls.manual_manager = cls.w.user_with(
            "view-manual-manager", preset="TEAM_MANAGER", team=cls.w.y
        ).user
        cls.other_team_manager = cls.w.user_with(
            "view-other-team-manager", preset="TEAM_MANAGER", team=cls.w.z
        ).user
        cls.sys_admin = cls.w.user_with("view-sys-admin", preset="SYSTEM_ADMIN").user
        cls.assoc_manager = cls.w.user_with(
            "view-assoc-manager",
            preset="ASSOCIATION_MANAGER",
            association=cls.w.association,
        ).user
        cls.other_assoc_manager = cls.w.user_with(
            "view-other-assoc-manager",
            preset="ASSOCIATION_MANAGER",
            association=cls.w.association2,
        ).user
        cls.league_admin = cls.w.user_with(
            "view-league-admin", preset="LEAGUE_ADMIN", league=cls.w.a
        ).user
        cls.unrelated = User.objects.create_user("view-unrelated")
        cls.official_alice = Official.objects.create(
            first_name="Alice", last_name="Ref", team=cls.w.z
        )
        cls.official_bob = Official.objects.create(
            first_name="Bob", last_name="Whistle", team=cls.w.z
        )

    def setUp(self):
        pin_request_path_caches()

    def registration(self, **overrides):
        values = {
            "team": self.w.x,
            "association": self.w.association,
            "tournament_name": "Spring Cup",
            "date_from": date(2026, 5, 1),
            "date_to": date(2026, 5, 3),
            "comment": "Seed us please",
            "is_international": True,
            "contact_user": self.submitter,
            "contact_name": "View Submitter",
            "created_by": self.submitter,
        }
        values.update(overrides)
        return FlagFunRegistration.objects.create(**values)


class FlagFunIndexViewTest(FlagFunViewsBase):
    # query-assertion-exempt: visibility matrix; the flat page budget is pinned below
    def test_index_requires_login(self):
        response = self.client.get(reverse("flagfun-index"))
        assert response.status_code == HTTPStatus.FOUND
        assert reverse("login") in response["Location"]

    # query-assertion-exempt: visibility matrix
    def test_index_lists_manageable_team_and_own_created_active_registrations(self):
        visible_team = self.registration(tournament_name="Team X Cup")
        own_other_team = self.registration(
            team=self.w.y,
            association=self.w.association,
            tournament_name="Own Y Cup",
            created_by=self.submitter,
        )
        hidden_other = self.registration(
            team=self.w.z,
            association=self.w.association2,
            tournament_name="Hidden Z Cup",
            created_by=self.other_team_manager,
        )
        withdrawn = self.registration(
            tournament_name="Withdrawn Cup",
            withdrawn_at="2026-04-01T10:00:00+00:00",
        )
        self.client.force_login(self.submitter)
        response = self.client.get(reverse("flagfun-index"))
        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "Team X Cup" in content
        assert "Own Y Cup" in content
        assert "Hidden Z Cup" not in content
        assert "Withdrawn Cup" not in content
        assert visible_team.pk in [
            entry["registration"].pk for entry in response.context["entries"]
        ]
        assert own_other_team.pk in [
            entry["registration"].pk for entry in response.context["entries"]
        ]
        assert hidden_other.pk not in [
            entry["registration"].pk for entry in response.context["entries"]
        ]
        assert withdrawn.pk not in [
            entry["registration"].pk for entry in response.context["entries"]
        ]
        assert "Team anmelden" in content

    # query-assertion-exempt: index content/context outcome
    def test_index_explains_when_actor_has_no_manageable_teams(self):
        self.registration()
        self.client.force_login(self.assoc_manager)
        response = self.client.get(reverse("flagfun-index"))
        assert response.status_code == HTTPStatus.OK
        assert response.context["has_manageable_teams"] is False
        assert response.context["entries"] == []
        content = response.content.decode()
        assert "Du bist für kein Team berechtigt" in content
        assert reverse("flagfun-create") not in content

    # query-assertion-exempt: index association link visibility matrix
    def test_index_links_only_association_overviews_the_actor_may_open(self):
        self.client.force_login(self.assoc_manager)
        response = self.client.get(reverse("flagfun-index"))
        assert [a.pk for a in response.context["associations"]] == [
            self.w.association.pk
        ]
        content = response.content.decode()
        assert (
            reverse("flagfun-association", kwargs={"pk": self.w.association.pk})
            in content
        )
        assert (
            reverse("flagfun-association", kwargs={"pk": self.w.association2.pk})
            not in content
        )

        self.client.force_login(self.sys_admin)
        response = self.client.get(reverse("flagfun-index"))
        assert {a.pk for a in response.context["associations"]} == {
            self.w.association.pk,
            self.w.association2.pk,
        }

    # query-assertion-exempt: the flat index budget is pinned separately
    def test_index_omits_association_links_without_manage_scope(self):
        self.client.force_login(self.submitter)
        response = self.client.get(reverse("flagfun-index"))
        assert response.context["associations"] == []

    def test_index_page_query_count_is_flat(self):
        self.registration()
        self.client.force_login(self.submitter)
        self.client.get(reverse("flagfun-index"))  # warm session/user caches
        pin_request_path_caches()
        with self.assertNumQueries(8):
            response = self.client.get(reverse("flagfun-index"))
        assert response.status_code == HTTPStatus.OK

    def test_index_page_query_count_does_not_grow_with_rows(self):
        for index in range(4):
            registration = self.registration(tournament_name=f"Cup {index}")
            FlagFunRegistrationTeam.objects.create(
                registration=registration, team=self.w.y
            )
            FlagFunRegistrationReferee.objects.create(
                registration=registration,
                official_id=self.official_alice.pk,
                name="Alice Ref",
            )
        self.client.force_login(self.submitter)
        self.client.get(reverse("flagfun-index"))
        pin_request_path_caches()
        with self.assertNumQueries(8):
            response = self.client.get(reverse("flagfun-index"))
        assert response.status_code == HTTPStatus.OK


class FlagFunCreateViewTest(FlagFunViewsBase):
    def create_payload(self, **overrides):
        payload = {
            "team": str(self.w.x.pk),
            "tournament_name": "Summer Flag Cup",
            "date_from": "2026-07-01",
            "date_to": "2026-07-03",
            "comment": "Please seed us",
            "is_international": "on",
            "additional_team_name": [],
            "additional_referee_official": [],
            "additional_referee_name": [],
        }
        payload.update(overrides)
        return payload

    # query-assertion-exempt: access outcome; create page budget is pinned below
    def test_create_get_requires_login_and_a_manageable_team(self):
        response = self.client.get(reverse("flagfun-create"))
        assert response.status_code == HTTPStatus.FOUND
        assert reverse("login") in response["Location"]
        for user in (self.assoc_manager, self.unrelated, self.league_admin):
            self.client.force_login(user)
            response = self.client.get(reverse("flagfun-create"))
            assert response.status_code == HTTPStatus.FORBIDDEN
            response = self.client.post(
                reverse("flagfun-create"),
                {"team": str(self.w.x.pk), "tournament_name": "Nope"},
            )
            assert response.status_code == HTTPStatus.FORBIDDEN

    # query-assertion-exempt: form prefill/rendering outcome
    def test_create_get_prefills_team_and_limits_selector_and_shows_suggestions(
        self,
    ):
        self.registration(tournament_name="Existing Spring Cup")
        self.client.force_login(self.submitter)
        response = self.client.get(reverse("flagfun-create") + f"?team={self.w.x.pk}")
        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        form = response.context["form"]
        assert form["team"].value() == str(self.w.x.pk)
        choices = list(form.fields["team"].choices)
        assert [value for value, _label in choices] == ["", str(self.w.x.pk)]
        assert "Existing Spring Cup" in content
        assert "Alice Ref" in content
        assert form.fields["tournament_name"].widget.attrs["list"] == (
            "flagfun-tournament-suggestions"
        )
        assert response.context["selected_team"] == self.w.x
        unknown = self.client.get(reverse("flagfun-create") + "?team=999999")
        assert unknown.status_code == HTTPStatus.OK
        assert unknown.context["selected_team"] is None
        assert unknown.context["form"]["team"].value() is None

    # query-assertion-exempt: access outcome
    def test_create_post_with_unmanageable_team_is_forbidden(self):
        self.client.force_login(self.submitter)
        response = self.client.post(
            reverse("flagfun-create"), self.create_payload(team=str(self.w.y.pk))
        )
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert FlagFunRegistration.objects.count() == 0

    # query-assertion-exempt: create write outcome; write cost covered in service tests
    def test_create_post_derives_association_and_stores_known_and_free_rows(self):
        Team.objects.filter(pk=self.w.y.pk).update(display_name="Guest Y Display")
        self.w.y.display_name = "Guest Y Display"
        self.w.y.description = "Guest Y Description"
        self.client.force_login(self.submitter)
        payload = self.create_payload(
            association=str(self.w.association2.pk),  # ignored: team wins
            additional_team_name=[
                "Guest Y Display",
                "Z",
                "Free Text Team",
                "   ",
            ],
            additional_referee_official=[str(self.official_alice.pk), "", ""],
            additional_referee_name=["", "Free Ref", " "],
        )
        response = self.client.post(reverse("flagfun-create"), payload)
        assert response.status_code == HTTPStatus.FOUND
        assert response.url == reverse("flagfun-index")
        registration = FlagFunRegistration.objects.get()
        assert registration.team == self.w.x
        assert registration.association == self.w.association
        assert registration.tournament_name == "Summer Flag Cup"
        assert registration.date_from == date(2026, 7, 1)
        assert registration.date_to == date(2026, 7, 3)
        assert registration.comment == "Please seed us"
        assert registration.is_international is True
        assert registration.contact_user == self.submitter
        assert registration.created_by == self.submitter
        assert sorted(
            ((row.team_id or 0), row.name)
            for row in registration.additional_teams.all()
        ) == sorted(
            [
                (self.w.y.pk, ""),
                (self.w.z.pk, ""),
                (0, "Free Text Team"),
            ]
        )
        assert len(list(registration.additional_teams.all())) == 3
        assert sorted(
            ((row.official_id or 0), row.name)
            for row in registration.additional_referees.all()
        ) == sorted(
            [
                (self.official_alice.pk, "Alice Ref"),
                (0, "Free Ref"),
            ]
        )

    # query-assertion-exempt: create write outcome
    def test_create_post_manual_association_required_when_team_has_none(self):
        self.client.force_login(self.manual_manager)
        missing = self.client.post(
            reverse("flagfun-create"),
            self.create_payload(team=str(self.w.y.pk), association=""),
        )
        assert missing.status_code == HTTPStatus.OK
        assert FlagFunRegistration.objects.count() == 0
        # an association the actor does not manage is refused on the save path
        unmanaged = self.client.post(
            reverse("flagfun-create"),
            self.create_payload(
                team=str(self.w.y.pk),
                association=str(self.w.association2.pk),
            ),
        )
        assert unmanaged.status_code == HTTPStatus.OK
        assert FlagFunRegistration.objects.count() == 0
        # granting the manage scope on the association makes it accepted
        from access.models import Grant, SYSTEM

        Grant.objects.grant(
            self.manual_manager,
            preset="ASSOCIATION_MANAGER",
            association=self.w.association,
            by=SYSTEM,
        )
        response = self.client.post(
            reverse("flagfun-create"),
            self.create_payload(
                team=str(self.w.y.pk),
                association=str(self.w.association.pk),
            ),
        )
        assert response.status_code == HTTPStatus.FOUND
        registration = FlagFunRegistration.objects.get()
        assert registration.team == self.w.y
        assert registration.association == self.w.association

    # query-assertion-exempt: validation outcome
    def test_create_validation_error_rerenders_entered_values(self):
        self.client.force_login(self.submitter)
        payload = self.create_payload(
            date_from="2026-07-03",
            date_to="2026-07-01",
            additional_team_name=["Some Free Team"],
            additional_referee_official=[str(self.official_alice.pk)],
            additional_referee_name=["Also Name"],
        )
        response = self.client.post(reverse("flagfun-create"), payload)
        assert response.status_code == HTTPStatus.OK
        assert FlagFunRegistration.objects.count() == 0
        content = response.content.decode()
        assert "Summer Flag Cup" in content
        assert "Some Free Team" in content
        assert "Also Name" in content
        assert response.context["form"].errors

    # query-assertion-exempt: validation outcome for duplicate known team row
    def test_create_duplicate_known_team_rerenders_service_error(self):
        Team.objects.filter(pk=self.w.y.pk).update(description="Guest Y")
        self.client.force_login(self.submitter)
        response = self.client.post(
            reverse("flagfun-create"),
            self.create_payload(
                additional_team_name=["Guest Y", "Guest Y"],
            ),
        )
        assert response.status_code == HTTPStatus.OK
        assert FlagFunRegistration.objects.count() == 0
        assert response.context["form"].non_field_errors()

    # query-assertion-exempt: validation outcome for missing team
    def test_create_missing_team_is_a_form_error(self):
        self.client.force_login(self.submitter)
        response = self.client.post(
            reverse("flagfun-create"), self.create_payload(team="")
        )
        assert response.status_code == HTTPStatus.OK
        assert FlagFunRegistration.objects.count() == 0
        assert response.context["form"].errors["team"]

    # query-assertion-exempt: validation outcome for referee pair rule
    def test_create_referee_row_needs_either_known_or_free_text(self):
        self.client.force_login(self.submitter)
        response = self.client.post(
            reverse("flagfun-create"),
            self.create_payload(
                additional_referee_official=[str(self.official_alice.pk)],
                additional_referee_name=["Both"],
            ),
        )
        assert response.status_code == HTTPStatus.OK
        assert FlagFunRegistration.objects.count() == 0
        assert response.context["form"].non_field_errors()
        unknown = self.client.post(
            reverse("flagfun-create"),
            self.create_payload(
                additional_referee_official=["999999"],
                additional_referee_name=[""],
            ),
        )
        assert unknown.status_code == HTTPStatus.OK
        assert FlagFunRegistration.objects.count() == 0
        malformed = self.client.post(
            reverse("flagfun-create"),
            self.create_payload(
                additional_referee_official=["not-an-id"],
                additional_referee_name=[""],
            ),
        )
        assert malformed.status_code == HTTPStatus.OK
        assert FlagFunRegistration.objects.count() == 0

    # query-assertion-exempt: create page budget pinned here
    def test_create_get_query_count_is_flat(self):
        self.client.force_login(self.submitter)
        self.client.get(reverse("flagfun-create"))
        pin_request_path_caches()
        with self.assertNumQueries(7):
            response = self.client.get(reverse("flagfun-create"))
        assert response.status_code == HTTPStatus.OK


class FlagFunEditViewTest(FlagFunViewsBase):
    def edit_payload(self, **overrides):
        payload = {
            "tournament_name": "Edited Cup",
            "date_from": "2026-08-01",
            "date_to": "2026-08-02",
            "comment": "Updated comment",
            "is_international": "",
            "additional_team_name": ["Free Edited Team"],
            "additional_referee_official": [str(self.official_bob.pk), ""],
            "additional_referee_name": ["", "Edited Free Ref"],
        }
        payload.update(overrides)
        return payload

    # query-assertion-exempt: permission matrix over fixed objects
    def test_edit_permission_matrix(self):
        registration = self.registration()
        url = reverse("flagfun-edit", kwargs={"pk": registration.pk})
        allowed = (self.submitter, self.sys_admin, self.assoc_manager)
        for user in allowed:
            self.client.force_login(user)
            response = self.client.get(url)
            assert response.status_code == HTTPStatus.OK, user.username
        denied = (
            self.other_assoc_manager,
            self.league_admin,
            self.unrelated,
            self.other_team_manager,
        )
        for user in denied:
            self.client.force_login(user)
            response = self.client.get(url)
            assert response.status_code == HTTPStatus.FORBIDDEN, user.username
            response = self.client.post(url, self.edit_payload())
            assert response.status_code == HTTPStatus.FORBIDDEN, user.username
        self.client.logout()
        response = self.client.get(url)
        assert response.status_code == HTTPStatus.FOUND
        assert reverse("login") in response["Location"]

    # query-assertion-exempt: edit GET rendering outcome
    def test_edit_get_prefills_fields_and_immutable_team_and_association(self):
        registration = self.registration()
        FlagFunRegistrationTeam.objects.create(registration=registration, team=self.w.y)
        FlagFunRegistrationTeam.objects.create(
            registration=registration, name="Free Old Team"
        )
        FlagFunRegistrationReferee.objects.create(
            registration=registration,
            official_id=self.official_alice.pk,
            name="Alice Ref",
        )
        FlagFunRegistrationReferee.objects.create(
            registration=registration, name="Old Free Ref"
        )
        FlagFunRegistrationReferee.objects.create(
            registration=registration,
            official_id=999999,
            name="Legacy Official",
        )
        self.client.force_login(self.submitter)
        response = self.client.get(
            reverse("flagfun-edit", kwargs={"pk": registration.pk})
        )
        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "Spring Cup" in content
        assert self.w.x.description in content
        assert self.w.association.abbr in content
        assert "Guest Y Description" in content or self.w.y.description in content
        assert "Free Old Team" in content
        assert "Old Free Ref" in content
        assert "Legacy Official" in content
        assert f'name="team"' not in content
        assert f'name="association"' not in content

    # query-assertion-exempt: edit write outcome; write cost covered in service tests
    def test_edit_replaces_rows_and_keeps_team_and_association(self):
        registration = self.registration()
        FlagFunRegistrationTeam.objects.create(registration=registration, team=self.w.y)
        FlagFunRegistrationReferee.objects.create(
            registration=registration, name="Old Free Ref"
        )
        self.client.force_login(self.assoc_manager)
        response = self.client.post(
            reverse("flagfun-edit", kwargs={"pk": registration.pk}),
            self.edit_payload(
                team=str(self.w.z.pk),
                association=str(self.w.association2.pk),
            ),
        )
        assert response.status_code == HTTPStatus.FOUND
        registration.refresh_from_db()
        assert registration.tournament_name == "Edited Cup"
        assert registration.date_from == date(2026, 8, 1)
        assert registration.date_to == date(2026, 8, 2)
        assert registration.comment == "Updated comment"
        assert registration.is_international is False
        assert registration.team == self.w.x
        assert registration.association == self.w.association
        assert [
            (row.team_id, row.name) for row in registration.additional_teams.all()
        ] == [(None, "Free Edited Team")]
        assert [
            (row.official_id, row.name)
            for row in registration.additional_referees.all()
        ] == [
            (self.official_bob.pk, "Bob Whistle"),
            (None, "Edited Free Ref"),
        ]

    # query-assertion-exempt: edit write outcome; write cost covered in service tests
    def test_edit_without_row_fields_preserves_existing_children(self):
        registration = self.registration()
        FlagFunRegistrationTeam.objects.create(registration=registration, team=self.w.y)
        FlagFunRegistrationReferee.objects.create(
            registration=registration, name="Keep This Ref"
        )
        self.client.force_login(self.submitter)
        response = self.client.post(
            reverse("flagfun-edit", kwargs={"pk": registration.pk}),
            {
                "tournament_name": "Only Fields Cup",
                "date_from": "2026-08-01",
                "date_to": "",
                "comment": "",
                "is_international": "",
            },
        )
        assert response.status_code == HTTPStatus.FOUND
        registration.refresh_from_db()
        assert registration.tournament_name == "Only Fields Cup"
        assert list(registration.additional_teams.values_list("team_id", "name")) == [
            (self.w.y.pk, "")
        ]
        assert list(
            registration.additional_referees.values_list("official_id", "name")
        ) == [(None, "Keep This Ref")]

    # query-assertion-exempt: validation outcome
    def test_edit_validation_error_rerenders_without_saving(self):
        registration = self.registration()
        self.client.force_login(self.submitter)
        response = self.client.post(
            reverse("flagfun-edit", kwargs={"pk": registration.pk}),
            self.edit_payload(date_to="2026-07-01", date_from="2026-08-01"),
        )
        assert response.status_code == HTTPStatus.OK
        registration.refresh_from_db()
        assert registration.tournament_name == "Spring Cup"
        assert "Edited Cup" in response.content.decode()
        assert response.context["form"].errors

    # query-assertion-exempt: withdrawn refusal outcome
    def test_withdrawn_registration_cannot_be_edited(self):
        registration = self.registration(withdrawn_at="2026-04-01T10:00:00+00:00")
        self.client.force_login(self.submitter)
        url = reverse("flagfun-edit", kwargs={"pk": registration.pk})
        assert self.client.get(url).status_code == HTTPStatus.FORBIDDEN
        assert (
            self.client.post(url, self.edit_payload()).status_code
            == HTTPStatus.FORBIDDEN
        )


class FlagFunWithdrawViewTest(FlagFunViewsBase):
    # query-assertion-exempt: method/authentication outcome
    def test_withdraw_is_post_only_and_requires_permission(self):
        registration = self.registration()
        url = reverse("flagfun-withdraw", kwargs={"pk": registration.pk})
        self.client.force_login(self.submitter)
        assert self.client.get(url).status_code == HTTPStatus.METHOD_NOT_ALLOWED
        self.client.logout()
        response = self.client.post(url)
        assert response.status_code == HTTPStatus.FOUND
        assert reverse("login") in response["Location"]
        for user in (self.other_assoc_manager, self.league_admin, self.unrelated):
            self.client.force_login(user)
            response = self.client.post(url)
            assert response.status_code == HTTPStatus.FORBIDDEN, user.username
        registration.refresh_from_db()
        assert registration.withdrawn_at is None

    # query-assertion-exempt: withdraw write outcome
    def test_withdraw_soft_withdraws_and_hides_registration(self):
        registration = self.registration()
        self.client.force_login(self.submitter)
        response = self.client.post(
            reverse("flagfun-withdraw", kwargs={"pk": registration.pk})
        )
        assert response.status_code == HTTPStatus.FOUND
        assert response.url == reverse("flagfun-index")
        registration.refresh_from_db()
        assert registration.withdrawn_at is not None
        assert registration.withdrawn_by == self.submitter
        index = self.client.get(reverse("flagfun-index"))
        assert "Spring Cup" not in index.content.decode()
        again = self.client.post(
            reverse("flagfun-withdraw", kwargs={"pk": registration.pk})
        )
        assert again.status_code == HTTPStatus.FOUND

    # query-assertion-exempt: redirect safety outcome
    def test_withdraw_honours_only_safe_next(self):
        registration = self.registration()
        self.client.force_login(self.assoc_manager)
        url = reverse("flagfun-withdraw", kwargs={"pk": registration.pk})
        unsafe = self.client.post(url, {"next": "https://evil.example/"})
        assert unsafe.status_code == HTTPStatus.FOUND
        assert unsafe.url == reverse("flagfun-index")
        registration.refresh_from_db()
        assert registration.withdrawn_at is not None
        second = self.registration(tournament_name="Second Cup")
        safe = self.client.post(
            reverse("flagfun-withdraw", kwargs={"pk": second.pk}),
            {"next": reverse("flagfun-index")},
        )
        assert safe.url == reverse("flagfun-index")


class FlagFunAssociationViewTest(FlagFunViewsBase):
    # query-assertion-exempt: permission/404 outcome matrix
    def test_association_overview_access_matrix(self):
        self.registration()
        url = reverse("flagfun-association", kwargs={"pk": self.w.association.pk})
        self.client.force_login(self.assoc_manager)
        assert self.client.get(url).status_code == HTTPStatus.OK
        self.client.force_login(self.sys_admin)
        assert self.client.get(url).status_code == HTTPStatus.OK
        for user in (
            self.other_assoc_manager,
            self.league_admin,
            self.unrelated,
            self.submitter,
        ):
            self.client.force_login(user)
            assert (
                self.client.get(url).status_code == HTTPStatus.FORBIDDEN
            ), user.username
        self.client.force_login(self.sys_admin)
        missing = reverse("flagfun-association", kwargs={"pk": 999999})
        assert self.client.get(missing).status_code == HTTPStatus.NOT_FOUND
        self.client.logout()
        response = self.client.get(url)
        assert response.status_code == HTTPStatus.FOUND
        assert reverse("login") in response["Location"]

    # query-assertion-exempt: overview content outcome
    def test_association_overview_lists_only_active_registrations_of_its_association(
        self,
    ):
        registration = self.registration(
            tournament_name="Assoc Cup",
            comment="Private comment visible to manager",
            contact_name="Contact Person",
        )
        FlagFunRegistrationTeam.objects.create(registration=registration, team=self.w.y)
        FlagFunRegistrationTeam.objects.create(
            registration=registration, name="Extra Team"
        )
        FlagFunRegistrationReferee.objects.create(
            registration=registration,
            official_id=self.official_alice.pk,
            name="Alice Ref",
        )
        self.registration(
            team=self.w.z,
            association=self.w.association2,
            tournament_name="Other Assoc Cup",
            created_by=self.other_team_manager,
        )
        self.registration(
            tournament_name="Withdrawn Assoc Cup",
            withdrawn_at="2026-04-01T10:00:00+00:00",
        )
        self.client.force_login(self.assoc_manager)
        response = self.client.get(
            reverse("flagfun-association", kwargs={"pk": self.w.association.pk})
        )
        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "Assoc Cup" in content
        assert "Contact Person" in content
        assert "Private comment visible to manager" in content
        assert "Extra Team" in content
        assert "Alice Ref" in content
        assert self.w.y.description in content
        assert "Other Assoc Cup" not in content
        assert "Withdrawn Assoc Cup" not in content
        assert reverse("flagfun-edit", kwargs={"pk": registration.pk}) in content
        assert reverse("flagfun-withdraw", kwargs={"pk": registration.pk}) in content

    def test_association_overview_query_count_is_flat(self):
        for index in range(3):
            registration = self.registration(tournament_name=f"Assoc Cup {index}")
            FlagFunRegistrationTeam.objects.create(
                registration=registration, team=self.w.y
            )
            FlagFunRegistrationReferee.objects.create(
                registration=registration, name=f"Ref {index}"
            )
        self.client.force_login(self.assoc_manager)
        self.client.get(
            reverse("flagfun-association", kwargs={"pk": self.w.association.pk})
        )
        pin_request_path_caches()
        with self.assertNumQueries(8):
            response = self.client.get(
                reverse("flagfun-association", kwargs={"pk": self.w.association.pk})
            )
        assert response.status_code == HTTPStatus.OK


class FlagFunAutocompleteViewTest(FlagFunViewsBase):
    # query-assertion-exempt: auth/search outcome
    def test_autocomplete_requires_login_and_searches_public_teams(self):
        url = reverse("flagfun-autocomplete-teams")
        response = self.client.get(url, {"q": "X"})
        assert response.status_code == HTTPStatus.FOUND
        assert reverse("login") in response["Location"]
        dummy = Team.objects.create(
            name="Dummy Search Team",
            description="Dummy Search Team",
            location="dummy",
        )
        self.client.force_login(self.submitter)
        payload = self.client.get(url, {"q": "View"}).json()
        assert payload["results"] == []
        payload = self.client.get(url, {"q": "X"}).json()
        assert [row["id"] for row in payload["results"]] == [self.w.x.pk]
        assert payload["results"][0]["label"] == self.w.x.description
        Team.objects.filter(pk=self.w.y.pk).update(
            description="Searchable Display Team", display_name="Trig Display"
        )
        # submitter manages w.x only; w.y is public but unmanaged -> excluded
        payload = self.client.get(url, {"q": "Trig"}).json()
        assert [row["id"] for row in payload["results"]] == []
        assert dummy.pk not in [row["id"] for row in payload["results"]]

    def test_autocomplete_empty_query_returns_no_results(self):
        self.client.force_login(self.submitter)
        with self.assertNumQueries(2):
            payload = self.client.get(
                reverse("flagfun-autocomplete-teams"), {"q": "  "}
            ).json()
        assert payload == {"results": []}

    def test_autocomplete_query_count_is_stable(self):
        self.client.force_login(self.submitter)
        with self.assertNumQueries(4):
            response = self.client.get(
                reverse("flagfun-autocomplete-teams"), {"q": "X"}
            )
        assert response.status_code == HTTPStatus.OK

    def test_autocomplete_only_lists_manageable_teams(self):
        # submitter manages w.x only; an unmanaged team matching the query must
        # not be offered even though it is public.
        Team.objects.create(
            name="ZZZ Unmanaged Team",
            description="ZZZ Unmanaged Team",
            location="x",
        )
        self.client.force_login(self.submitter)
        payload = self.client.get(
            reverse("flagfun-autocomplete-teams"), {"q": "ZZZ"}
        ).json()
        assert [row["id"] for row in payload["results"]] == []


class FlagFunMenuTest(TestCase):
    def test_team_menu_shows_flagfun_to_signed_in_users(self):
        request = RequestFactory().get("/")
        request.user = SimpleNamespace(is_authenticated=True)
        with self.assertNumQueries(0):
            items = GamedaysMenuTeam().get_menu_items(request)
        assert [item["url"] for item in items] == [
            reverse("venue-map-page"),
            reverse("flagfun-index"),
        ]
        assert items[1]["key"] == "gamedays.menu.flagfun"

    def test_team_menu_keeps_anonymous_menu_unchanged(self):
        request = RequestFactory().get("/")
        request.user = SimpleNamespace(is_authenticated=False)
        with self.assertNumQueries(0):
            items = GamedaysMenuTeam().get_menu_items(request)
        assert [item["url"] for item in items] == [reverse("venue-map-page")]
