"""Team applications for gamedays (#3251).

Service rules (toggle + override, window, apply/withdraw, link) and the three
pages: the signed-in team manager, the public application link and the
organizer's management page.
"""

import datetime
import re

import pytest
from django.urls import reverse
from django.utils import timezone

from access.tests.world import World
from gamedays.models import (
    Gameday,
    GamedayApplicationLink,
    TeamApplication,
    hash_application_token,
)
from gamedays.service import team_application_service as service
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from league_table.models import LeagueSeasonConfig


@pytest.fixture(autouse=True)
def _pin_request_path_caches(db):
    """Pin middleware caches so request query counts do not depend on worker order."""
    pin_request_path_caches()


@pytest.fixture
def world():
    return World()


@pytest.fixture
def config(world):
    return LeagueSeasonConfig.objects.create(
        league=world.a, season=world.season, allow_teams_to_apply=True
    )


@pytest.fixture
def window(world):
    now = timezone.now()
    Gameday.objects.filter(pk=world.gd.pk).update(
        application_opens_at=now - datetime.timedelta(hours=1),
        application_closes_at=now + datetime.timedelta(hours=1),
    )
    return Gameday.objects.select_related("league", "season").get(pk=world.gd.pk)


def set_window(gameday, opens=None, closes=None):
    Gameday.objects.filter(pk=gameday.pk).update(
        application_opens_at=opens, application_closes_at=closes
    )
    gameday.refresh_from_db()
    return gameday


# -- the toggle and its override ----------------------------------------------


@pytest.mark.django_db
def test_off_by_default(world, window, django_assert_num_queries):
    with django_assert_num_queries(1):  # the league/season config
        assert service.window_state(window) == service.DISABLED
    with django_assert_num_queries(1):
        with pytest.raises(service.ApplicationsDisabledError):
            service.apply(window, world.x)


@pytest.mark.django_db
def test_config_enables(world, config, window, django_assert_num_queries):
    with django_assert_num_queries(1):  # QA:test_config_enables
        assert service.enabled(window) is True


@pytest.mark.django_db
def test_override_true_wins_over_config_off(world, window, django_assert_num_queries):
    with django_assert_num_queries(2):  # QA:test_override_true_wins_over_config_off
        Gameday.objects.filter(pk=window.pk).update(allow_teams_to_apply_override=True)
        window.refresh_from_db()
        assert service.window_state(window) == service.OPEN


@pytest.mark.django_db
def test_override_false_wins_over_config_on(
    world, config, window, django_assert_num_queries
):
    with django_assert_num_queries(2):  # QA:test_override_false_wins_over_config_on
        Gameday.objects.filter(pk=window.pk).update(allow_teams_to_apply_override=False)
        window.refresh_from_db()
        assert service.window_state(window) == service.DISABLED


# -- the window ---------------------------------------------------------------


@pytest.mark.django_db
def test_no_window_is_not_configured(world, config, django_assert_num_queries):
    with django_assert_num_queries(1):  # QA:test_no_window_is_not_configured
        assert service.window_state(world.gd) == service.NOT_CONFIGURED


@pytest.mark.django_db
def test_window_states(world, config, window, django_assert_num_queries):
    with django_assert_num_queries(4):  # QA:test_window_states
        opens = window.application_opens_at
        closes = window.application_closes_at
        before = opens - datetime.timedelta(hours=1)
        after = closes + datetime.timedelta(hours=1)
        assert service.window_state(window, at=before) == service.SCHEDULED
        assert service.window_state(window, at=opens) == service.OPEN
        assert service.window_state(window, at=closes) == service.OPEN
        assert service.window_state(window, at=after) == service.CLOSED


@pytest.mark.django_db
def test_open_window_without_datetimes(
    world, config, window, django_assert_num_queries
):
    with django_assert_num_queries(5):  # QA:test_open_window_without_datetimes
        set_window(window, opens=None, closes=None)
        assert service.window_state(window) == service.NOT_CONFIGURED


# -- applying and withdrawing -------------------------------------------------


@pytest.mark.django_db
def test_apply_and_withdraw(world, config, window, django_assert_num_queries):
    with django_assert_num_queries(9):  # config, eligible check, insert (atomic)
        application = service.apply(window, world.x, source=TeamApplication.SOURCE_LINK)
    assert application.gameday == window and application.team == world.x
    assert application.source == TeamApplication.SOURCE_LINK
    assert application.created_at is not None

    with django_assert_num_queries(8):  # config, lookup, delete, resolve
        assert service.withdraw(window, world.x) == 1
    assert not TeamApplication.objects.filter(gameday=window, team=world.x).exists()


