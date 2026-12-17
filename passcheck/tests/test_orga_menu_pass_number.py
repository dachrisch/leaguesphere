import pytest
from django.contrib.auth.models import User
from django.urls import reverse

from passcheck.menu import PasscheckMenuAddEntryToOrgaGameday


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt("menu item lookup, no query budget")
def test_orga_menu_has_the_pass_number_request_inbox_for_staff(rf):
    request = rf.get("/")
    request.user = User.objects.create_user("menu-staff", is_staff=True)
    items = PasscheckMenuAddEntryToOrgaGameday().get_menu_items(request)
    names = [item.get("name") for item in items]
    assert "Passnummern-Anträge" in names
    entry = next(item for item in items if item.get("name") == "Passnummern-Anträge")
    assert entry["url"] == reverse("roster-pass-number-list")
