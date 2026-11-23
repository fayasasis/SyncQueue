def test_request_id_is_echoed_and_server_timing_is_present(api_client):
    response = api_client.get("/api/auth/csrf/", HTTP_X_REQUEST_ID="request-123")

    assert response.status_code == 200
    assert response["X-Request-ID"] == "request-123"
    assert "db;dur=" in response["Server-Timing"]
    assert "app;dur=" in response["Server-Timing"]


def test_invalid_request_id_is_replaced(api_client):
    response = api_client.get("/api/auth/csrf/", HTTP_X_REQUEST_ID="not a valid id!")

    assert response.status_code == 200
    assert response["X-Request-ID"] != "not a valid id!"
