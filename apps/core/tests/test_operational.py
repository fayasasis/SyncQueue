from unittest.mock import patch

import pytest
from django.db import OperationalError


@pytest.mark.django_db
def test_healthz_reports_database_status_and_standard_headers(api_client):
    response = api_client.get("/healthz/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response["X-Request-ID"]
    assert "Server-Timing" in response


def test_healthz_returns_503_when_database_is_unavailable(api_client):
    with patch("apps.core.views.connection.cursor", side_effect=OperationalError("unavailable")):
        response = api_client.get("/healthz/")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
    assert response["X-Request-ID"]
    assert "Server-Timing" in response


def test_openapi_docs_are_available(api_client):
    response = api_client.get("/api/docs/")

    assert response.status_code == 200
    assert "SwaggerUIBundle" in response.content.decode()
