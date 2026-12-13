"""Factories for passcheck's own models (verification data)."""

from factory import post_generation
from factory.django import DjangoModelFactory

from passcheck.models import EligibilityRule


class EligibilityRuleFactory(DjangoModelFactory):
    class Meta:
        model = EligibilityRule

    @post_generation
    def eligible_in(self, create, extracted, **kwargs):
        if not create:
            # Simple build, do nothing.
            return
        if extracted:
            for league in extracted:
                self.eligible_in.add(league)
