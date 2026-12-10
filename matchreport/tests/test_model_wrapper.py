from datetime import date

import pandas as pd
from django.test import TestCase
from django.urls import reverse

from gamedays.models import TeamLog
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameOfficialFactory,
    GameresultFactory,
    TeamFactory,
    UserFactory,
)
from matchreport.constants import REPORT_TABLE_RENDER_CONFIG
from matchreport.service.matchreport_service import MatchreportService
from matchreport.service.model_wrapper import MachtreportModelWrapper
from officials.tests.setup_factories.factories_officials import (
    OfficialFactory,
    OfficialLicenseFactory,
    OfficialLicenseHistoryFactory,
)
from officials.urls import OFFICIALS_PROFILE_GAMELIST
from passcheck.models import PasscheckVerification
from roster.models import PlayerlistGameday
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster


def _license_number_link(official_id, season):
    profile_url = reverse(
        OFFICIALS_PROFILE_GAMELIST, kwargs={"pk": official_id, "season": season}
    )
    return (
        f'<a href="{profile_url}" target="_blank" title="Zum Profil des Offiziellen">'
        f"#{official_id}</a>"
    )


def _expired_note(expired_on: date) -> str:
    return (
        f'<span class="text-muted fst-italic">'
        f'abgelaufen seit {expired_on.strftime("%d.%m.%Y")}</span>'
    )


class TestMatchreportOfficialsLicense(TestCase):
    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_official_license_reflects_gameday_year_not_latest_ever(self):
        gameday = GamedayFactory(date=date(2022, 5, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )

        official = OfficialFactory(team=TeamFactory())
        license_from_gameday_year = OfficialLicenseFactory(name="F2 2022")
        license_from_later_year = OfficialLicenseFactory(name="F4 2024")

        OfficialLicenseHistoryFactory(
            official=official,
            license=license_from_gameday_year,
            created_at=date(2022, 3, 1),
        )
        OfficialLicenseHistoryFactory(
            official=official,
            license=license_from_later_year,
            created_at=date(2024, 3, 1),
        )

        GameOfficialFactory(gameinfo=gameinfo, official=official, position="Referee")

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)

        # "Lizenz" is plain text, unlinked - the F1-F4 level never gets a
        # hyperlink; only the separate "Lizenznummer" column does.
        self.assertEqual(officials_table["Lizenz"].iloc[0], "F2 2022")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_official_license_shows_expiry_note_when_not_renewed_in_gameday_year(self):
        gameday = GamedayFactory(date=date(2022, 5, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )

        official = OfficialFactory(team=TeamFactory())
        older_license = OfficialLicenseFactory(name="F2 2019")

        OfficialLicenseHistoryFactory(
            official=official,
            license=older_license,
            created_at=date(2019, 3, 1),
        )

        GameOfficialFactory(gameinfo=gameinfo, official=official, position="Referee")

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)

        # created_at + 365 days = 2020-02-29 (2020 is a leap year).
        self.assertEqual(
            officials_table["Lizenz"].iloc[0], _expired_note(date(2020, 2, 29))
        )

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_official_license_picks_highest_ranked_when_multiple_in_same_year(self):
        gameday = GamedayFactory(date=date(2027, 5, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )

        official = OfficialFactory(team=TeamFactory())
        lower_license = OfficialLicenseFactory(name="F2 2027")
        higher_license = OfficialLicenseFactory(name="F1 2027")

        # The higher-ranked license (F1) was obtained first, the lower-ranked
        # one (F2) later in the same year - the higher rank must still win.
        OfficialLicenseHistoryFactory(
            official=official,
            license=higher_license,
            created_at=date(2027, 2, 1),
        )
        OfficialLicenseHistoryFactory(
            official=official,
            license=lower_license,
            created_at=date(2027, 6, 1),
        )

        GameOfficialFactory(gameinfo=gameinfo, official=official, position="Referee")

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)

        self.assertEqual(officials_table["Lizenz"].iloc[0], "F1 2027")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_official_license_picks_highest_ranked_among_two_both_valid_now(self):
        # Both entries fall inside the one-year validity window as of the
        # gameday - unlike the previous test, the *older* entry is now the
        # higher-ranked one and the *newer* entry is lower-ranked. Sorting
        # by created_at (even as a tie-breaker priority) would wrongly pick
        # the newer, lower-ranked entry; only rank must decide.
        gameday = GamedayFactory(date=date(2027, 5, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )

        official = OfficialFactory(team=TeamFactory())
        higher_license = OfficialLicenseFactory(name="F1 2027")
        lower_license = OfficialLicenseFactory(name="F2 2027")

        OfficialLicenseHistoryFactory(
            official=official,
            license=higher_license,
            created_at=date(2026, 7, 1),  # older, still valid, higher rank
        )
        OfficialLicenseHistoryFactory(
            official=official,
            license=lower_license,
            created_at=date(2027, 2, 1),  # newer, valid, lower rank
        )

        GameOfficialFactory(gameinfo=gameinfo, official=official, position="Referee")

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)

        self.assertEqual(officials_table["Lizenz"].iloc[0], "F1 2027")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_official_license_link_uses_integer_pk_when_mixed_with_free_text_official(
        self,
    ):
        # Regression test: GameOfficial.official is nullable, so a game with
        # both a linked official and a free-text-only entry (official=None)
        # makes pandas upcast the whole official_id column to float64
        # (e.g. 121 -> 121.0). reverse()'s int converter rejects the
        # resulting "121.0" string, so the link must be built from a plain
        # int, not the raw (possibly float) pandas value.
        gameday = GamedayFactory(date=date(2027, 5, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )

        official = OfficialFactory(team=TeamFactory())
        OfficialLicenseHistoryFactory(
            official=official,
            license=OfficialLicenseFactory(name="F1"),
            created_at=date(2027, 3, 1),
        )
        GameOfficialFactory(gameinfo=gameinfo, official=official, position="Referee")
        GameOfficialFactory(gameinfo=gameinfo, official=None, position="Down Judge")

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)

        licensed_row = officials_table[officials_table["Position"] == "Referee"].iloc[0]
        self.assertEqual(licensed_row["Lizenz"], "F1")
        self.assertEqual(
            licensed_row["Lizenznummer"],
            _license_number_link(official.pk, 2027),
        )


