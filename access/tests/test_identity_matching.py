"""``audit_identity_links`` (R2-3, R7, R22): Person <-> UserProfile on seeded data."""

import datetime
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext

from access.service.identity_matching import (
    AMBIGUOUS,
    MATCHED,
    UNMATCHED,
    audit_league,
    same_name,
)
from gamedays.models import (
    Gameday,
    GameOfficial,
    Gameinfo,
    League,
    Person,
    Season,
    SeasonLeagueTeam,
    Team,
    UserProfile,
)
from officials.models import Official, OfficialGamedaySignup
from passcheck.models import Player as FrozenPlayer
from passcheck.models import Playerlist as FrozenPlayerlist
from roster.models import Player, Playerlist

# roster, profiles, officials
AUDIT_QUERIES = 3
# the league, then the audit
COMMAND_QUERIES = 1 + AUDIT_QUERIES

LONG_FIRST = "Maximilian-Alexander-Friedrich"  # 30 characters
LONG_LAST = "Schmidt-Leutheusser-Schnarrenberger"  # 35 characters


class SameNameTest(SimpleTestCase):
    def test_equal_names_ignore_case_and_spaces(self):
        self.assertTrue(same_name("  anna  maria ", "Anna Maria", 20))

    def test_a_truncated_profile_name_matches_the_longer_person_name(self):
        self.assertTrue(same_name(LONG_FIRST[:20], LONG_FIRST, 20))
        self.assertTrue(same_name(LONG_LAST[:20], LONG_LAST, 20))

    def test_truncation_at_a_space_matches(self):
        full = "Johann Sebastian von Bach-Hausen"
        self.assertEqual(full[:20], "Johann Sebastian von")
        self.assertTrue(same_name("Johann Sebastian von ", full, 20))

    def test_a_short_prefix_is_not_a_match(self):
        self.assertFalse(same_name("Max", "Maximilian", 20))
        self.assertFalse(same_name(LONG_FIRST[:19], LONG_FIRST, 20))

    def test_a_full_length_name_must_be_equal(self):
        self.assertTrue(same_name("A" * 20, "A" * 20 + "B", 20))
        self.assertFalse(same_name("A" * 19, "A" * 20 + "B", 20))

    def test_the_cut_counts_stored_characters(self):
        # casefold() makes "ß" two characters; the profile was cut before that
        for full in ("Großmann-Schützenberger", "Anna  Maria-Theresa-Sophie"):
            self.assertTrue(same_name(full[:20], full, 20), full)

    def test_empty_names_never_match(self):
        self.assertFalse(same_name(None, "", 20))
        self.assertFalse(same_name("  ", "  ", 20))


class Seed:
    """League A holds teams T1 and T2, league B holds T3."""

    def __init__(self):
        season = Season.objects.create(name="2031")
        self.a = League.objects.create(name="Liga A")
        self.b = League.objects.create(name="Liga B")
        mk = lambda n: Team.objects.create(name=n, description=n, location="x")
        self.t1, self.t2, self.t3 = mk("T1"), mk("T2"), mk("T3")
        for league, teams in ((self.a, (self.t1, self.t2)), (self.b, (self.t3,))):
            row = SeasonLeagueTeam.objects.create(season=season, league=league)
            row.teams.add(*teams)
        self.author = User.objects.create_user("author")
        self.gd_a = self.gameday(season, self.a)
        self.gd_b = self.gameday(season, self.b)

    def gameday(self, season, league):
        return Gameday.objects.create(
            name="gd",
            season=season,
            league=league,
            date=datetime.date(2031, 5, 4),
            start=datetime.time(10),
            author=self.author,
        )

    def person(self, team, first, last, year, left=False):
        person = Person.objects.create(
            first_name=first, last_name=last, year_of_birth=year
        )
        player = Player.objects.create(person=person, pass_number="1")
        Playerlist.objects.create(
            team=team,
            player=player,
            left_on=datetime.date(2030, 1, 1) if left else None,
        )
        return person

    def profile(self, team, first, last, year, user=None, username=None):
        if user is None and username is not None:
            user = User.objects.create_user(username)
        born = None if year is None else datetime.date(year, 6, 1)
        return UserProfile.objects.create(
            user=user, team=team, firstname=first, lastname=last, birth_date=born
        )

    def official(self, name, gameday=None, assigned=None):
        official = Official.objects.create(
            first_name=name, last_name=name, team=self.t1
        )
        if gameday is not None:
            OfficialGamedaySignup.objects.create(gameday=gameday, official=official)
        if assigned is not None:
            game = Gameinfo.objects.create(
                gameday=assigned,
                scheduled=datetime.time(10),
                field=1,
                officials=self.t1,
            )
            GameOfficial.objects.create(
                gameinfo=game, official=official, name=name, position="Referee"
            )
        return official


class AuditLeagueTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        s = cls.seed = Seed()
        cls.matched = s.person(s.t1, "Anna", "Berg", 1990)
        cls.matched_profile = s.profile(s.t1, "anna", "BERG", 1990, username="u1")

        # a username equal to the name is never read
        cls.by_username = s.person(s.t2, "Carl", "Dorn", 1991)
        s.profile(s.t2, "Someone", "Else", 1991, username="Carl Dorn")
        User.objects.create_user("carl.dorn")

        # two profiles of one user for one person
        cls.twice = s.person(s.t1, "Eva", "Fink", 1992)
        eva = User.objects.create_user("u3")
        cls.twice_profiles = (
            s.profile(s.t1, "Eva", "Fink", 1992, user=eva),
            s.profile(s.t1, "Eva", "Fink", 1992, user=eva),
        )

        # one profile, two people with the same name and year
        cls.twins = (
            s.person(s.t2, "Gus", "Haas", 1993),
            s.person(s.t2, "Gus", "Haas", 1993),
        )
        s.profile(s.t2, "Gus", "Haas", 1993, username="u4")

        # one user, one profile per team, a different person on each
        ida = User.objects.create_user("u5")
        cls.split = (
            s.person(s.t1, "Ida", "Jung", 1994),
            s.person(s.t2, "Ida", "Jung", 1994),
        )
        s.profile(s.t1, "Ida", "Jung", 1994, user=ida)
        s.profile(s.t2, "Ida", "Jung", 1994, user=ida)

        # 50-character person name, 20-character profile name; a past roster entry
        cls.long = s.person(s.t2, LONG_FIRST, LONG_LAST, 1995, left=True)
        cls.long_profile = s.profile(
            s.t2, LONG_FIRST[:20], LONG_LAST[:20], 1995, username="u6"
        )

        cls.short_prefix = s.person(s.t1, "Maximilian", "Ott", 1996)
        s.profile(s.t1, "Max", "Ott", 1996, username="u7")

        cls.other_year = s.person(s.t1, "Kai", "Lenz", 1997)
        s.profile(s.t1, "Kai", "Lenz", 1998, username="u8")
        cls.no_birth_date = s.person(s.t1, "Lea", "Moll", 1999)
        s.profile(s.t1, "Lea", "Moll", None, username="u9")
        cls.no_year = s.person(s.t1, "Mia", "Nolte", None)
        s.profile(s.t1, "Mia", "Nolte", 2000, username="u10")

        # the profile's team is not the person's team
        cls.other_team = s.person(s.t1, "Nina", "Ost", 2001)
        s.profile(s.t2, "Nina", "Ost", 2001, username="u11")

        # a profile without a user is not a candidate
        cls.no_user = s.person(s.t1, "Ole", "Paul", 2002)
        s.profile(s.t1, "Ole", "Paul", 2002)

        # league B: its person and profile stay out of league A's audit
        cls.foreign = s.person(s.t3, "Anna", "Berg", 1990)
        s.profile(s.t3, "Anna", "Berg", 1990, username="u12")

        cls.signed_up = s.official("O1", gameday=s.gd_a)
        cls.assigned = s.official("O2", assigned=s.gd_a)
        cls.foreign_official = s.official("O3", gameday=s.gd_b)
        s.official("O4")  # in no league

    def audit(self):
        return audit_league(self.seed.a)

    def status(self, audit):
        return {match.person_id: match for match in audit.persons}

    def test_one_profile_for_one_person_is_matched(self):
        with self.assertNumQueries(AUDIT_QUERIES):
            found = self.status(self.audit())[self.matched.pk]
        self.assertEqual(found.status, MATCHED)
        self.assertEqual(found.user_id, self.matched_profile.user_id)
        self.assertEqual(found.profile_ids, (self.matched_profile.pk,))

    def test_the_username_is_never_used(self):
        with self.assertNumQueries(AUDIT_QUERIES):
            found = self.status(self.audit())[self.by_username.pk]
        self.assertEqual(found.status, UNMATCHED)
        self.assertEqual(found.profile_ids, ())

    def test_several_profiles_make_the_person_ambiguous(self):
        with self.assertNumQueries(AUDIT_QUERIES):
            found = self.status(self.audit())[self.twice.pk]
        self.assertEqual(found.status, AMBIGUOUS)
        self.assertEqual(found.profile_ids, tuple(p.pk for p in self.twice_profiles))
        self.assertIsNone(found.user_id)

    def test_a_profile_matching_several_people_is_ambiguous(self):
        with self.assertNumQueries(AUDIT_QUERIES):
            found = self.status(self.audit())
        for person in self.twins:
            self.assertEqual(found[person.pk].status, AMBIGUOUS)

    def test_a_user_proposed_for_several_people_is_ambiguous(self):
        with self.assertNumQueries(AUDIT_QUERIES):
            found = self.status(self.audit())
        for person in self.split:
            self.assertEqual(found[person.pk].status, AMBIGUOUS)

    def test_long_names_match_their_twenty_character_prefix(self):
        with self.assertNumQueries(AUDIT_QUERIES):
            found = self.status(self.audit())[self.long.pk]
        self.assertEqual(found.status, MATCHED)
        self.assertEqual(found.user_id, self.long_profile.user_id)

    def test_no_match_without_name_year_and_team(self):
        with self.assertNumQueries(AUDIT_QUERIES):
            found = self.status(self.audit())
        for person in (
            self.short_prefix,
            self.other_year,
            self.no_birth_date,
            self.no_year,
            self.other_team,
            self.no_user,
        ):
            self.assertEqual(found[person.pk].status, UNMATCHED, person.first_name)

    def test_only_the_league_is_audited(self):
        with self.assertNumQueries(AUDIT_QUERIES):
            audit = self.audit()
        self.assertNotIn(self.foreign.pk, self.status(audit))
        self.assertEqual(audit.league_id, self.seed.a.pk)
        self.assertEqual(
            audit.counts(),
            {
                MATCHED: 2,
                AMBIGUOUS: 5,
                UNMATCHED: 7,
                "profiles": 13,
                "officials_linked": 0,
                "officials_unlinked": 2,
            },
        )

    def test_the_frozen_passcheck_rows_are_not_the_roster(self):
        """A leftover frozen passcheck row must not make anyone a candidate."""
        frozen_person = Person.objects.create(
            first_name="Anna", last_name="Berg", year_of_birth=1990
        )
        frozen_player = FrozenPlayer.objects.create(
            person=frozen_person, pass_number="1"
        )
        FrozenPlayerlist.objects.create(team=self.seed.t1, player=frozen_player)
        self.seed.profile(self.seed.t1, "Anna", "Berg", 1990, username="u99")
        with self.assertNumQueries(AUDIT_QUERIES):
            found = self.status(self.audit())
        self.assertNotIn(frozen_person.pk, found)

    def test_officials_without_a_user_are_unlinked(self):
        with self.assertNumQueries(AUDIT_QUERIES):
            audit = self.audit()
        self.assertEqual(audit.officials_linked, ())
        self.assertEqual(
            audit.officials_unlinked, (self.signed_up.pk, self.assigned.pk)
        )

    def test_officials_with_a_user_are_linked(self):
        Official.objects.filter(pk=self.signed_up.pk).update(
            user=User.objects.create_user("referee")
        )
        with self.assertNumQueries(AUDIT_QUERIES):
            audit = self.audit()
        self.assertEqual(audit.officials_linked, (self.signed_up.pk,))
        self.assertEqual(audit.officials_unlinked, (self.assigned.pk,))

    def test_an_empty_league_has_nothing_to_report(self):
        empty = League.objects.create(name="Leer")
        with self.assertNumQueries(AUDIT_QUERIES):
            audit = audit_league(empty)
        self.assertEqual(audit.persons, ())
        self.assertEqual(audit.counts()["profiles"], 0)


class CommandTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        s = cls.seed = Seed()
        cls.matched = s.person(s.t1, "Anna", "Berg", 1990)
        cls.profile = s.profile(s.t1, "Anna", "Berg", 1990, username="anna")
        cls.twins = (
            s.person(s.t2, "Gus", "Haas", 1993),
            s.person(s.t2, "Gus", "Haas", 1993),
        )
        cls.gus = s.profile(s.t2, "Gus", "Haas", 1993, username="gus")
        cls.unmatched = s.person(s.t2, "Carl", "Dorn", 1991)
        cls.official = s.official("Olaf", gameday=s.gd_a)

    def run_command(self, *args):
        out = StringIO()
        with CaptureQueriesContext(connection) as ctx:
            call_command(
                "audit_identity_links", "--league", self.seed.a.slug, *args, stdout=out
            )
        return out.getvalue(), ctx

    def test_prints_the_counts(self):
        with self.assertNumQueries(COMMAND_QUERIES):
            out, _ = self.run_command()
        self.assertEqual(
            out.strip(),
            f"league {self.seed.a.slug}: people matched=1 ambiguous=2 unmatched=1; "
            "user profiles=2; officials linked=0 unlinked=1",
        )

    def test_lists_ids_and_no_personal_data(self):
        with self.assertNumQueries(COMMAND_QUERIES):
            out, _ = self.run_command("--list")
        lines = out.strip().splitlines()[1:]
        gus = self.gus.pk
        self.assertEqual(
            lines,
            [
                f"matched person={self.matched.pk} user={self.profile.user_id} "
                f"profiles={self.profile.pk}",
                f"ambiguous person={self.twins[0].pk} profiles={gus}",
                f"ambiguous person={self.twins[1].pk} profiles={gus}",
                f"unmatched person={self.unmatched.pk}",
                f"unlinked official={self.official.pk}",
            ],
        )
        for name in ("Anna", "Berg", "Gus", "Haas", "Carl", "Dorn", "Olaf", "anna"):
            self.assertNotIn(name, out)

    def test_lists_linked_officials(self):
        Official.objects.filter(pk=self.official.pk).update(
            user=User.objects.create_user("referee")
        )
        with self.assertNumQueries(COMMAND_QUERIES):
            out, _ = self.run_command("--list")
        self.assertIn("officials linked=1 unlinked=0\n", out)
        self.assertIn(f"linked official={self.official.pk}", out)

    def test_never_writes(self):
        with self.assertNumQueries(COMMAND_QUERIES):
            _, ctx = self.run_command("--list")
        for query in ctx.captured_queries:
            self.assertTrue(query["sql"].lstrip().upper().startswith("SELECT"), query)

    def test_an_unknown_league_fails(self):
        with (
            self.assertNumQueries(1),
            self.assertRaisesMessage(CommandError, "no league 'nope'"),
        ):
            call_command("audit_identity_links", "--league", "nope", stdout=StringIO())
