"""Designer placeholder teams share the dummy club."""

from django.test import TestCase

from gamedays.models import Club, Team
from gameday_designer.service.placeholder_team import (
    get_or_create_placeholder_team,
)


class TestPlaceholderTeam(TestCase):
    def test_new_placeholder_teams_share_the_dummy_club(self):
        with self.assertNumQueries(7):  # select, dummy club create, savepoint, insert
            first, created = get_or_create_placeholder_team("Gewinner HF1")
        assert created is True
        assert first.description == "Gewinner HF1"
        assert first.location == ""
        assert first.club.name == "dummy"
        assert first.club.slug == "dummy"

        with self.assertNumQueries(6):  # select, dummy club select, savepoint, insert
            second, created = get_or_create_placeholder_team(
                "Gewinner HF2", location="placeholder"
            )
        assert created is True
        assert second.description == "Gewinner HF2"
        assert second.location == "placeholder"
        assert second.club_id == first.club_id
        assert Club.objects.filter(name="dummy").count() == 1

    def test_existing_team_is_reused_unchanged(self):
        real_club = Club.objects.create(name="Real Club")
        existing = Team.objects.create(
            name="Lions",
            description="Lions",
            location="Augsburg",
            club=real_club,
        )

        with self.assertNumQueries(1):
            team, created = get_or_create_placeholder_team("Lions")

        assert created is False
        assert team == existing
        assert team.club_id == real_club.pk

    # query-assertion-exempt: placeholder identity outcome; query budget covered by apply tests
    def test_template_application_officials_placeholder_uses_dummy_club(self):
        from gameday_designer.service.template_application_service import (
            TemplateApplicationService,
        )

        service = object.__new__(TemplateApplicationService)
        service._placeholder_official = None

        first = service._officials_placeholder()
        second = service._officials_placeholder()

        assert first == second
        assert first.name == "N/A"
        assert first.club.name == "dummy"