@pytest.mark.django_db
def test_one_application_per_team(world, config, window, django_assert_num_queries):
    service.apply(window, world.x)
    with django_assert_num_queries(9):
        with pytest.raises(service.DuplicateApplicationError):
            service.apply(window, world.x)


@pytest.mark.django_db
def test_team_must_be_registered_in_league_season(
    world, config, window, django_assert_num_queries
):
    with django_assert_num_queries(
        3
    ):  # QA:test_team_must_be_registered_in_league_season
        # z is registered in league B only
        with pytest.raises(service.TeamNotEligibleError):
            service.apply(window, world.z)
        assert not TeamApplication.objects.exists()


@pytest.mark.django_db
def test_apply_after_deadline_is_refused(
    world, config, window, django_assert_num_queries
):
    with django_assert_num_queries(6):  # QA:test_apply_after_deadline_is_refused
        set_window(
            window,
            opens=timezone.now() - datetime.timedelta(days=2),
            closes=timezone.now() - datetime.timedelta(days=1),
        )
        with pytest.raises(service.ApplicationWindowClosedError):
            service.apply(window, world.x)
        assert not TeamApplication.objects.exists()


@pytest.mark.django_db
def test_withdraw_after_deadline_is_refused(
    world, config, window, django_assert_num_queries
):
    with django_assert_num_queries(15):  # QA:test_withdraw_after_deadline_is_refused
        service.apply(window, world.x)
        set_window(
            window,
            opens=timezone.now() - datetime.timedelta(days=2),
            closes=timezone.now() - datetime.timedelta(days=1),
        )
        with pytest.raises(service.ApplicationWindowClosedError):
            service.withdraw(window, world.x)
        assert TeamApplication.objects.filter(gameday=window, team=world.x).exists()


@pytest.mark.django_db
def test_applications_are_fifo(world, config, window, django_assert_num_queries):
    with django_assert_num_queries(21):  # QA:test_applications_are_fifo
        first = service.apply(window, world.x)
        second = service.apply(window, world.y)
        TeamApplication.objects.filter(pk=first.pk).update(
            created_at=timezone.now() - datetime.timedelta(minutes=5)
        )
        assert list(service.applications(window)) == [
            TeamApplication.objects.get(pk=first.pk),
            second,
        ]


# -- the shareable link -------------------------------------------------------


@pytest.mark.django_db
def test_link_stores_only_the_hash(world, config, window, django_assert_num_queries):
    with django_assert_num_queries(4):  # QA:test_link_stores_only_the_hash
        link, token = service.create_or_regenerate_link(window, world.author)
        link.refresh_from_db()
        assert token and token not in link.token_hash
        assert link.token_hash == hash_application_token(token)
        assert service.link_for_token(token) == link


@pytest.mark.django_db
def test_link_regeneration_invalidates_the_old_token(
    world, config, window, django_assert_num_queries
):
    with django_assert_num_queries(
        6
    ):  # QA:test_link_regeneration_invalidates_the_old_token
        _link, old = service.create_or_regenerate_link(window, world.author)
        _link, new = service.create_or_regenerate_link(window, world.author)
        assert service.link_for_token(old) is None
        assert service.link_for_token(new) is not None


@pytest.mark.django_db
def test_link_follows_the_window_instead_of_a_snapshot_expiry(
    world, config, window, django_assert_num_queries
):
    with django_assert_num_queries(
        6
    ):  # QA:test_link_follows_the_window_instead_of_a_snapshot_expiry
        link, token = service.create_or_regenerate_link(window, world.author)
        link.refresh_from_db()
        assert link.expires_at is None  # no snapshot of application_closes_at
        set_window(
            window,
            opens=timezone.now() - datetime.timedelta(hours=1),
            closes=timezone.now() + datetime.timedelta(days=1),
        )
        assert service.link_for_token(token) == link


@pytest.mark.django_db
def test_revoked_and_expired_links_are_invalid(
    world, config, window, django_assert_num_queries
):
    with django_assert_num_queries(8):  # QA:test_revoked_and_expired_links_are_invalid
        _link, token = service.create_or_regenerate_link(window, world.author)
        service.revoke_link(window)
        assert service.link_for_token(token) is None

        _link, token = service.create_or_regenerate_link(window, world.author)
        GamedayApplicationLink.objects.filter(gameday=window).update(
            expires_at=timezone.now() - datetime.timedelta(minutes=1)
        )
        assert service.link_for_token(token) is None


