"""Requests that used to answer with a 500 on the team pages."""

from datetime import date

from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from gamedays.models import Permissions, Team, UserPermissions, UserProfile
from gamedays.tests.setup_factories.factories import (
    GameinfoFactory,
    GameresultFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

UNKNOWN = 999999
HEADER = "Vorname;Nachname;Nummer;Position;Geburtsdatum\n"


class _Case(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.team = TeamFactory(name="A")
        cls.other = TeamFactory(name="B")
        cls.player = UserProfile.objects.create(team=cls.team, firstname="P")
        cls.admin = User.objects.create_superuser("root")
        cls.plain = User.objects.create_user("plain")  # has no UserProfile
        cls.manager = User.objects.create_user("manager")
        profile = UserProfile.objects.create(user=cls.manager, team=cls.team)
        UserPermissions.objects.create(
            permission=Permissions.objects.create(name="Teammanager"), user=profile
        )

    def send(self, user, name, arg, queries, method="get", data=None):
        if user is not None:
            self.client.force_login(user)
        pin_request_path_caches()
        with self.assertNumQueries(queries):
            return getattr(self.client, method)(reverse(name, args=[arg]), data or {})


class TestAccountWithoutProfile(_Case):
    def test_it_reads_the_team_page(self):
        response = self.send(self.plain, "teamdetail", self.team.pk, 12)
        assert response.status_code == 200
        assert response.context["allow_button_view"] is False

    def test_it_is_refused_every_edit_page(self):
        for name, arg, queries in (
            ("editteam", self.team.pk, 5),
            ("createuser", self.team.pk, 4),
            ("edituser", self.player.pk, 5),
        ):
            with self.subTest(name):
                response = self.send(self.plain, name, arg, queries)
                self.assertRedirects(
                    response, reverse("login"), fetch_redirect_response=False
                )

    def test_a_superuser_without_a_profile_edits_a_player(self):
        response = self.send(self.admin, "edituser", self.player.pk, 5)
        assert response.status_code == 200

    def test_a_team_manager_edits_only_the_own_team(self):
        assert self.send(self.manager, "createuser", self.team.pk, 7).status_code == 200
        assert (
            self.send(self.manager, "createuser", self.other.pk, 4).status_code == 302
        )


class TestUnknownIds(_Case):
    def test_they_answer_404(self):
        for name, method, queries in (
            ("teamdetail", "get", 4),
            ("editteam", "get", 5),
            ("edituser", "get", 5),
            ("playerdetail", "get", 4),
            ("deleteuser", "post", 5),
            ("deleteteam", "post", 4),
        ):
            with self.subTest(name):
                response = self.send(self.admin, name, UNKNOWN, queries, method)
                assert response.status_code == 404


class TestDeleteTeam(_Case):
    # query-assertion-exempt: send() pins the count of every request
    def test_a_get_deletes_nothing(self):
        response = self.send(self.admin, "deleteteam", self.other.pk, 0)
        assert response.status_code == 405
        assert Team.objects.filter(pk=self.other.pk).exists()

    # query-assertion-exempt: send() pins the count of every request
    def test_only_a_superuser_deletes(self):
        response = self.send(self.manager, "deleteteam", self.team.pk, 2, "post")
        self.assertRedirects(response, reverse("login"), fetch_redirect_response=False)
        assert Team.objects.filter(pk=self.team.pk).exists()

    # query-assertion-exempt: send() pins the count of every request
    def test_a_team_without_games_is_deleted(self):
        response = self.send(self.admin, "deleteteam", self.other.pk, 25, "post")
        assert response.status_code == 302
        assert not Team.objects.filter(pk=self.other.pk).exists()

    # query-assertion-exempt: send() pins the count of every request
    def test_a_team_with_games_stays_and_the_page_says_why(self):
        GameresultFactory(gameinfo=GameinfoFactory(), team=self.other)
        response = self.send(self.admin, "deleteteam", self.other.pk, 10, "post")
        self.assertRedirects(
            response,
            reverse("teamdetail", args=[self.other.pk]),
            fetch_redirect_response=False,
        )
        assert len(list(get_messages(response.wsgi_request))) == 1
        assert Team.objects.filter(pk=self.other.pk).exists()

    def test_the_team_page_posts_the_deletion(self):
        response = self.send(self.admin, "teamdetail", self.team.pk, 10)
        self.assertContains(
            response,
            f'action="{reverse("deleteteam", args=[self.team.pk])}" method="POST"',
        )


class TestPlayerCsv(_Case):
    def upload(self, raw, queries, team=None, name="players.csv"):
        data = {} if raw is None else {"file": SimpleUploadedFile(name, raw)}
        arg = self.team.pk if team is None else team
        return self.send(self.admin, "uploadplayerscsv", arg, queries, "post", data)

    def names(self):
        return list(
            UserProfile.objects.filter(team=self.team, playernumber__isnull=False)
            .order_by("pk")
            .values_list("firstname", "lastname", "playernumber", "birth_date")
        )

    # query-assertion-exempt: send() pins the count of every request
    def test_utf8_and_ansi_files_are_imported(self):
        rows = HEADER + "Jörg;Müller;7;QB;01.02.2000\n\n"
        for encoding in ("utf-8", "utf-8-sig", "cp1252"):
            with self.subTest(encoding):
                UserProfile.objects.filter(playernumber=7).delete()
                response = self.upload(rows.encode(encoding), 11)
                assert response.status_code == 302
                assert self.names() == [("Jörg", "Müller", 7, date(2000, 2, 1))]

    def test_a_bad_row_imports_nothing(self):
        good = "A;B;1;QB;01.01.2000\n"
        for bad in (
            "A;B\n",
            "A;B;x;QB;01.01.2000\n",
            "A;B;2;QB;2000-01-01\n",
            f"{'A' * 21};B;2;QB;01.01.2000\n",
        ):
            with self.subTest(bad):
                response = self.upload((HEADER + good + bad).encode(), 4)
                assert response.status_code == 200
                assert "3" in str(list(response.context["messages"])[0])
                assert self.names() == []

    def test_a_missing_empty_or_foreign_file_is_an_error_message(self):
        for raw, name in (
            (None, ""),
            (b"x", "players.txt"),
            (HEADER.encode(), "players.csv"),
            (b"\x81\x8d", "players.csv"),
        ):
            with self.subTest(raw):
                response = self.upload(raw, 4, name=name)
                assert response.status_code == 200
                assert len(list(response.context["messages"])) == 1

    def test_an_unknown_team_is_an_error_message(self):
        response = self.upload(HEADER.encode(), 4, team=UNKNOWN)
        assert response.status_code == 200
        assert len(list(response.context["messages"])) == 1
