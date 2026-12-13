"""Officials' records that are not public, and what is left of them (R5-3).

R5-3's row names "license history" among the personal data. After R3-6 and
R3-7 no route serves another official's **history**: the public profile page
shows the newest licence level and its validity, masked (D3 keeps the public
officials list, R3-7 masks the name), and the pages that read the history -
the licence check, the Moodle report, the import - are the officials
department's ``officials.manage`` (platform, ``officials-dept``) since R3-6.

These tests pin exactly that, so a later change that starts serving history
rows (or drops the platform-only gate) fails here instead of silently
widening. There is deliberately no ``visible_to`` on the history queryset: a
rule without a consumer is dead code, and it would have narrowed a public page
that D3 keeps (see ``gamedays.service.draft_visibility``'s ``legacy_public``
pattern for the same reasoning).
"""

from datetime import date
from unittest.mock import MagicMock, patch

from django.test import Client, TestCase
from django.urls import reverse

from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON
from core.serializer_utils import Obfuscator
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.models import Official, OfficialLicense, OfficialLicenseHistory
from officials.service.moodle.moodle_service import MoodleService

PROFILE_LICENSE_URL = "view-officials-profile-license"
LICENSE_CHECK_URL = "view-officials-license-check"


def _licence(official, name, created_at, result):
    license_row = OfficialLicense.objects.get_or_create(name=name)[0]
    return OfficialLicenseHistory.objects.create(
        official=official, license=license_row, created_at=created_at, result=result
    )


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.oc = cls.w.user_with("oc", preset="OFFICIALS_COORDINATOR").user
        cls.la = cls.w.user_with("la", preset="LEAGUE_ADMIN", league=cls.w.a).user
        cls.official = Official.objects.create(
            first_name="Rita", last_name="Referee", team=cls.w.z
        )
        cls.old = _licence(cls.official, "F3", date(2023, 5, 1), result=64)
        cls.newest = _licence(cls.official, "F1", date(2025, 5, 1), result=88)


class TestThePublicProfile(Base):
    def test_only_the_newest_licence_is_shown_and_the_name_is_masked(self):
        pin_request_path_caches()
        with self.assertNumQueries(4):
            response = Client().get(
                reverse(PROFILE_LICENSE_URL, kwargs={"pk": self.official.pk})
            )
        assert response.status_code == 200
        content = response.content.decode()
        assert "F1" in content  # the newest licence level
        assert "F3" not in content  # not the older history row
        assert "2023" not in content  # nor its exam date
        assert "88" not in content  # nor a history result
        masked = Obfuscator.obfuscate(self.official.first_name, self.official.last_name)
        assert masked in content
        assert "Rita Referee" not in content


class TestTheDepartmentPages(Base):
    """The pages that read the licence history are the platform department's."""

    def setUp(self):
        set_rollout(league="all", area="officials-dept", mode=ON)

    def get(self, user, url):
        client = Client()
        if user is not None:
            client.force_login(user)
        return client.get(url)

    def test_anonymous_is_sent_to_the_login(self):
        response = self.get(None, reverse(LICENSE_CHECK_URL, kwargs={"course_id": 7}))
        assert response.status_code == 302
        assert "/login/" in response["Location"]

    def test_a_league_admin_is_refused(self):
        """``officials.manage`` is platform-wide: a league grant must not open it."""
        url = reverse(LICENSE_CHECK_URL, kwargs={"course_id": 7})
        assert self.get(self.la, url).status_code == 403

    def test_the_officials_coordinator_reads_it(self):
        url = reverse(LICENSE_CHECK_URL, kwargs={"course_id": 7})
        course = MagicMock()
        course.get_date.return_value = date(2026, 3, 1)
        course.get_license_id.return_value = 2
        with (
            patch.object(MoodleService, "get_course_by_id", return_value=course),
            patch.object(MoodleService, "get_all_users_for_course", return_value=[]),
        ):
            response = self.get(self.oc, url)
        assert response.status_code == 200