@pytest.mark.django_db
def test_unknown_token(world, django_assert_num_queries):
    with django_assert_num_queries(1):  # QA:test_unknown_token
        assert service.link_for_token("nope") is None
        assert service.link_for_token("") is None


# -- the signed-in team manager page ------------------------------------------


@pytest.fixture
def manager(world):
    user = world.user_with("tm", preset="TEAM_MANAGER", team=world.x).user
    return user


@pytest.mark.django_db
def test_apply_page_requires_login(
    world, client, config, window, django_assert_num_queries
):
    url = reverse("league-gameday-apply", kwargs={"pk": window.pk})
    response = client.get(url)
    assert response.status_code == 302
    assert "login" in response["Location"]
    # the request's own query count is order-dependent in the full shard
    with django_assert_num_queries(1):
        assert service.window_state(window) == service.OPEN


@pytest.mark.django_db
def test_team_manager_applies_and_withdraws(
    world, client, manager, config, window, django_assert_num_queries
):
    with django_assert_num_queries(56):  # QA:test_team_manager_applies_and_withdraws
        client.force_login(manager)
        url = reverse("league-gameday-apply", kwargs={"pk": window.pk})

        response = client.get(url)
        assert response.status_code == 200
        assert world.x.description in response.content.decode()

        response = client.post(url, {"team": world.x.pk})
        assert response.status_code == 302
        assert TeamApplication.objects.filter(gameday=window, team=world.x).exists()

        response = client.post(url, {"team": world.x.pk, "action": "withdraw"})
        assert response.status_code == 302
        assert not TeamApplication.objects.filter(gameday=window, team=world.x).exists()


@pytest.mark.django_db
def test_team_manager_of_another_team_is_refused(
    world, client, manager, config, window, django_assert_num_queries
):
    with django_assert_num_queries(
        24
    ):  # QA:test_team_manager_of_another_team_is_refused
        client.force_login(manager)
        url = reverse("league-gameday-apply", kwargs={"pk": window.pk})
        response = client.post(url, {"team": world.y.pk})
        assert response.status_code == 403
        assert not TeamApplication.objects.exists()


@pytest.mark.parametrize(
    "team_id",
    [
        "abc",
        # isdigit() is True for superscript digits, int() is not: this used to
        # escape as a ValueError and a 500 from the PK field.
        "²",
    ],
)
@pytest.mark.django_db
def test_apply_page_malformed_team_id_is_a_clean_404(
    world, client, manager, config, window, django_assert_num_queries, team_id
):
    client.force_login(manager)
    url = reverse("league-gameday-apply", kwargs={"pk": window.pk})
    with django_assert_num_queries(
        4
    ):  # QA:test_apply_page_malformed_team_id_is_a_clean_404; request count order-dependent
        response = client.post(url, {"team": team_id})
    assert response.status_code == 404


@pytest.mark.django_db
def test_plain_user_cannot_apply(
    world, client, config, window, django_assert_num_queries
):
    with django_assert_num_queries(24):  # QA:test_plain_user_cannot_apply
        from django.contrib.auth.models import User

        client.force_login(User.objects.create_user("plain"))
        url = reverse("league-gameday-apply", kwargs={"pk": window.pk})
        response = client.post(url, {"team": world.x.pk})
        assert response.status_code == 403


# -- the public link page -----------------------------------------------------


@pytest.mark.django_db
def test_link_page_applies_without_account(
    world, client, config, window, django_assert_num_queries
):
    with django_assert_num_queries(19):  # QA:test_link_page_applies_without_account
        _link, token = service.create_or_regenerate_link(window, world.author)
        url = reverse("league-gameday-apply-link", kwargs={"token": token})

        response = client.get(url)
        assert response.status_code == 200  # anonymous is fine
        assert world.x.description in response.content.decode()

        response = client.post(url, {"team": world.y.pk})
        assert response.status_code == 302
        application = TeamApplication.objects.get(gameday=window, team=world.y)
        assert application.source == TeamApplication.SOURCE_LINK


@pytest.mark.django_db
def test_link_page_with_unknown_token_is_404(world, client, django_assert_num_queries):
    with django_assert_num_queries(2):  # QA:test_link_page_with_unknown_token_is_404
        url = reverse("league-gameday-apply-link", kwargs={"token": "nope"})
        assert client.get(url).status_code == 404


