"""Model-level coverage for the #3266 leave/rename request helpers."""

from datetime import date

import pytest

from gamedays.models import TeamLeaveRenameRequest
from gamedays.tests.setup_factories.factories import ClubFactory, TeamFactory


@pytest.mark.django_db
def test_destination_label_prefers_the_destination_club(django_assert_num_queries):
    team = TeamFactory()
    club = ClubFactory(name="Zielverein")
    request = TeamLeaveRenameRequest.objects.create(
        team=team,
        destination_club=club,
        new_club_data={"name": "Neuer Verein"},
        reason="Wechsel",
        effective_date=date(2026, 7, 1),
    )

    request = TeamLeaveRenameRequest.objects.get(pk=request.pk)
    with django_assert_num_queries(1):
        assert request.destination_label == "Zielverein"


@pytest.mark.django_db
def test_destination_label_falls_back_to_new_club_data(django_assert_num_queries):
    team = TeamFactory()
    request = TeamLeaveRenameRequest.objects.create(
        team=team,
        new_club_data={"name": "Neuer Verein"},
        reason="Wechsel",
        effective_date=date(2026, 7, 1),
    )

    with django_assert_num_queries(0):
        assert request.destination_label == "Neuer Verein"
