import pytest

from apps.accounts.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("url", ["/lobby", "/r/ABC234", "/r/ABC234/recap", "/me/history"])
def test_private_pages_require_login(client, url):
    res = client.get(url)
    assert res.status_code == 302 and res["Location"].startswith("/login?next=")


def test_public_pages_render_and_set_csrf_cookie(client):
    for url in ("/", "/login", "/register"):
        res = client.get(url)
        assert res.status_code == 200
        assert "csrftoken" in res.cookies
        assert b'id="page-data"' in res.content


def test_signed_in_user_skips_auth_pages_and_next_is_safe(client):
    client.force_login(UserFactory())
    assert client.get("/login")["Location"] == "/lobby"
    assert client.get("/login?next=/r/ABC234")["Location"] == "/r/ABC234"
    assert client.get("/login?next=https://evil.example/")["Location"] == "/lobby"


def test_room_code_is_normalized_to_canonical_url(client):
    client.force_login(UserFactory())
    assert client.get("/r/abc-234")["Location"] == "/r/ABC234"
    assert client.get("/r/abc-234?debug=1")["Location"] == "/r/ABC234?debug=1"
    res = client.get("/r/ABC234")
    assert res.status_code == 200
    assert b"ABC-234" in res.content


def test_page_data_never_leaks_email(client):
    user = UserFactory(email="secret@example.com")
    client.force_login(user)
    assert b"secret@example.com" not in client.get("/lobby").content
