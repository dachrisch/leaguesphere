"""League-manager team creation reusing the leave-rename form template."""

from django.contrib.auth.models import AnonymousUser, User
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils.translation import override

from access.service.rollout import set_rollout
from access.tests.world import World
from gamedays.models import Club, ClubHistoryEntry, SeasonLeagueTeam, Team
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from teammanager.team_create import TeamCreateForm, manageable_leagues


@override_settings(AUTHZ_CONTEXT=True)
class TeamCreateViewTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.la = cls.w.user_with(
            "create-la", preset="LEAGUE_ADMIN", league=cls.w.a
        ).user
        cls.other_la = cls.w.user_with(
            "create-la-b", preset="LEAGUE_ADMIN", league=cls.w.b
        ).user
        cls.tm = cls.w.user_with("create-tm", preset="TEAM_MANAGER", team=cls.w.x).user
        cls.regular = User.objects.create_user("create-regular")
        cls.staff = User.objects.create_user("create-staff", is_staff=True)

    def setUp(self):
        pin_request_path_caches()
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        set_rollout(league=self.w.b, area="gamedays", mode="on")

    def url(self):
        return reverse("team-create")

    def form_data(self, **overrides):
        data = {
            "league": self.w.a.pk,
            "destination_club": self.w.club_a.pk,
            "new_name": "Neues Team",
            "new_description": "Neues Team Lang",
            "new_display_name": "Neues Brand",
        }
        data.update(overrides)
        return data

    # query-assertion-exempt: access matrix outcome
    def test_access_matrix(self):
        assert self.client.get(self.url()).status_code == 302
        for user, expected in (
            (self.la, 200),
            (self.other_la, 200),
            (self.tm, 403),
            (self.regular, 403),
        ):
            self.client.force_login(user)
            assert self.client.get(self.url()).status_code == expected, user

        set_rollout(league=self.w.a, area="gamedays", mode="off")
        set_rollout(league=self.w.b, area="gamedays", mode="off")
        self.client.force_login(self.staff)
        assert self.client.get(self.url()).status_code == 200
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        set_rollout(league=self.w.b, area="gamedays", mode="on")
        self.client.force_login(self.regular)
        assert self.client.get(self.url()).status_code == 403

    # query-assertion-exempt: template rendering outcome
    def test_form_reuses_leave_rename_template_without_reason_or_date(self):
        self.client.force_login(self.la)
        with override("de"):
            response = self.client.get(self.url())
        content = response.content.decode()
        assert response.status_code == 200
        assert "team_leave_rename_form.html" in [t.name for t in response.templates]
        assert "Neues Team anlegen" in content
        assert 'name="new_name"' in content
        assert 'name="new_description"' in content
        assert 'name="new_display_name"' in content
        assert 'name="destination_club"' in content
        assert 'name="new_club_name"' in content
        assert 'name="league"' in content
        assert 'name="reason"' not in content
        assert 'name="effective_date"' not in content
        assert "Neuen Verein anlegen" in content
        assert 'id="new-club-section"' in content
        assert "teammanager." not in content
        assert "/dal/club" in content
        assert "select2" in content
        assert "league_manager/css/dal.css" in content
        assert "Verein suchen" in content
        leagues = list(response.context["form"].fields["league"].queryset)
        assert leagues == [self.w.a]

    # query-assertion-exempt: searchable club picker endpoint outcome
    def test_club_autocomplete_searches_public_clubs(self):
        Club.objects.create(name="Adler Nord", slug="adler-nord")
        Club.objects.create(name="dummy", slug="dummy")
        response = self.client.get("/dal/club/", {"q": "Adler"})
        assert response.status_code == 200
        labels = [entry["text"] for entry in response.json()["results"]]
        assert "Adler Nord" in labels
        assert "dummy" not in labels

    # query-assertion-exempt: write outcome and audit row
    def test_creates_a_team_for_an_existing_club_and_enters_the_season(self):
        self.client.force_login(self.la)
        with override("de"):
            response = self.client.post(self.url(), self.form_data())
        assert response.status_code == 302
        team = Team.objects.get(name="Neues Team")
        assert team.description == "Neues Team Lang"
        assert team.display_name == "Neues Brand"
        assert team.club == self.w.club_a
        assert team.association_id == self.w.club_a.association_id
        assert response["Location"] == reverse(
            "club-team-dashboard",
            kwargs={"slug": self.w.club_a.slug, "pk": team.pk},
        )
        row = SeasonLeagueTeam.objects.get(season=self.w.season, league=self.w.a)
        assert team in row.teams.all()
        entry = ClubHistoryEntry.objects.get(action="team_added", club=self.w.club_a)
        assert entry.actor == self.la
        assert entry.changes["team"] == {"id": team.pk, "name": team.description}

    # query-assertion-exempt: write outcome with a newly created club
    def test_creates_a_team_with_a_new_club(self):
        self.client.force_login(self.la)
        response = self.client.post(
            self.url(),
            self.form_data(
                destination_club="",
                new_club_name="Neuer Verein",
                new_club_display_name="Neuer Brand",
                new_club_homepage="https://neu.example",
                new_club_city="Augsburg",
                new_club_country="Deutschland",
            ),
        )
        assert response.status_code == 302
        club = Club.objects.get(name="Neuer Verein")
        assert club.display_name == "Neuer Brand"
        assert club.homepage == "https://neu.example"
        assert club.city == "Augsburg"
        team = Team.objects.get(name="Neues Team")
        assert team.club == club
        assert ClubHistoryEntry.objects.filter(action="team_added", club=club).exists()

    # query-assertion-exempt: form validation outcome
    def test_requires_a_club_and_valid_unique_team_fields(self):
        self.client.force_login(self.la)
        with override("de"):
            response = self.client.post(self.url(), self.form_data(destination_club=""))
            content = response.content.decode()
        assert response.status_code == 200
        assert not Team.objects.filter(name="Neues Team").exists()
        assert (
            "Bitte wähle einen Zielverein aus oder lege einen neuen Verein an."
            in content
        )

        response = self.client.post(self.url(), self.form_data(new_name=self.w.x.name))
        assert response.status_code == 200
        assert response.context["form"].non_field_errors()

        response = self.client.post(self.url(), self.form_data(league=self.w.b.pk))
        assert response.status_code == 200
        assert "league" in response.context["form"].errors
        assert not Team.objects.filter(name="Neues Team").exists()

    # query-assertion-exempt: write refusal outcome
    def test_other_league_admin_cannot_create_in_this_league(self):
        self.client.force_login(self.other_la)
        response = self.client.post(self.url(), self.form_data())
        assert response.status_code == 200
        assert not Team.objects.filter(name="Neues Team").exists()
        assert "league" in response.context["form"].errors

    # query-assertion-exempt: access refusal outcome
    def test_team_manager_and_regular_cannot_post(self):
        for user in (self.tm, self.regular):
            self.client.force_login(user)
            assert self.client.post(self.url(), self.form_data()).status_code == 403
        assert not Team.objects.filter(name="Neues Team").exists()


class TestTeamCreateHelpers(TestCase):
    # query-assertion-exempt: form helper default outcome; no query budget
    def test_form_without_leagues_argument_keeps_empty_league_queryset(self):
        form = TeamCreateForm()
        assert list(form.fields["league"].queryset) == []

    # query-assertion-exempt: anonymous helper outcome; no query budget
    def test_manageable_leagues_is_empty_for_anonymous_request(self):
        request = RequestFactory().get("/")
        request.user = AnonymousUser()
        assert list(manageable_leagues(request)) == []