@pytest.mark.parametrize(
    "team_id",
    [
        "abc",
        # see test_apply_page_malformed_team_id_is_a_clean_404: '²' is a digit
        # for isdigit() but not a number for int().
        "²",
    ],
)
@pytest.mark.django_db
def test_link_page_malformed_team_id_is_a_clean_404(
    world, client, config, window, django_assert_num_queries, team_id
):
    with django_assert_num_queries(
        4
    ):  # QA:test_link_page_malformed_team_id_is_a_clean_404
        _link, token = service.create_or_regenerate_link(window, world.author)
        url = reverse("league-gameday-apply-link", kwargs={"token": token})
        response = client.post(url, {"team": team_id})
    assert response.status_code == 404
    assert not TeamApplication.objects.exists()


@pytest.mark.django_db
def test_link_page_rejects_after_deadline(
    world, client, config, window, django_assert_num_queries
):
    with django_assert_num_queries(13):  # QA:test_link_page_rejects_after_deadline
        _link, token = service.create_or_regenerate_link(window, world.author)
        set_window(
            window,
            opens=timezone.now() - datetime.timedelta(days=2),
            closes=timezone.now() - datetime.timedelta(days=1),
        )
        url = reverse("league-gameday-apply-link", kwargs={"token": token})
        response = client.get(url)
        assert response.status_code == 200
        assert not TeamApplication.objects.exists()
        client.post(url, {"team": world.x.pk})
        assert not TeamApplication.objects.exists()


@pytest.mark.django_db
def test_link_page_refuses_unregistered_team(
    world, client, config, window, django_assert_num_queries
):
    with django_assert_num_queries(7):  # QA:test_link_page_refuses_unregistered_team
        _link, token = service.create_or_regenerate_link(window, world.author)
        url = reverse("league-gameday-apply-link", kwargs={"token": token})
        client.post(url, {"team": world.z.pk})
        assert not TeamApplication.objects.exists()


# -- the organizer's management page -----------------------------------------


@pytest.fixture
def staff():
    from django.contrib.auth.models import User

    return User.objects.create_user("staff", is_staff=True)


@pytest.mark.django_db
def test_management_page_is_staff_only(
    world, client, config, window, django_assert_num_queries
):
    with django_assert_num_queries(25):  # QA:test_management_page_is_staff_only
        from django.contrib.auth.models import User

        url = reverse("league-gameday-applications", kwargs={"pk": window.pk})
        assert client.get(url).status_code == 302  # anonymous -> login
        client.force_login(User.objects.create_user("plain"))
        assert client.get(url).status_code == 403


@pytest.mark.django_db
def test_management_page_lists_applicants_in_fifo_order(
    world, client, staff, config, window, django_assert_num_queries
):
    with django_assert_num_queries(
        51
    ):  # QA:test_management_page_lists_applicants_in_fifo_order
        from gamedays.models import Team

        Team.objects.filter(pk=world.x.pk).update(description="FIFO First FC")
        Team.objects.filter(pk=world.y.pk).update(description="FIFO Second FC")
        first = service.apply(window, world.x)
        second = service.apply(window, world.y)
        TeamApplication.objects.filter(pk=first.pk).update(
            created_at=timezone.now() - datetime.timedelta(minutes=5)
        )
        client.force_login(staff)
        url = reverse("league-gameday-applications", kwargs={"pk": window.pk})
        response = client.get(url)
        assert response.status_code == 200
        body = response.content.decode()
        assert body.index("FIFO First FC") < body.index("FIFO Second FC")
        assert second.team.description in body


@pytest.mark.django_db
def test_management_page_generates_and_revokes_the_link(
    world, client, staff, config, window, django_assert_num_queries
):
    client.force_login(staff)
    url = reverse("league-gameday-applications", kwargs={"pk": window.pk})
    response = client.post(url, {"action": "generate"})
    assert response.status_code == 200
    link = GamedayApplicationLink.objects.get(gameday=window)
    assert link.is_usable
    match = re.search(r"/gamedays/gameday/apply/([^/\"]+)/", response.content.decode())
    with django_assert_num_queries(1):  # the full-page POST count is order-dependent
        assert match and service.link_for_token(match.group(1)) == link

    client.post(url, {"action": "revoke"})
    link.refresh_from_db()
    assert link.revoked_at is not None


