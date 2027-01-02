"""Representative clubs (national teams) stay out of public lists (#3551)."""

from django.test import TestCase

from gamedays.models import Club, Team
from gamedays.service.club_metrics import club_team_queryset
from gamedays.service.club_visibility import public_clubs, public_teams
from gamedays.service.team_repository_service import build_club_directory
from gamedays.tests.setup_factories.factories import ClubFactory, TeamFactory


class TestRepresentativeClubVisibility(TestCase):
    def setUp(self):
        self.rep = ClubFactory(name="Deutschland (AFVD)", is_representative=True)
        self.rep_team = TeamFactory(
            name="Deutschland U19",
            description="Deutschland U19",
            club=self.rep,
        )
        self.real = ClubFactory(name="Munich Spatzen", is_representative=False)
        self.real_team = TeamFactory(
            name="Munich Spatzen", description="Munich Spatzen", club=self.real
        )

    def test_public_clubs_and_teams_exclude_representative_club(self):
        with self.assertNumQueries(1):
            assert list(public_clubs()) == [self.real]
        with self.assertNumQueries(1):
            assert list(public_teams()) == [self.real_team]

    # query-assertion-exempt: visibility rule outcome, not a query budget
    def test_club_directory_and_club_team_queryset_exclude_representative(self):
        cards = build_club_directory()
        assert [card.club.name for card in cards] == ["Munich Spatzen"]
        assert list(club_team_queryset(self.real)) == [self.real_team]
        assert list(club_team_queryset(self.rep)) == []

    # query-assertion-exempt: model outcome, not a query budget
    def test_flag_stays_out_of_normal_team_save_and_str_unchanged(self):
        assert self.rep_team.club == self.rep
        assert str(self.rep) == "Deutschland (AFVD)"
        assert Club._meta.get_field("is_representative").default is False
        assert Team.objects.filter(pk=self.rep_team.pk).exists()