class TestLicenseCellPandasNaSentinel(TestCase):
    # Regression for a pandas-3.0 bug: pd.options.future.infer_string
    # (default True as of pandas 3.0) makes an all-string DataFrame column
    # (like license__name) use pd.NA as its missing-value sentinel instead
    # of None or float('nan'). `pd.NA is not None` evaluates True, so a
    # naive "if license_name is not None" guard would wrongly treat pd.NA
    # as a real license name and return it as-is, which then renders as the
    # literal text "NaN" in the report. These call _license_cell directly
    # so the fix is pinned regardless of whether a given pandas
    # version/dtype-inference setting happens to produce pd.NA end-to-end.
    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_pd_na_with_a_last_started_license_date_shows_expiry_note(self):
        cell = MachtreportModelWrapper._license_cell(pd.NA, date(2025, 2, 24))
        self.assertEqual(cell, _expired_note(date(2026, 2, 24)))

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_pd_na_with_no_last_started_license_date_is_blank(self):
        self.assertEqual(MachtreportModelWrapper._license_cell(pd.NA, None), "")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_none_with_a_last_started_license_date_still_shows_expiry_note(self):
        # Guards the existing None-sentinel path isn't broken by the fix.
        cell = MachtreportModelWrapper._license_cell(None, date(2025, 2, 24))
        self.assertEqual(cell, _expired_note(date(2026, 2, 24)))

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_a_real_license_name_is_returned_unchanged(self):
        # Guards the "valid license" case isn't broken by switching from
        # "is not None" to pd.isna().
        self.assertEqual(MachtreportModelWrapper._license_cell("F2", None), "F2")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_a_malicious_license_name_is_escaped(self):
        cell = MachtreportModelWrapper._license_cell("<script>alert(1)</script>", None)
        self.assertNotIn("<script>alert(1)</script>", cell)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", cell)


