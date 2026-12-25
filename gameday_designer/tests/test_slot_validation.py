"""``TemplateSlot.clean`` with values outside, or without, its template."""

import pytest
from django.core.exceptions import ValidationError

from gameday_designer.models import ScheduleTemplate, TemplateSlot


def _slot(**fields):
    template = ScheduleTemplate(num_teams=4, num_fields=1, num_groups=1)
    return TemplateSlot(template=template, slot_order=1, **fields)


def test_every_index_outside_the_template_is_named():
    slot = _slot(
        field=2,
        home_group=1,
        home_team=0,
        away_group=1,
        away_team=1,
        official_group=1,
        official_team=2,
    )
    with pytest.raises(ValidationError) as error:
        slot.clean()
    assert set(error.value.message_dict) == {
        "field",
        "home_group",
        "away_group",
        "official_group",
    }


def test_a_slot_inside_its_template_is_valid():
    _slot(field=1, home_group=0, home_team=0, away_group=0, away_team=1).clean()


def test_an_empty_form_has_nothing_to_compare():
    TemplateSlot().clean()
