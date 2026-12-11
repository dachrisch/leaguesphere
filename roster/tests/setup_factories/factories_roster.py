"""Factories for roster's own tables (mirror of passcheck's, roster models).

EligibilityRule is verification data and stays in
``passcheck.tests.setup_factories.factories_passcheck``.
"""

import factory
from factory import SubFactory, post_generation
from factory.django import DjangoModelFactory

from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    PersonFactory,
    TeamFactory,
)
from roster.models import (
    Player,
    Playerlist,
    PlayerlistGameday,
    PlayerlistTransfer,
)


class PlayerFactory(DjangoModelFactory):
    class Meta:
        model = Player

    person = SubFactory(PersonFactory)
    pass_number = factory.Faker("random_int", min=10000, max=100000)


class PlayerlistFactory(DjangoModelFactory):
    class Meta:
        model = Playerlist

    team = SubFactory(TeamFactory)
    player = SubFactory(PlayerFactory)
    jersey_number = factory.Faker("random_int", min=0, max=99)

    @post_generation
    def gamedays(self, create, extracted, **kwargs):
        if not create:
            return
        if extracted:
            for gameday in extracted:
                PlayerlistGamedayFactory(playerlist=self, gameday=gameday)


class PlayerlistGamedayFactory(DjangoModelFactory):
    class Meta:
        model = PlayerlistGameday

    playerlist = SubFactory(PlayerlistFactory)
    gameday = SubFactory(GamedayFactory)
    gameday_jersey = factory.Faker("random_int", min=0, max=99)


class PlayerlistTransferFactory(DjangoModelFactory):
    class Meta:
        model = PlayerlistTransfer

    current_team = SubFactory(PlayerlistFactory)
    new_team = SubFactory(TeamFactory)