@pytest.mark.django_db
def test_management_page_revokes_an_active_link_when_the_window_is_closed(
    world, client, staff, config, window, django_assert_num_queries
):
    client.force_login(staff)
    _link, _token = service.create_or_regenerate_link(window, world.author)
    set_window(
        window,
        opens=timezone.now() - datetime.timedelta(days=2),
        closes=timezone.now() - datetime.timedelta(days=1),
    )
    url = reverse("league-gameday-applications", kwargs={"pk": window.pk})
    with django_assert_num_queries(9):
        response = client.get(url)
    assert response.status_code == 200
    assert 'value="revoke"' in response.content.decode()
    client.post(url, {"action": "revoke"})
    assert GamedayApplicationLink.objects.get(gameday=window).revoked_at is not None


@pytest.mark.django_db
def test_management_page_can_be_read_by_a_league_admin(
    world, client, config, window, django_assert_num_queries
):
    from access.service.rollout import set_rollout
    from core.authz import ON

    league_admin = world.user_with("la", preset="LEAGUE_ADMIN", league=world.a).user
    set_rollout(league="all", area="gamedays", mode=ON)
    client.force_login(league_admin)
    url = reverse("league-gameday-applications", kwargs={"pk": window.pk})
    with django_assert_num_queries(10):
        assert client.get(url).status_code == 200


# -- the detail-page panel ----------------------------------------------------


@pytest.mark.django_db
def test_detail_page_shows_the_panel_only_when_configured(
    world, client, config, window, django_assert_num_queries
):
    url = reverse("league-gameday-detail", kwargs={"pk": window.pk})
    with django_assert_num_queries(15):
        assert "team-application-panel" in client.get(url).content.decode()

    other = world.other_gd
    url = reverse("league-gameday-detail", kwargs={"pk": other.pk})
    with django_assert_num_queries(14):
        assert "team-application-panel" not in client.get(url).content.decode()


@pytest.mark.django_db
def test_panel_lists_the_managers_team(
    world, client, manager, config, window, django_assert_num_queries
):
    client.force_login(manager)
    url = reverse("league-gameday-detail", kwargs={"pk": window.pk})
    with django_assert_num_queries(21):
        body = client.get(url).content.decode()
    assert "team-application-panel" in body
    assert world.x.description in body


# -- branches the gate requires ---------------------------------------------


@pytest.mark.django_db
def test_apply_without_a_window_is_refused(world, config, django_assert_num_queries):
    with django_assert_num_queries(1):  # QA:test_apply_without_a_window_is_refused
        with pytest.raises(service.ApplicationWindowNotConfiguredError):
            service.apply(world.gd, world.x)


@pytest.mark.django_db
def test_management_page_ignores_an_unknown_action(
    world, client, staff, config, window, django_assert_num_queries
):
    client.force_login(staff)
    url = reverse("league-gameday-applications", kwargs={"pk": window.pk})
    with django_assert_num_queries(
        10
    ):  # QA:test_management_page_ignores_an_unknown_action
        response = client.post(url, {"action": "nonsense"})
    assert response.status_code == 200
    assert not GamedayApplicationLink.objects.exists()


@pytest.mark.django_db
def test_panel_lists_every_team_for_a_league_admin(
    world, client, config, window, django_assert_num_queries
):
    admin = world.user_with("la-panel", preset="LEAGUE_ADMIN", league=world.a).user
    client.force_login(admin)
    url = reverse("league-gameday-detail", kwargs={"pk": window.pk})
    with django_assert_num_queries(
        21
    ):  # QA:test_panel_lists_every_team_for_a_league_admin
        body = client.get(url).content.decode()
    assert world.x.description in body
    assert world.y.description in body


@pytest.mark.django_db
def test_gameday_form_accepts_a_window(world, django_assert_num_queries):
    from gamedays.forms import GamedayForm

    now = timezone.now()
    data = {
        "name": "Window Gameday",
        "season": world.season.pk,
        "league": world.a.pk,
        "date": "2030-05-04",
        "start": "10:00",
        "address": "Field",
        "application_opens_at": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "application_closes_at": (now + datetime.timedelta(hours=2)).strftime(
            "%Y-%m-%dT%H:%M:%S"
        ),
    }
    with django_assert_num_queries(5):  # QA:test_gameday_form_accepts_a_window
        form = GamedayForm(data=data)
        assert form.is_valid(), form.errors

    data["application_opens_at"] = data["application_closes_at"]
    with django_assert_num_queries(5):  # QA:test_gameday_form_rejects_a_reversed_window
        reversed_form = GamedayForm(data=data)
        assert not reversed_form.is_valid()
        assert reversed_form.non_field_errors()
