from django.urls import reverse

from gamedays.models import Association
from officials.models import Official, OfficialLicense
from officials.tests.setup_factories.factories_officials import (
    OfficialFactory,
    OfficialLicenseHistoryFactory,
    placeholder_team,
)
from officials.tests.test_association_course_column import AssociationListFixture


class AssociationLinksTest(AssociationListFixture):
    def setUp(self):
        # before any other team, which could otherwise take the placeholder's pk
        self.no_team = placeholder_team()
        super().setUp()
        self.official = self.add_official("Linked", "Person", self.team)

    def add_official(self, first_name, last_name, team):
        official = OfficialFactory(
            first_name=first_name,
            last_name=last_name,
            team=team,
            association=Association.objects.get(abbr="ABBR"),
            external_id=f"{first_name}-{last_name}",
        )
        OfficialLicenseHistoryFactory(
            license=OfficialLicense.objects.get(pk=1), official=official
        )
        return official

    def profile_url(self):
        return reverse(
            "view-officials-profile-gamelist",
            kwargs={"pk": self.official.pk, "season": self.today.year},
        )

    def team_url(self, team):
        return reverse("view-officials-list-for-team", kwargs={"pk": team.pk})

    def test_name_links_to_profile_of_current_season(self):
        self.login()
        with self.assertNumQueries(11):
            content = self.get()
        assert f'href="{self.profile_url()}"' in content

    def test_team_links_to_team_officials_list(self):
        self.login()
        with self.assertNumQueries(11):
            content = self.get()
        assert f'href="{self.team_url(self.team)}"' in content

    def test_ohne_team_is_not_linked(self):
        self.add_official("No", "Team", self.no_team)
        self.login()
        with self.assertNumQueries(11):
            content = self.get()
        assert "Ohne Team" in content
        assert self.team_url(self.no_team) not in content

    def test_anonymous_gets_links_and_no_full_name(self):
        with self.assertNumQueries(6):
            content = self.get()
        assert f'href="{self.profile_url()}"' in content
        assert f'href="{self.team_url(self.team)}"' in content
        assert "Linked" not in content

    def test_legend_explains_f4_before_f3(self):
        with self.assertNumQueries(6):
            content = self.get()
        f4 = content.index("F4: Person hat grundlegende Regelkenntnisse")
        assert f4 < content.index("F3: Person besitzt Mechanics-Kenntnisse")

    def test_search_box_covers_team_name_and_number(self):
        self.login()
        with self.assertNumQueries(11):
            content = self.get()
        searched = f"{self.team.description} Linked Person {self.official.pk}"
        assert 'id="official-search"' in content
        assert f'data-search="{searched}"' in content
        assert "officials/js/association_search.js" in content
