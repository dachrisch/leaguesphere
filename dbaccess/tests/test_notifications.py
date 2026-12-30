"""Notification events for temporary database access requests."""

import pytest
from django.contrib.auth.models import Permission, User
from django.urls import reverse

from dbaccess.models import AccessRequest, GrantableTable
from dbaccess.views import approvers
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from notifications.models import EmailDelivery, Notification


@pytest.fixture(autouse=True)
def _pin_caches(db):
    pin_request_path_caches()


def _approver(username):
    user = User.objects.create_user(username, email=f"{username}@example.org")
    user.is_staff = True
    user.save(update_fields=["is_staff"])
    user.user_permissions.add(
        Permission.objects.get(
            codename="approve_requests", content_type__app_label="dbaccess"
        )
    )
    return user


def _grantable():
    return [
        GrantableTable.objects.create(name="divisions", grantable=True),
        GrantableTable.objects.create(name="team", grantable=True),
    ]


def _post_create(client, user, tables):
    client.force_login(user)
    return client.post(
        reverse("dbaccess-create"),
        {
            "purpose": "fix standings",
            "ticket_url": "",
            "ttl_hours": 2,
            "tables": [t.pk for t in tables],
        },
    )


@pytest.mark.django_db
def test_create_notifies_other_approvers_and_records_email(
    client, django_assert_num_queries
):
    tables = _grantable()
    requester = User.objects.create_user("requester", email="req@example.org")
    requester.is_staff = True
    requester.save(update_fields=["is_staff"])
    approver = _approver("approver")
    superuser = User.objects.create_superuser("root", "root@example.org", "pw")

    with django_assert_num_queries(35):
        response = _post_create(client, requester, tables)
    assert response.status_code == 302
    created = AccessRequest.objects.get()
    items = Notification.objects.filter(
        kind="dbaccess.request_created", subject=f"dbaccessrequest:{created.pk}"
    )
    assert {n.user for n in items} == {approver, superuser}
    assert all(n.read_at is None for n in items)
    delivery = EmailDelivery.objects.get(
        kind="dbaccess.request_created", recipient_email="approver@example.org"
    )
    assert delivery.status == EmailDelivery.RECORDED


@pytest.mark.django_db
def test_decide_resolves_approver_items_and_tells_the_requester(
    client, django_assert_num_queries
):
    tables = _grantable()
    requester = User.objects.create_user("requester", email="req@example.org")
    requester.is_staff = True
    requester.save(update_fields=["is_staff"])
    approver = _approver("approver")
    _post_create(client, requester, tables)
    created = AccessRequest.objects.get()

    client.force_login(approver)
    with django_assert_num_queries(17):
        response = client.post(
            reverse("dbaccess-decide", kwargs={"pk": created.pk}),
            {"decision": "approve", "reason": "ok"},
        )
    assert response.status_code == 302
    created.refresh_from_db()
    assert created.state == AccessRequest.State.APPROVED
    assert not Notification.objects.filter(
        subject=f"dbaccessrequest:{created.pk}", read_at__isnull=True
    ).exists()
    result = Notification.objects.get(user=requester, kind="dbaccess.request_approved")
    assert result.read_at is None
    assert result.url == reverse("dbaccess-detail", kwargs={"pk": created.pk})
    assert EmailDelivery.objects.filter(
        recipient_email="req@example.org", kind="dbaccess.request_approved"
    ).exists()


@pytest.mark.django_db
def test_self_approval_resolves_without_notifying_the_actor(
    client, django_assert_num_queries
):
    tables = _grantable()
    approver = _approver("approver")
    _post_create(client, approver, tables)
    created = AccessRequest.objects.get()
    assert not Notification.objects.filter(user=approver).exists()

    with django_assert_num_queries(13):
        response = client.post(
            reverse("dbaccess-decide", kwargs={"pk": created.pk}),
            {"decision": "approve", "reason": "urgent"},
        )
    assert response.status_code == 302
    created.refresh_from_db()
    assert created.state == AccessRequest.State.APPROVED
    assert not Notification.objects.filter(user=approver).exists()
    assert not EmailDelivery.objects.filter(
        recipient_email="approver@example.org"
    ).exists()


@pytest.mark.django_db
def test_approvers_without_exclusion_lists_active_approvers(django_assert_num_queries):
    approver = _approver("approver")
    with django_assert_num_queries(1):
        assert list(approvers()) == [approver]
