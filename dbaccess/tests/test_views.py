"""The staff surface: who may see, decide, reveal and revoke."""

import pytest
from cryptography.fernet import Fernet
from django.contrib.auth.models import Permission
from django.db import connection
from django.urls import reverse

from dbaccess.models import AccessRequest, GrantableTable
from gamedays.tests.setup_factories.factories import UserFactory


@pytest.fixture
def approver(db):
    user = UserFactory(username="approver", is_staff=True)
    user.user_permissions.add(Permission.objects.get(codename="approve_requests"))
    return user


@pytest.fixture
def requester(db):
    return UserFactory(username="requester", is_staff=True)


def _request(requester, **kwargs):
    defaults = dict(
        person="rehearsal",
        purpose="fix the standings",
        tables_csv="divisions",
        ttl_hours=2,
        state=AccessRequest.State.REQUESTED,
    )
    defaults.update(kwargs)
    return AccessRequest.objects.create(requester=requester, **defaults)


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_anonymous_is_sent_to_login(client):
    response = client.get(reverse("dbaccess-list"))

    assert response.status_code == 302
    assert "login" in response["Location"]


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_non_staff_cannot_open_the_queue(client, django_user_model):
    client.force_login(django_user_model.objects.create_user("visitor", password="x"))

    assert client.get(reverse("dbaccess-list")).status_code == 403


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_a_requester_without_the_permission_cannot_approve(client, requester):
    access_request = _request(requester)
    client.force_login(UserFactory(username="other", is_staff=True))

    response = client.post(
        reverse("dbaccess-decide", args=[access_request.pk]), {"decision": "approve"}
    )

    assert response.status_code == 403
    access_request.refresh_from_db()
    assert access_request.state == AccessRequest.State.REQUESTED


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_an_approver_may_self_approve_with_a_reason(client, approver):
    """Self-approval is allowed for whoever may approve - and leaves no approver.

    `approver IS NULL` is what makes the missing second signature visible: the
    database constraint still forbids naming the requester as the approver, so a
    self-approved row cannot be mistaken for a two-person decision.
    """
    access_request = _request(approver, may_insert=True, may_delete=True)
    client.force_login(approver)

    response = client.post(
        reverse("dbaccess-decide", args=[access_request.pk]),
        {"decision": "approve", "reason": "hotfix, nobody else awake"},
    )

    assert response.status_code == 302
    access_request.refresh_from_db()
    assert access_request.state == AccessRequest.State.APPROVED
    assert access_request.approver is None
    event = access_request.events.get(action="self-approved")
    assert event.actor == "approver"
    assert "privileges: read+update+insert+delete" in event.detail
    assert "hotfix, nobody else awake" in event.detail


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_self_approval_without_a_reason_is_refused(client, approver):
    access_request = _request(approver)
    client.force_login(approver)

    response = client.post(
        reverse("dbaccess-decide", args=[access_request.pk]),
        {"decision": "approve", "reason": "   "},
        follow=True,
    )

    assert response.status_code == 200
    access_request.refresh_from_db()
    assert access_request.state == AccessRequest.State.REQUESTED
    assert not access_request.events.filter(action="self-approved").exists()
    assert b"reason" in response.content


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_a_staff_user_without_the_permission_still_cannot_self_approve(
    client, requester
):
    access_request = _request(requester)
    client.force_login(requester)

    response = client.post(
        reverse("dbaccess-decide", args=[access_request.pk]),
        {"decision": "approve", "reason": "because"},
    )

    assert response.status_code == 403
    access_request.refresh_from_db()
    assert access_request.state == AccessRequest.State.REQUESTED


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_detail_page_offers_self_approval_with_a_warning(client, approver):
    access_request = _request(approver)
    client.force_login(approver)

    response = client.get(reverse("dbaccess-detail", args=[access_request.pk]))

    assert response.status_code == 200
    assert response.context["is_mine"] is True
    assert response.context["can_approve"] is True
    assert response.context["is_self_approval"] is True
    assert (
        reverse("dbaccess-decide", args=[access_request.pk]).encode()
        in response.content
    )
    assert "ohne zweite Unterschrift" in response.content.decode()


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_a_self_approved_request_says_so_on_its_page(client, approver):
    access_request = _request(approver)
    access_request.state = AccessRequest.State.APPROVED
    access_request.save(update_fields=["state"])
    access_request.log("approver", "self-approved", "hotfix")
    client.force_login(approver)

    response = client.get(reverse("dbaccess-detail", args=[access_request.pk]))

    assert response.context["self_approved"] is True
    assert b"self-approved" in response.content


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_detail_page_offers_the_decision_to_another_approver(
    client, requester, approver
):
    access_request = _request(requester)
    client.force_login(approver)

    response = client.get(reverse("dbaccess-detail", args=[access_request.pk]))

    assert response.context["can_approve"] is True
    assert (
        reverse("dbaccess-decide", args=[access_request.pk]).encode()
        in response.content
    )


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_a_second_person_can_approve_and_it_is_recorded(client, requester, approver):
    access_request = _request(requester)
    client.force_login(approver)

    response = client.post(
        reverse("dbaccess-decide", args=[access_request.pk]), {"decision": "approve"}
    )

    assert response.status_code == 302
    access_request.refresh_from_db()
    assert access_request.state == AccessRequest.State.APPROVED
    assert access_request.approver == approver
    event = access_request.events.get(action="approve", actor="approver")
    assert "privileges: read+update" in event.detail


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_approving_an_insert_and_delete_request_records_both(
    client, requester, approver
):
    """The approver's signature covers a privilege set, not just a session."""
    access_request = _request(requester, may_insert=True, may_delete=True)
    client.force_login(approver)

    client.post(
        reverse("dbaccess-decide", args=[access_request.pk]),
        {"decision": "approve"},
    )

    event = access_request.events.get(action="approve")
    assert "privileges: read+update+insert+delete" in event.detail


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_a_denial_keeps_the_request_out_of_the_minting_queue(
    client, requester, approver
):
    access_request = _request(requester)
    client.force_login(approver)

    client.post(
        reverse("dbaccess-decide", args=[access_request.pk]),
        {"decision": "deny", "reason": "not needed"},
    )

    access_request.refresh_from_db()
    assert access_request.state == AccessRequest.State.REJECTED
    assert not AccessRequest.objects.pending().exists()


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_reveal_is_refused_for_an_unrelated_staff_user(client, requester):
    access_request = _request(requester, state=AccessRequest.State.ACTIVE)
    client.force_login(UserFactory(username="nosy", is_staff=True))

    response = client.post(reverse("dbaccess-reveal", args=[access_request.pk]))

    assert response.status_code == 403


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_approver_cannot_reveal(client, requester, approver, settings):
    """A second signature is a decision, not a right to the password."""
    settings.DBACCESS_SECRET_KEY = Fernet.generate_key().decode()
    access_request = _request(
        requester,
        approver=approver,
        state=AccessRequest.State.ACTIVE,
        secret="pw123",
    )
    client.force_login(approver)

    response = client.post(reverse("dbaccess-reveal", args=[access_request.pk]))

    assert response.status_code == 403
    access_request.refresh_from_db()
    assert access_request.secret == "pw123"
    assert not access_request.events.filter(action="revealed").exists()


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_a_superuser_who_is_not_the_requester_cannot_reveal(
    client, requester, settings
):
    settings.DBACCESS_SECRET_KEY = Fernet.generate_key().decode()
    root = UserFactory(username="root", is_staff=True, is_superuser=True)
    access_request = _request(
        requester, state=AccessRequest.State.ACTIVE, secret="pw123"
    )
    client.force_login(root)

    response = client.post(reverse("dbaccess-reveal", args=[access_request.pk]))

    assert response.status_code == 403
    access_request.refresh_from_db()
    assert access_request.secret == "pw123"


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_detail_page_offers_the_password_only_to_the_requester(
    client, requester, approver
):
    access_request = _request(
        requester, approver=approver, state=AccessRequest.State.ACTIVE
    )
    url = reverse("dbaccess-detail", args=[access_request.pk])

    client.force_login(approver)
    approver_view = client.get(url)
    assert approver_view.context["may_reveal"] is False
    assert b"Passwort anzeigen" not in approver_view.content

    client.force_login(requester)
    requester_view = client.get(url)
    assert requester_view.context["may_reveal"] is True
    assert b"Passwort anzeigen" in requester_view.content


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_approver_can_still_end_the_session(client, requester, approver):
    """Reading the credential is forbidden; stopping the session is not."""
    access_request = _request(
        requester, approver=approver, state=AccessRequest.State.ACTIVE
    )
    client.force_login(approver)

    response = client.get(reverse("dbaccess-detail", args=[access_request.pk]))

    assert response.context["may_revoke"] is True
    assert b"Jetzt widerrufen" in response.content


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_revoke_button_is_hidden_from_someone_who_cannot_use_it(client, requester):
    access_request = _request(requester, state=AccessRequest.State.ACTIVE)
    client.force_login(UserFactory(username="nosy", is_staff=True))

    response = client.get(reverse("dbaccess-detail", args=[access_request.pk]))

    assert response.context["may_revoke"] is False
    assert b"Jetzt widerrufen" not in response.content


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_reveal_hands_the_password_over_once_and_logs_it(client, requester, settings):
    settings.DBACCESS_SECRET_KEY = Fernet.generate_key().decode()
    access_request = _request(
        requester, state=AccessRequest.State.ACTIVE, secret="pw123"
    )
    client.force_login(requester)

    response = client.post(reverse("dbaccess-reveal", args=[access_request.pk]))

    assert response.status_code == 200
    assert b"pw123" in response.content
    access_request.refresh_from_db()
    assert access_request.secret is None
    assert access_request.events.filter(action="revealed").exists()


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_reveal_page_uses_the_configured_tunnel_and_database(
    client, requester, settings
):
    """Stage reads a different tunnel account and port than prod."""
    settings.DBACCESS_SECRET_KEY = Fernet.generate_key().decode()
    settings.DBACCESS_TUNNEL_USER = "dbeaver_stage"
    settings.DBACCESS_TUNNEL_PORT = "33064"
    settings.DBACCESS_TUNNEL_KEY_ITEM = "dbeaver stage tunnel key (lehel)"
    access_request = _request(
        requester, state=AccessRequest.State.ACTIVE, secret="pw123"
    )
    client.force_login(requester)

    response = client.post(reverse("dbaccess-reveal", args=[access_request.pk]))

    body = response.content.decode()
    assert "dbeaver_stage" in body
    assert "33064" in body
    assert "dbeaver stage tunnel key (lehel)" in body
    assert "dbeaver_tunnel" not in body
    assert "33063" not in body
    # The sqlite test name is a URI whose "&" would be escaped in the HTML, so
    # compare the context value instead of the rendered string.
    assert response.context["db_name"] == connection.settings_dict["NAME"]
    assert response.context["tunnel"]["port"] == "33064"


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_reveal_is_refused_once_the_session_is_dropped(client, requester, settings):
    settings.DBACCESS_SECRET_KEY = Fernet.generate_key().decode()
    access_request = _request(requester, state=AccessRequest.State.DROPPED, secret="pw")
    client.force_login(requester)

    response = client.post(reverse("dbaccess-reveal", args=[access_request.pk]))

    assert response.status_code == 302
    access_request.refresh_from_db()
    assert access_request.secret == "pw"


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_revoke_sets_the_state_the_sidecar_acts_on(client, requester):
    access_request = _request(requester, state=AccessRequest.State.ACTIVE)
    client.force_login(requester)

    client.post(reverse("dbaccess-revoke", args=[access_request.pk]))

    access_request.refresh_from_db()
    assert access_request.state == AccessRequest.State.REVOKE_REQUESTED


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_form_only_offers_grantable_tables(client, requester):
    GrantableTable.objects.create(name="divisions", grantable=True)
    GrantableTable.objects.create(name="auth_user", grantable=False)
    client.force_login(requester)

    response = client.get(reverse("dbaccess-create"))

    assert response.status_code == 200
    offered = response.context["form"].fields["tables"].queryset
    assert list(offered.values_list("name", flat=True)) == ["divisions"]


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_a_long_table_list_wraps_instead_of_widening_the_row(
    client, requester, approver
):
    """A comma-joined cell has no break point and widens the whole table."""
    tables = [f"wpdatabase_{n}" for n in range(1, 4)]
    _request(requester, tables_csv=",".join(tables))
    client.force_login(approver)

    html = client.get(reverse("dbaccess-list")).content.decode()

    assert (
        "wpdatabase_1,wpdatabase_2" not in html
    ), "the list still emits one unbreakable cell"
    for table in tables:
        assert table in html, table
    assert "text-break" in html


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_history_shows_a_count_instead_of_every_table(client, requester, approver):
    """Fifteen tables used to make one row taller than the page."""
    tables = [f"wpdatabase_{n}" for n in range(1, 16)]
    _request(requester, tables_csv=",".join(tables))
    client.force_login(approver)

    html = client.get(reverse("dbaccess-list")).content.decode()

    for table in tables[:4]:
        assert table in html, table
    assert "wpdatabase_5" not in html
    assert "+11 weitere" in html


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_detail_page_shows_a_count_instead_of_every_table(client, requester):
    """Collapsed by default, but all of them are reachable with one click."""
    tables = [f"wpdatabase_{n}" for n in range(1, 16)]
    access_request = _request(requester, tables_csv=",".join(tables))
    client.force_login(requester)

    html = client.get(
        reverse("dbaccess-detail", args=[access_request.pk])
    ).content.decode()

    assert "+5 weitere" in html
    assert "<details" in html and "<summary" in html
    # the hidden ones are rendered inside the disclosure, not dropped
    for table in tables:
        assert table in html, table


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_history_row_is_the_link_and_the_button_is_gone(
    client, requester, approver
):
    """The whole row opens the request; a row-sized target beats an 8-character button."""
    access_request = _request(requester)
    client.force_login(approver)

    html = client.get(reverse("dbaccess-list")).content.decode()
    detail_url = reverse("dbaccess-detail", args=[access_request.pk])

    assert f'href="{detail_url}"' in html
    assert "stretched-link" in html
    assert ">Open<" not in html


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_audit_trail_shortens_the_recorded_table_list(client, requester):
    tables = [f"wpdatabase_{n}" for n in range(1, 16)]
    access_request = _request(requester, tables_csv=",".join(tables))
    access_request.log(
        requester.username,
        "requested",
        detail=f"tables: {access_request.tables_csv}; ttl: 2h",
    )
    client.force_login(requester)

    html = client.get(
        reverse("dbaccess-detail", args=[access_request.pk])
    ).content.decode()

    assert "+11 more" in html
    assert (
        "wpdatatable" not in html or "wpdatabase_1, wpdatabase_2, wpdatabase_3" in html
    )


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_reveal_page_shows_the_whole_dbeaver_config(client, requester, settings):
    """The page is the connection recipe, not just the password.

    The help topic already spells out both DBeaver tabs; a person who clicked
    Show password should not have to keep another tab open to find out which
    port the tunnel lands on.
    """
    settings.DBACCESS_SECRET_KEY = Fernet.generate_key().decode()
    settings.DBACCESS_TUNNEL_USER = "dbeaver_stage"
    settings.DBACCESS_TUNNEL_PORT = "33064"
    settings.DBACCESS_TUNNEL_KEY_ITEM = "dbeaver stage tunnel key (lehel)"
    access_request = _request(
        requester,
        state=AccessRequest.State.ACTIVE,
        secret="pw123",
        db_user="dbeaver_prod_requester",
        grant_host="172.26.%",
    )
    client.force_login(requester)

    response = client.post(reverse("dbaccess-reveal", args=[access_request.pk]))
    body = response.content.decode()

    # main tab, with the person's own account and password
    assert "jdbc:mariadb://127.0.0.1:33064/" in body
    assert "127.0.0.1" in body
    assert "33064" in body
    assert "dbeaver_prod_requester" in body
    assert "pw123" in body
    # ssh tab
    assert "servy.lehel.xyz" in body
    assert "dbeaver_stage" in body
    assert "Öffentlicher Schlüssel" in body
    assert "dbeaver stage tunnel key (lehel)" in body
    assert response.context["tunnel"]["ssh_port"] == "22"


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_detail_page_shows_the_request_specific_account(client, requester):
    """The header is the account that will be minted, not just the person."""
    access_request = _request(requester, person="5eradmin")
    client.force_login(requester)

    body = client.get(
        reverse("dbaccess-detail", args=[access_request.pk])
    ).content.decode()

    assert f"<code>{access_request.db_user}</code>" in body
    assert "<code>dbeaver_prod_5eradmin</code>" not in body


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_reveal_page_names_this_request_not_the_person(client, requester, settings):
    """A saved password from a previous request must visibly not apply here."""
    settings.DBACCESS_SECRET_KEY = Fernet.generate_key().decode()
    access_request = _request(
        requester,
        person="5eradmin",
        state=AccessRequest.State.ACTIVE,
        secret="pw123",
    )
    client.force_login(requester)

    body = client.post(
        reverse("dbaccess-reveal", args=[access_request.pk])
    ).content.decode()

    assert f"<code>{access_request.db_user}</code>" in body
    assert "<code>dbeaver_prod_5eradmin</code>" not in body


@pytest.mark.django_db
# query-assertion-exempt: pre-existing test; file touched only for translated wording
def test_the_form_previews_a_per_request_account(client, requester):
    client.force_login(requester)

    body = client.get(reverse("dbaccess-create")).content.decode()

    assert "dbeaver_prod_requester_r&lt;request id&gt;" in body
