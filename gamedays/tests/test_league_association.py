"""League ownership by an association (#3550)."""

from django.db.models import ProtectedError
from django.test import TestCase

from gamedays.models import Association, League, Season, SeasonLeagueTeam, Team
from gamedays.service.season import association_league_ids
from gamedays.tests.setup_factories.factories import (
    AssociationFactory,
    LeagueFactory,
)


class TestLeagueAssociationOwnership(TestCase):
    # query-assertion-exempt: model field outcome; rollout rows are signalled
    def test_league_holds_owned_association_and_is_nullable(self):
        assoc = AssociationFactory(abbr="DFFL", name="DFFL")
        # query-assertion-exempt: model field outcome; default rollout rows are signalled
        league = League.objects.create(name="GFL", association=assoc)
        assert league.association_id == assoc.pk
        assert list(assoc.leagues.all()) == [league]

        # query-assertion-exempt: model field outcome; default rollout rows are signalled
        unowned = League.objects.create(name="Unassigned")
        assert unowned.association_id is None

    # query-assertion-exempt: PROTECT outcome, not a query budget
    def test_association_delete_is_protected_by_owned_league(self):
        assoc = AssociationFactory(abbr="PROT", name="Protected")
        LeagueFactory(name="Owned League", association=assoc)
        with self.assertRaises(ProtectedError):
            assoc.delete()
        assert Association.objects.filter(pk=assoc.pk).exists()

    # query-assertion-exempt: rule outcome, not a query budget
    def test_ownership_does_not_change_d39_participation_rule(self):
        owner = AssociationFactory(abbr="OWN", name="Owner")
        participant = AssociationFactory(abbr="PART", name="Participant")
        league = League.objects.create(name="Shared League", association=owner)
        team = Team.objects.create(
            name="D39 Team",
            description="D39 Team",
            location="x",
            association=participant,
        )
        season = Season.objects.create(name="2030")
        row = SeasonLeagueTeam.objects.create(season=season, league=league)
        row.teams.add(team)

        assert association_league_ids(owner) == frozenset()
        assert association_league_ids(participant) == frozenset({league.pk})
