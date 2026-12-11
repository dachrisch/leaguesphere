"""``audit_identity_links --apply`` / ``--unlink`` (R2-6, R7): Person.user from the audit."""

from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from unittest import mock

from django.db import IntegrityError, connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from access.service.identity_matching import (
    LinksRefused,
    apply_links,
    audit_league,
    unlink_league,
)
from access.tests.test_identity_matching import Seed
from gamedays.models import Person
from passcheck.models import Player, Playerlist

# roster, profiles, officials
AUDIT_QUERIES = 3
# savepoint, the locked read of the people and users involved, release
CHECK_QUERIES = 3
# the one bulk UPDATE
WRITE_QUERIES = 1
# savepoint, the locked read, rollback to the savepoint, release
REFUSED_QUERIES = 4
# the league, the audit
COMMAND_QUERIES = 1 + AUDIT_QUERIES


def _writes(ctx):
    return [
        q["sql"]
        for q in ctx.captured_queries
        if not q["sql"]
        .lstrip()
        .upper()
        .startswith(("SELECT", "SAVEPOINT", "RELEASE", "ROLLBACK"))
    ]


class ApplyTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        s = cls.seed = Seed()
        cls.anna = s.person(s.t1, "Anna", "Berg", 1990)
        cls.anna_profile = s.profile(s.t1, "Anna", "Berg", 1990, username="anna")
        cls.carl = s.person(s.t2, "Carl", "Dorn", 1991)
        cls.carl_profile = s.profile(s.t2, "Carl", "Dorn", 1991, username="carl")
        cls.nobody = s.person(s.t2, "Eva", "Fink", 1992)
        # league B: matched there, and outside league A's apply
        cls.foreign = s.person(s.t3, "Gus", "Haas", 1993)
        s.profile(s.t3, "Gus", "Haas", 1993, username="gus")

    def users(self):
        return dict(Person.objects.order_by("pk").values_list("pk", "user_id"))

    def test_links_the_matched_people_only(self):
        audit = audit_league(self.seed.a)
        with (
            self.assertNumQueries(CHECK_QUERIES + WRITE_QUERIES),
            CaptureQueriesContext(connection) as ctx,
        ):
            applied = apply_links(audit)
        self.assertEqual(applied.linked, (self.anna.pk, self.carl.pk))
        self.assertEqual(applied.kept, ())
        users = self.users()
        self.assertEqual(users[self.anna.pk], self.anna_profile.user_id)
        self.assertEqual(users[self.carl.pk], self.carl_profile.user_id)
        self.assertIsNone(users[self.nobody.pk])
        self.assertIsNone(users[self.foreign.pk])
        # Person.user and nothing else
        (update,) = _writes(ctx)
        quote = connection.ops.quote_name
        self.assertIn(
            f"UPDATE {quote('gamedays_person')} SET {quote('user_id')}", update
        )
        self.assertEqual(update.count(" = CASE"), 1)

    def test_leaves_the_names_alone(self):
        audit = audit_league(self.seed.a)
        with self.assertNumQueries(CHECK_QUERIES + WRITE_QUERIES):
            apply_links(audit)
        self.anna.refresh_from_db()
        self.assertEqual(
            (self.anna.first_name, self.anna.last_name, self.anna.year_of_birth),
            ("Anna", "Berg", 1990),
        )

    def test_applying_twice_changes_nothing(self):
        apply_links(audit_league(self.seed.a))
        before = self.users()
        audit = audit_league(self.seed.a)
        with (
            self.assertNumQueries(CHECK_QUERIES),
            CaptureQueriesContext(connection) as ctx,
        ):
            applied = apply_links(audit)
        self.assertEqual(applied.linked, ())
        self.assertEqual(applied.kept, (self.anna.pk, self.carl.pk))
        self.assertEqual(_writes(ctx), [])
        self.assertEqual(self.users(), before)

    def test_refuses_while_anyone_is_ambiguous(self):
        s = self.seed
        s.person(s.t1, "Ida", "Jung", 1994)
        s.person(s.t1, "Ida", "Jung", 1994)
        s.profile(s.t1, "Ida", "Jung", 1994, username="ida")
        audit = audit_league(s.a)
        with (
            self.assertNumQueries(0),
            self.assertRaisesMessage(LinksRefused, "ambiguous=2"),
        ):
            apply_links(audit)
        self.assertEqual(set(self.users().values()), {None})

    def test_refuses_a_user_already_linked_elsewhere(self):
        # the user matched here already belongs to a person of league B
        Person.objects.filter(pk=self.foreign.pk).update(user=self.anna_profile.user_id)
        audit = audit_league(self.seed.a)
        with (
            self.assertNumQueries(REFUSED_QUERIES),
            self.assertRaisesMessage(
                LinksRefused,
                f"user={self.anna_profile.user_id} held by person={self.foreign.pk}",
            ),
        ):
            apply_links(audit)
        self.assertIsNone(self.users()[self.carl.pk])

    def test_refuses_a_person_linked_to_another_user(self):
        other = User.objects.create_user("other")
        Person.objects.filter(pk=self.anna.pk).update(user=other)
        audit = audit_league(self.seed.a)
        with (
            self.assertNumQueries(REFUSED_QUERIES),
            self.assertRaisesMessage(
                LinksRefused, f"person={self.anna.pk} holds user={other.pk}"
            ),
        ):
            apply_links(audit)
        self.assertEqual(self.users()[self.anna.pk], other.pk)
        self.assertIsNone(self.users()[self.carl.pk])

    def test_nothing_matched_writes_nothing(self):
        empty = self.seed.b.__class__.objects.create(name="Leer")
        audit = audit_league(empty)
        with self.assertNumQueries(0):
            applied = apply_links(audit)
        self.assertEqual((applied.linked, applied.kept), ((), ()))

    def test_a_concurrent_link_is_refused_not_raised(self):
        audit = audit_league(self.seed.a)
        with (
            mock.patch.object(
                Person.objects.__class__,
                "bulk_update",
                side_effect=IntegrityError("duplicate user_id"),
            ),
            self.assertNumQueries(REFUSED_QUERIES),
            self.assertRaisesMessage(LinksRefused, "clashes: duplicate user_id"),
        ):
            apply_links(audit)
        self.assertEqual(set(self.users().values()), {None})

    def test_unlink_reaches_a_person_on_both_leagues_rosters(self):
        # Person.user is one field: a person also on league B's roster loses
        # the link that league B's apply wrote (documented in unlink_league)
        s = self.seed
        Playerlist.objects.create(
            team=s.t3, player=Player.objects.get(person=self.anna)
        )
        Person.objects.filter(pk=self.anna.pk).update(user=self.anna_profile.user_id)
        with self.assertNumQueries(1):
            self.assertEqual(unlink_league(s.b), 1)
        self.assertIsNone(self.users()[self.anna.pk])

    def test_unlink_clears_the_league_only(self):
        apply_links(audit_league(self.seed.a))
        apply_links(audit_league(self.seed.b))
        with self.assertNumQueries(1):
            cleared = unlink_league(self.seed.a)
        self.assertEqual(cleared, 2)
        users = self.users()
        self.assertIsNone(users[self.anna.pk])
        self.assertIsNone(users[self.carl.pk])
        self.assertIsNotNone(users[self.foreign.pk])
        # the users stay
        self.assertTrue(User.objects.filter(username="anna").exists())


class ApplyCommandTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        s = cls.seed = Seed()
        cls.anna = s.person(s.t1, "Anna", "Berg", 1990)
        cls.profile = s.profile(s.t1, "Anna", "Berg", 1990, username="anna")

    def run_command(self, *args):
        out = StringIO()
        call_command(
            "audit_identity_links", "--league", self.seed.a.slug, *args, stdout=out
        )
        return out.getvalue().strip().splitlines()

    def linked(self):
        return Person.objects.get(pk=self.anna.pk).user_id

    def test_apply_prints_the_audit_then_the_links(self):
        with self.assertNumQueries(COMMAND_QUERIES + CHECK_QUERIES + WRITE_QUERIES):
            lines = self.run_command("--apply", "--expect-matched", "1")
        self.assertEqual(
            lines[-1], f"league {self.seed.a.slug}: applied linked=1 already=0"
        )
        self.assertEqual(self.linked(), self.profile.user_id)
        self.assertEqual(
            self.run_command("--apply", "--expect-matched", "1")[-1],
            f"league {self.seed.a.slug}: applied linked=0 already=1",
        )

    def test_apply_refuses_while_ambiguous(self):
        s = self.seed
        s.person(s.t2, "Gus", "Haas", 1993)
        s.person(s.t2, "Gus", "Haas", 1993)
        s.profile(s.t2, "Gus", "Haas", 1993, username="gus")
        with (
            self.assertNumQueries(COMMAND_QUERIES),
            self.assertRaisesMessage(
                CommandError, "refused, nothing written: ambiguous=2"
            ),
        ):
            self.run_command("--apply", "--expect-matched", "1")
        self.assertIsNone(self.linked())

    def test_apply_refuses_when_the_audit_changed_since_the_review(self):
        s = self.seed
        s.person(s.t2, "Gus", "Haas", 1993)
        s.profile(s.t2, "Gus", "Haas", 1993, username="gus")
        with (
            self.assertNumQueries(COMMAND_QUERIES),
            self.assertRaisesMessage(
                CommandError, "matched=2, the reviewed audit had 1"
            ),
        ):
            self.run_command("--apply", "--expect-matched", "1")
        self.assertIsNone(self.linked())

    def test_apply_on_an_audit_with_nothing_matched_writes_nothing(self):
        Person.objects.filter(pk=self.anna.pk).update(first_name="Other")
        with self.assertNumQueries(COMMAND_QUERIES):
            lines = self.run_command("--apply", "--expect-matched", "0")
        self.assertEqual(
            lines[-1], f"league {self.seed.a.slug}: applied linked=0 already=0"
        )

    def test_unlink_is_the_rollback(self):
        self.run_command("--apply", "--expect-matched", "1")
        with self.assertNumQueries(2):
            lines = self.run_command("--unlink")
        self.assertEqual(lines, [f"league {self.seed.a.slug}: unlinked=1"])
        self.assertIsNone(self.linked())

    def test_apply_and_unlink_exclude_each_other(self):
        with (
            self.assertNumQueries(0),
            self.assertRaisesMessage(CommandError, "not allowed with argument"),
        ):
            self.run_command("--apply", "--unlink")

    def test_bad_flag_combinations_fail_before_any_query(self):
        for args, message in (
            (("--apply",), "--apply needs --expect-matched"),
            (("--expect-matched", "1"), "--expect-matched goes with --apply"),
            (("--unlink", "--list"), "--unlink prints no listing"),
        ):
            with (
                self.assertNumQueries(0),
                self.assertRaisesMessage(CommandError, message),
            ):
                self.run_command(*args)
        self.assertIsNone(self.linked())
