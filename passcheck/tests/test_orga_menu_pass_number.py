import pytest
from django.contrib.auth.models import AnonymousUser, User
from django.test import override_settings
from django.urls import reverse

from passcheck.menu import PasscheckMenuAddEntryToOrgaGameday


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt("menu item lookup, no query budget")
def test_orga_menu_has_the_pass_number_request_inbox_for_staff(rf):
    request = rf.get("/")
    request.user = User.objects.create_user("menu-staff", is_staff=True)
    items = PasscheckMenuAddEntryToOrgaGameday().get_menu_items(request)
    names = [item.get("name") for item in items]
    assert "offene Spieleränderungen" in names
    entry = next(
        item for item in items if item.get("name") == "offene Spieleränderungen"
    )
    assert entry["url"] == reverse("roster-pass-number-list")


def test_orga_menu_hides_the_pass_number_inbox_without_league_configure(rf):
    from unittest import mock

    request = rf.get("/")
    request.user = AnonymousUser()

    def decide(req, action, **kwargs):
        return action == "transfer.approve"

    with mock.patch("passcheck.menu.menu_can", side_effect=decide):
        items = PasscheckMenuAddEntryToOrgaGameday().get_menu_items(request)
    assert [item.get("name") for item in items] == ["offene Spielerwechsel"]


def test_orga_menu_hides_both_inboxes_without_staff_while_the_flag_is_off(rf):
    request = rf.get("/")
    request.user = AnonymousUser()

    with override_settings(AUTHZ_CONTEXT=False):
        items = PasscheckMenuAddEntryToOrgaGameday().get_menu_items(request)

    assert items == []


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt("menu item lookup, no query budget")
def test_orga_menu_shows_both_inboxes_to_every_signed_in_user(rf):
    request = rf.get("/")
    request.user = User.objects.create_user("menu-plain")

    with override_settings(AUTHZ_CONTEXT=True):
        items = PasscheckMenuAddEntryToOrgaGameday().get_menu_items(request)

    names = [item.get("name") for item in items]
    assert names == ["offene Spielerwechsel", "offene Spieleränderungen"]


def test_orga_menu_keeps_the_inboxes_hidden_from_anonymous_while_the_flag_is_on(rf):
    request = rf.get("/")
    request.user = AnonymousUser()

    with override_settings(AUTHZ_CONTEXT=True):
        items = PasscheckMenuAddEntryToOrgaGameday().get_menu_items(request)

    assert items == []
