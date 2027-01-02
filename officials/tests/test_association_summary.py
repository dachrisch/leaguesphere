from officials.service.association_summary import summarize_association
from officials.tests.test_association_course_column import (
    AssociationListFixture,
    sign_up,
)

SIGNED_UP = "Für einen kommenden Lehrgang angemeldet"


def row(license, is_valid=True, team_id=1, wants=False, courses=()):
    return {
        "license": license,
        "is_valid": is_valid,
        "team_id": team_id,
        "wants_to_whistle": wants,
        "courses": list(courses),
    }


ROWS = [
    row("F2", wants=True, courses=["course"]),
    row("F2 2022", team_id=2),
    row("F4", is_valid=False, team_id=None),
]


def test_counts_only_valid_licences_and_real_teams():
    assert summarize_association(ROWS, with_signups=True) == {
        "valid": 2,
        "levels": [("F1", 0), ("F2", 2), ("F3", 0), ("F4", 0)],
        "teams": 2,
        "wants_to_whistle": 1,
        "signed_up": 1,
    }


def test_no_signup_number_without_permission():
    assert summarize_association(ROWS, with_signups=False)["signed_up"] is None


class AssociationSummaryPageTest(AssociationListFixture):
    def test_staff_sees_signup_number_even_when_zero(self):
        self.login()
        with self.assertNumQueries(11):
            content = self.get()
        assert f"{SIGNED_UP}: <strong>0</strong>" in content

    def test_staff_sees_signups_counted(self):
        sign_up("5", 1, "F2 Nord", self.today)
        self.login()
        with self.assertNumQueries(11):
            content = self.get()
        assert f"{SIGNED_UP}: <strong>1</strong>" in content

    def test_anonymous_sees_summary_without_signups(self):
        with self.assertNumQueries(6):
            content = self.get()
        assert "Teams mit Offiziellen" in content
        assert SIGNED_UP not in content