class TestMatchreportOfficialsTableEscaping(TestCase):
    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_team_and_name_columns_are_escaped(self):
        """This table reaches the template via |safe."""
        gameday = GamedayFactory(date=date(2022, 5, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )
        malicious_team = TeamFactory(
            name="Evil Team", description="<script>alert(1)</script>"
        )
        official = OfficialFactory(team=malicious_team)
        GameOfficialFactory(
            gameinfo=gameinfo,
            official=official,
            name="<script>alert(2)</script>",
            position="Referee",
        )

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)
        html = officials_table.to_html(**REPORT_TABLE_RENDER_CONFIG)

        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertNotIn("<script>alert(2)</script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertIn("&lt;script&gt;alert(2)&lt;/script&gt;", html)
        # The license link markup must still render as real markup, not
        # escaped text, proving escape=False + hand-escaping is still in
        # effect rather than a blanket escape=True that would break it.
        self.assertIn('<a href="', html)


class TestMatchreportOfficialsLicenseExpiredNote(TestCase):
    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_shows_the_expiry_date_of_the_last_started_license(self):
        gameday = GamedayFactory(date=date(2022, 5, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )

        official = OfficialFactory(team=TeamFactory())
        OfficialLicenseHistoryFactory(
            official=official,
            license=OfficialLicenseFactory(name="F2 2019"),
            created_at=date(2019, 3, 1),
        )
        GameOfficialFactory(gameinfo=gameinfo, official=official, position="Referee")

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)

        cell = officials_table["Lizenz"].iloc[0]
        self.assertIn("abgelaufen seit 29.02.2020", cell)
        self.assertIn("text-muted", cell)
        self.assertIn("fst-italic", cell)

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_uses_the_most_recently_started_license_not_the_highest_ranked(self):
        # Two expired licenses - the more recent one (even though it's a
        # lower rank) is "what they last held", so its expiry date wins,
        # not the higher-ranked but older one's.
        gameday = GamedayFactory(date=date(2025, 5, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )

        official = OfficialFactory(team=TeamFactory())
        OfficialLicenseHistoryFactory(
            official=official,
            license=OfficialLicenseFactory(name="F1 2019"),
            created_at=date(2019, 3, 1),
        )
        OfficialLicenseHistoryFactory(
            official=official,
            license=OfficialLicenseFactory(name="F4 2021"),
            created_at=date(2021, 6, 1),
        )
        GameOfficialFactory(gameinfo=gameinfo, official=official, position="Referee")

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)

        cell = officials_table["Lizenz"].iloc[0]
        self.assertIn("abgelaufen seit 01.06.2022", cell)

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_blank_when_official_never_had_any_license(self):
        gameday = GamedayFactory(date=date(2027, 5, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )
        official = OfficialFactory(team=TeamFactory())
        GameOfficialFactory(gameinfo=gameinfo, official=official, position="Referee")

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)

        self.assertEqual(officials_table["Lizenz"].iloc[0], "")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_blank_lizenz_cell_does_not_render_as_the_text_nan(self):
        # Regression: pandas' DataFrame.to_html() defaults na_rep to the
        # literal string "NaN" for None/NaN cells. An official who never
        # held a license is meant to show a blank "Lizenz" cell (see
        # test_blank_when_official_never_had_any_license above), but without
        # an explicit na_rep the *rendered* report showed the text "NaN" (or,
        # when every official in the game lacked a license, the literal word
        # "None") instead - easy to miss because the pre-render DataFrame
        # test only ever checked the raw None value, never the actual
        # to_html() output a viewer sees. A game with a mix of licensed and
        # unlicensed officials - as in the real report that surfaced this -
        # reproduces the "NaN" text specifically, because pandas only
        # substitutes na_rep once a column holds both None and real strings.
        gameday = GamedayFactory(date=date(2027, 5, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )
        licensed_official = OfficialFactory(team=TeamFactory())
        OfficialLicenseHistoryFactory(
            official=licensed_official,
            license=OfficialLicenseFactory(name="F1"),
            created_at=date(2027, 3, 1),
        )
        GameOfficialFactory(
            gameinfo=gameinfo, official=licensed_official, position="Referee"
        )
        unlicensed_official = OfficialFactory(team=TeamFactory())
        GameOfficialFactory(
            gameinfo=gameinfo, official=unlicensed_official, position="Down Judge"
        )

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)
        rendered = officials_table.to_html(**REPORT_TABLE_RENDER_CONFIG)

        self.assertNotIn("NaN", rendered)
        self.assertNotIn(">None<", rendered)

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_blank_when_only_license_has_not_started_yet(self):
        # The official's only license entry is dated after this gameday -
        # nothing has "expired" yet, it just hasn't started, so no note.
        gameday = GamedayFactory(date=date(2025, 3, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )
        official = OfficialFactory(team=TeamFactory())
        OfficialLicenseHistoryFactory(
            official=official,
            license=OfficialLicenseFactory(name="F1 2025"),
            created_at=date(2025, 6, 1),
        )
        GameOfficialFactory(gameinfo=gameinfo, official=official, position="Referee")

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)

        self.assertEqual(officials_table["Lizenz"].iloc[0], "")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_expired_license_cell_renders_expiry_note_not_the_text_nan(self):
        # Integration-level regression for the pd.NA/pandas-3.0 bug (see
        # TestLicenseCellPandasNaSentinel for the focused unit tests) -
        # reproduces the real production scenario (gameday 424 / gameinfo
        # 5310 / official pk 316): an official whose most recently obtained
        # license had already expired as of the gameday, resolved through a
        # real license__name CharField subquery (the actual source of the
        # pd.NA sentinel, not a synthetic one), asserting on the rendered
        # to_html() output a viewer actually sees.
        gameday = GamedayFactory(date=date(2025, 4, 5))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )
        official = OfficialFactory(team=TeamFactory())
        OfficialLicenseHistoryFactory(
            official=official,
            license=OfficialLicenseFactory(name="F4"),
            created_at=date(2022, 5, 1),
        )
        OfficialLicenseHistoryFactory(
            official=official,
            license=OfficialLicenseFactory(name="F3"),
            created_at=date(2024, 2, 24),
        )
        GameOfficialFactory(gameinfo=gameinfo, official=official, position="Referee")

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)
        rendered = officials_table.to_html(**REPORT_TABLE_RENDER_CONFIG)

        self.assertIn("abgelaufen seit 23.02.2025", rendered)
        self.assertNotIn("NaN", rendered)


