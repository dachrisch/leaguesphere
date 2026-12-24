import logging
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import permissions
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import status

from passcheck.api.urls import API_PASSCHECK_EQUIPMENT_APPROVAL_URL
from passcheck.api.views import PasscheckApprovalUrlAPIView, PasscheckRosterAPIView
from passcheck.service.passcheck_service import PasscheckException, PasscheckService


class TestPasscheckApprovalUrl:
    def setup_method(self, method):
        self.factory = APIRequestFactory()

    def test_approval_url_needs_authentication(self):
        team_id = 5
        url = reverse(API_PASSCHECK_EQUIPMENT_APPROVAL_URL, kwargs={"team_id": team_id})
        request = self.factory.get(url)

        response = PasscheckApprovalUrlAPIView.as_view()(request)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @patch(
        "passcheck.service.request_api_service.RequestApiService.get_equipment_approval_url"
    )
    def test_get_success_url(self, mock_get_equipment_approval_url):
        expected_data = {"url": "https://approval.endpoint"}
        mock_get_equipment_approval_url.return_value = expected_data
        team_id = 5
        url = reverse(API_PASSCHECK_EQUIPMENT_APPROVAL_URL, kwargs={"team_id": team_id})
        request = self.factory.get(url)
        PasscheckApprovalUrlAPIView.permission_classes = [permissions.AllowAny]
        response = PasscheckApprovalUrlAPIView.as_view()(request)
        assert response.status_code == status.HTTP_200_OK
        assert response.data == expected_data

    @patch(
        "passcheck.service.request_api_service.RequestApiService.get_equipment_approval_url"
    )
    def test_team_has_no_approval_url(self, mock_get_equipment_approval_url):
        error_message = "Keine Equipment-Genehmigung gefunden für das Team: None"
        mock_get_equipment_approval_url.side_effect = ValueError(error_message)
        url = reverse(API_PASSCHECK_EQUIPMENT_APPROVAL_URL, kwargs={"team_id": 7})
        request = self.factory.get(url)
        PasscheckApprovalUrlAPIView.permission_classes = [permissions.AllowAny]
        response = PasscheckApprovalUrlAPIView.as_view()(request)
        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert str(response.data.get("detail")) == error_message


def _roster_request():
    request = APIRequestFactory().get("/")
    force_authenticate(request, user=get_user_model()(username="passcheck-user"))
    return request


@pytest.mark.django_db
@patch.object(PasscheckService, "get_roster_with_validation", return_value={"team": {}})
def test_roster_returns_the_service_payload(mock_lookup, django_assert_num_queries):
    # the team (legacy permission helper) and the rollout rows (R3-5's decide)
    with django_assert_num_queries(2):
        response = PasscheckRosterAPIView.as_view()(_roster_request(), pk=1, gameday=2)

    assert response.status_code == status.HTTP_200_OK
    assert response.data == {"team": {}}


@pytest.mark.django_db
@pytest.mark.parametrize("kwargs", [{"gameday": 2}, {"pk": 1}])
def test_roster_requires_team_and_gameday(kwargs, django_assert_num_queries):
    with django_assert_num_queries(1):
        response = PasscheckRosterAPIView.as_view()(_roster_request(), **kwargs)

    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
@patch.object(
    PasscheckService,
    "get_roster_with_validation",
    side_effect=PasscheckException("not allowed today"),
)
def test_roster_permission_denied(mock_lookup, django_assert_num_queries):
    with django_assert_num_queries(2):
        response = PasscheckRosterAPIView.as_view()(_roster_request(), pk=1, gameday=2)

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert str(response.data["detail"]) == "Kein Zugriff auf den Spieltag: 2"


@pytest.mark.django_db
@patch.object(
    PasscheckService,
    "get_roster_with_validation",
    side_effect=LookupError(
        'No EligibilityRule "Herren" for gameday "Gameday 7" found'
    ),
)
def test_roster_lookup_error_hides_the_cause_and_logs_it(
    mock_lookup, caplog, django_assert_num_queries
):
    with caplog.at_level(logging.ERROR, logger="passcheck.api.views"):
        with django_assert_num_queries(2):
            response = PasscheckRosterAPIView.as_view()(
                _roster_request(), pk=1, gameday=2
            )

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert str(response.data["detail"]) == "Nicht gefunden für Team 1 am Spieltag 2"
    assert "No EligibilityRule" in caplog.text
