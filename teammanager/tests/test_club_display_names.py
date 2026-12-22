"""Club edit and public page fan display names (#3267)."""

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from access.models import SYSTEM, Grant
from access.service.rollout import seed_rows, set_rollout
from gamedays.models import ClubHistoryEntry, TeamCategory
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from teammanager.views import ClubForm


class ClubDisplayNameEditTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.club = ClubFactory(name="SV BVB 49 e.V.")
        cls.other_club = ClubFactory(name="Other Legal Club")
        cls.own_team = TeamFactory(
            name="Own Herren",
            description="SV BVB 49 e.V. Herren",
            club=cls.club,
            category=TeamCategory.ADULTS,
        )
        cls.own_team_ii = TeamFactory(
            name="Own LL II",
            description="SV BVB 49 e.V. LL II",
            club=cls.club,
            category=TeamCategory.ADULTS,
        )
        cls.foreign_team = TeamFactory(
            name="Foreign Team",
            description="Other Legal Club Herren",
            club=cls.other_club,
            category=TeamCategory.ADULTS,
        )
        cls.sg = TeamFactory(
            name="SG Shared",
            description="SG Shared",
            is_sg=True,
            category=TeamCategory.WOMEN,
        )
        cls.sg.sg_clubs.add(cls.club, cls.other_club)
        cls.league = LeagueFactory(name="Display Names Liga")
        cls.season = SeasonFactory(name="2035")
        SeasonLeagueTeamFactory(
            season=cls.season,
            league=cls.league,
            teams=[cls.own_team, cls.foreign_team, cls.sg],
        )
        cls.manager = User.objects.create_user("display-club-manager")
        Grant.objects.grant(
            cls.manager, preset="CLUB_MANAGER", club=cls.club, by=SYSTEM
        )
        cls.other_manager = User.objects.create_user("display-other-manager")
        Grant.objects.grant(
            cls.other_manager, preset="CLUB_MANAGER", club=cls.other_club, by=SYSTEM
        )

    def setUp(self):
        pin_request_path_caches()
        seed_rows()
        set_rollout(league=self.league, area="gamedays", mode="on")

    def url(self, club=None):
        return reverse("club-edit", kwargs={"slug": (club or self.club).slug})

    def detail_url(self, club=None):
        return reverse("club-detail", kwargs={"slug": (club or self.club).slug})

    def form_data(self, **overrides):
        data = {
            "name": self.club.name,
            "display_name": "Lichtenberg Lions",
            "homepage": "",
            "street": "",
            "postal_code": "",
            "city": "",
            "country": "",
            "venue_name": "",
            "venue_street": "",
            "venue_postal_code": "",
            "venue_city": "",
            "venue_country": "",
            "association": "",
        }
        data.update(overrides)
        return data

    # query-assertion-exempt: form field outcome, not a query budget
    def test_form_exposes_the_optional_club_display_name(self):
        form = ClubForm(instance=self.club)
        assert "display_name" in form.fields
        posted = ClubForm(
            data=self.form_data(display_name="  Lions  "), instance=self.club
        )
        assert posted.is_valid(), posted.errors

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: successful write outcome; query budget is pinned in test_club_edit
    def test_manager_saves_club_and_own_team_display_names_with_history(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            self.url(),
            self.form_data(
                **{
                    f"team_{self.own_team.pk}_display_name": "Lichtenberg Lions",
                    f"team_{self.own_team_ii.pk}_display_name": "Lichtenberg Lions II",
                }
            ),
        )
        assert response.status_code == 302
        assert response["Location"] == self.detail_url()
        self.club.refresh_from_db()
        self.own_team.refresh_from_db()
        self.own_team_ii.refresh_from_db()
        assert self.club.display_name == "Lichtenberg Lions"
        assert self.own_team.display_name == "Lichtenberg Lions"
        assert self.own_team_ii.display_name == "Lichtenberg Lions II"

        entries = list(ClubHistoryEntry.objects.filter(club=self.club).order_by("pk"))
        assert len(entries) == 3  # one club profile entry + one per changed team
        assert entries[0].changes["display_name"] == {
            "old": "",
            "new": "Lichtenberg Lions",
        }
        team_entries = [entry for entry in entries if "team" in entry.changes]
        assert {entry.changes["team"]["id"] for entry in team_entries} == {
            self.own_team.pk,
            self.own_team_ii.pk,
        }
        assert all(entry.action == "updated" for entry in entries)
        assert all(entry.actor == self.manager for entry in entries)

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: history outcome for a team-only write, not a query budget
    def test_team_only_display_change_does_not_add_a_club_profile_entry(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            self.url(),
            self.form_data(
                display_name="",
                **{f"team_{self.own_team.pk}_display_name": "Lions"},
            ),
        )

        assert response.status_code == 302
        entries = list(ClubHistoryEntry.objects.filter(club=self.club))
        assert len(entries) == 1
        assert entries[0].changes["team"]["id"] == self.own_team.pk
        assert "display_name" in entries[0].changes

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: refusal/ownership outcome; the write budget is pinned in test_club_edit
    def test_foreign_team_ids_are_ignored_while_member_sg_is_editable(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            self.url(),
            self.form_data(
                display_name="",
                **{
                    f"team_{self.foreign_team.pk}_display_name": "Hijacked",
                    f"team_{self.sg.pk}_display_name": "SG Lions",
                },
            ),
        )
        assert response.status_code == 302
        self.foreign_team.refresh_from_db()
        self.sg.refresh_from_db()
        assert self.foreign_team.display_name == ""
        assert self.sg.display_name == "SG Lions"
        assert set(
            ClubHistoryEntry.objects.filter(action="updated").values_list(
                "club_id", flat=True
            )
        ) == {self.club.pk, self.other_club.pk}

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: member-club manager write outcome, not a query budget
    def test_other_member_club_manager_can_edit_the_shared_sg_display_name(self):
        self.client.force_login(self.other_manager)
        response = self.client.post(
            self.url(self.other_club),
            {
                "name": self.other_club.name,
                "display_name": "",
                "homepage": "",
                "street": "",
                "postal_code": "",
                "city": "",
                "country": "",
                "venue_name": "",
                "venue_street": "",
                "venue_postal_code": "",
                "venue_city": "",
                "venue_country": "",
                "association": "",
                f"team_{self.sg.pk}_display_name": "SG Other Manager",
            },
        )

        assert response.status_code == 302
        self.sg.refresh_from_db()
        assert self.sg.display_name == "SG Other Manager"
        assert set(
            ClubHistoryEntry.objects.filter(action="updated").values_list(
                "club_id", flat=True
            )
        ) == {self.club.pk, self.other_club.pk}

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: access refusal outcome
    def test_other_club_manager_cannot_edit_display_names(self):
        self.client.force_login(self.other_manager)
        response = self.client.post(
            self.url(),
            self.form_data(
                display_name="Hijacked",
                **{f"team_{self.own_team.pk}_display_name": "Hijacked"},
            ),
        )
        assert response.status_code == 403
        self.club.refresh_from_db()
        self.own_team.refresh_from_db()
        assert self.club.display_name == ""
        assert self.own_team.display_name == ""
        assert not ClubHistoryEntry.objects.exists()

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: validation refusal outcome
    def test_too_long_team_display_name_rejects_the_whole_post(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            self.url(),
            self.form_data(
                display_name="Valid Brand",
                **{f"team_{self.own_team.pk}_display_name": "x" * 256},
            ),
        )
        assert response.status_code == 200
        errors = {
            entry["team"].pk: entry["error"]
            for entry in response.context["team_entries"]
        }
        assert errors[self.own_team.pk] is not None
        assert errors[self.own_team_ii.pk] is None
        self.club.refresh_from_db()
        self.own_team.refresh_from_db()
        assert self.club.display_name == ""
        assert self.own_team.display_name == ""
        assert not ClubHistoryEntry.objects.exists()

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: rendered edit page content
    def test_edit_page_renders_own_and_member_sg_team_inputs(self):
        self.client.force_login(self.manager)
        response = self.client.get(self.url())
        content = response.content.decode()
        assert f'name="team_{self.own_team.pk}_display_name"' in content
        assert self.sg.description in content
        assert f'name="team_{self.sg.pk}_display_name"' in content
        assert f'name="team_{self.foreign_team.pk}_display_name"' not in content
        assert "SG Shared" in content

    # query-assertion-exempt: rendered public page content and flat query count pinned in test_club_detail
    def test_public_club_page_keeps_legal_heading_and_lists_fan_brands(self):
        self.club.display_name = "Lichtenberg Lions"
        self.club.save()
        self.own_team.display_name = "Lichtenberg Lions II"
        self.own_team.save()
        self.client.get(self.detail_url())
        response = self.client.get(self.detail_url())
        assert response.status_code == 200
        content = response.content.decode()
        assert '<h1 class="article-title mb-1">SV BVB 49 e.V.</h1>' in content
        assert "Lichtenberg Lions II" in content
        assert "SG Shared" in content
        entries = {entry.team.pk: entry for entry in response.context["team_entries"]}
        assert entries[self.own_team.pk].display_name == "Lichtenberg Lions II"
        assert entries[self.sg.pk].is_sg is True

    # query-assertion-exempt: help topic content, not a query budget
    def test_help_topic_documents_fan_display_names_in_both_languages(self):
        from league_manager.help.loader import render_topic
        from league_manager.help.registry import get_topic

        for lang, needle in (
            ("de", "Fan-Anzeigenamen"),
            ("en", "Fan-facing display names"),
        ):
            html = render_topic(get_topic("clubs"), lang)
            assert needle in html
            assert "Team.description" in html