class TestMatchreportOfficialsLicenseNumber(TestCase):
    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_license_number_is_a_separate_column_hyperlinked_to_the_gamelist_page(self):
        gameday = GamedayFactory(date=date(2027, 5, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )

        official = OfficialFactory(team=TeamFactory())
        OfficialLicenseHistoryFactory(
            official=official,
            license=OfficialLicenseFactory(name="F1"),
            created_at=date(2027, 3, 1),
        )
        GameOfficialFactory(gameinfo=gameinfo, official=official, position="Referee")

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)

        self.assertIn("Lizenznummer", officials_table.columns)
        self.assertEqual(officials_table["Lizenz"].iloc[0], "F1")
        cell = officials_table["Lizenznummer"].iloc[0]
        self.assertEqual(cell, _license_number_link(official.pk, 2027))
        self.assertIn(
            reverse(
                OFFICIALS_PROFILE_GAMELIST, kwargs={"pk": official.pk, "season": 2027}
            ),
            cell,
        )
        # The F1-F4 level itself never carries a hyperlink.
        self.assertNotIn("<a ", officials_table["Lizenz"].iloc[0])

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_license_number_is_blank_when_official_has_none(self):
        # The only way a GameOfficial has no official_id to show a license
        # number for is a free-text-only assignment (official=None) -
        # unlike before this fix, a missing/None external_id no longer has
        # any bearing on this cell.
        gameday = GamedayFactory(date=date(2027, 5, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )

        GameOfficialFactory(gameinfo=gameinfo, official=None, position="Referee")

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)

        self.assertEqual(officials_table["Lizenznummer"].iloc[0], "")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_blank_lizenznummer_cell_does_not_render_as_the_text_nan(self):
        # Same regression as test_blank_lizenz_cell_does_not_render_as_the_text_nan,
        # for the "Lizenznummer" column - a GameOfficial with no linked
        # Official (free-text-only assignment) is meant to show a blank
        # cell, not the literal text "NaN" (mixed with a linked official in
        # the same game, matching the real report).
        gameday = GamedayFactory(date=date(2027, 5, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )
        official = OfficialFactory(team=TeamFactory())
        OfficialLicenseHistoryFactory(
            official=official,
            license=OfficialLicenseFactory(name="F1"),
            created_at=date(2027, 3, 1),
        )
        GameOfficialFactory(gameinfo=gameinfo, official=official, position="Referee")
        GameOfficialFactory(gameinfo=gameinfo, official=None, position="Down Judge")

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)
        rendered = officials_table.to_html(**REPORT_TABLE_RENDER_CONFIG)

        self.assertNotIn("NaN", rendered)
        self.assertNotIn(">None<", rendered)

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_license_number_still_shown_when_no_valid_current_license(self):
        # The license number column reflects the official's own pk,
        # independently of whether they currently hold a valid F1-F4
        # license - an official with an expired/absent license still shows
        # a "Lizenznummer" link so staff can click through to check/update
        # their profile.
        gameday = GamedayFactory(date=date(2022, 5, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )

        official = OfficialFactory(team=TeamFactory())
        OfficialLicenseHistoryFactory(
            official=official,
            license=OfficialLicenseFactory(name="F2 2019"),
            created_at=date(2019, 3, 1),  # long expired as of the gameday
        )
        GameOfficialFactory(gameinfo=gameinfo, official=official, position="Referee")

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)

        self.assertIn("abgelaufen seit", officials_table["Lizenz"].iloc[0])
        self.assertEqual(
            officials_table["Lizenznummer"].iloc[0],
            _license_number_link(official.pk, 2022),
        )

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_license_number_column_uses_integer_pk_when_mixed_with_free_text_official(
        self,
    ):
        # Same float-upcast hazard as the Lizenz column previously had:
        # GameOfficial.official is nullable, so a game mixing a linked
        # official with a free-text-only entry upcasts official_id to
        # float64 - the license number link must still resolve to an int pk.
        gameday = GamedayFactory(date=date(2027, 5, 1))
        gameinfo = GameinfoFactory(
            gameday=gameday, stage="Hauptrunde", standing="Gruppe 1"
        )

        official = OfficialFactory(team=TeamFactory())
        GameOfficialFactory(gameinfo=gameinfo, official=official, position="Referee")
        GameOfficialFactory(gameinfo=gameinfo, official=None, position="Down Judge")

        wrapper = MachtreportModelWrapper(gameday.pk)
        officials_table = wrapper._get_game_officials_table(gameinfo.id)

        licensed_row = officials_table[officials_table["Position"] == "Referee"].iloc[0]
        self.assertEqual(
            licensed_row["Lizenznummer"],
            _license_number_link(official.pk, 2027),
        )


class TestStaffPasscheckDetailsEscaping(TestCase):
    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_note_linebreaks_preserved_and_content_escaped(self):
        """The note's newlines become <br>, so escaping must survive that
        transform without losing the line breaks.
        """
        gameday = GamedayFactory()
        GameinfoFactory(gameday=gameday)
        team = TeamFactory(name="<script>alert(1)</script>")
        PasscheckVerification.objects.create(
            user=UserFactory(username="<script>alert(2)</script>"),
            official_name="<script>alert(3)</script>",
            team=team,
            gameday=gameday,
            note="line one\n<script>alert(4)</script>",
        )

        wrapper = MachtreportModelWrapper(gameday.pk)
        html = wrapper.get_staff_passcheck_details().to_html(
            **REPORT_TABLE_RENDER_CONFIG
        )

        for i in range(1, 5):
            self.assertNotIn(f"<script>alert({i})</script>", html)
            self.assertIn(f"&lt;script&gt;alert({i})&lt;/script&gt;", html)
        # The note's own newline-to-<br> transform must still work.
        self.assertIn("line one<br>", html)

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_null_note_renders_as_empty_cell_not_the_string_none(self):
        """note is null=True, and escape(None) would render as "None"."""
        gameday = GamedayFactory()
        GameinfoFactory(gameday=gameday)
        PasscheckVerification.objects.create(
            user=UserFactory(),
            official_name="Ref",
            team=TeamFactory(),
            gameday=gameday,
            note=None,
        )

        wrapper = MachtreportModelWrapper(gameday.pk)
        details = wrapper.get_staff_passcheck_details()

        self.assertEqual(details["Notiz"].iloc[0], "")
        self.assertNotIn(">None<", details.to_html(**REPORT_TABLE_RENDER_CONFIG))


class TestPasscheckPlayerTableEscaping(TestCase):
    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_team_description_is_escaped(self):
        gameday = GamedayFactory()
        team = TeamFactory(name="Evil Team", description="<script>alert(1)</script>")
        gameinfo = GameinfoFactory(gameday=gameday)

        DbSetupRoster().create_playerlist_for_team(team=team, gamedays=[gameday])

        ms = MatchreportService.create(gameday.pk)
        data = ms.get_passcheck_player_details(render_config=REPORT_TABLE_RENDER_CONFIG)

        html = "".join(entry["player_table"] for entry in data.values())
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)


class TestGameFlagsTableEscaping(TestCase):
    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_team_description_and_penalty_text_are_escaped(self):
        gameday = GamedayFactory()
        gameinfo = GameinfoFactory(gameday=gameday)
        team = TeamFactory(name="Evil Team", description="<script>alert(1)</script>")
        away_team = TeamFactory(name="Away Team")
        GameresultFactory(gameinfo=gameinfo, team=team, isHome=True, fh=0, sh=0)
        GameresultFactory(gameinfo=gameinfo, team=away_team, isHome=False, fh=0, sh=0)

        TeamLog.objects.create(
            gameinfo=gameinfo,
            team=team,
            sequence=1,
            player=1,
            event="Strafe",
            input="<script>alert(2)</script>",
            value=0,
            half=1,
            author=UserFactory(),
        )

        wrapper = MachtreportModelWrapper(gameday.pk)
        reports = wrapper.get_gameday_match_report(REPORT_TABLE_RENDER_CONFIG)
        flags_html = next(
            r["flags"] for r in reports if r["gameinfo_id"] == gameinfo.pk
        )

        self.assertNotIn("<script>alert(1)</script>", flags_html)
        self.assertNotIn("<script>alert(2)</script>", flags_html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", flags_html)
        self.assertIn("&lt;script&gt;alert(2)&lt;/script&gt;", flags_html)
