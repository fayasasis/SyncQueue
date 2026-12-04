import pytest
from drf_spectacular.generators import SchemaGenerator

# Every endpoint in IMPLEMENTATION_PLAN §8 must be documented.
EXPECTED = {
    "/api/auth/csrf/": {"get"},
    "/api/auth/register/": {"post"},
    "/api/auth/login/": {"post"},
    "/api/auth/logout/": {"post"},
    "/api/auth/me/": {"get", "patch"},
    "/api/auth/me/sessions/": {"get"},
    "/api/rooms/": {"get", "post"},
    "/api/rooms/{code}/": {"get"},
    "/api/rooms/{code}/join/": {"post"},
    "/api/rooms/{code}/leave/": {"post"},
    "/api/rooms/{code}/state/": {"get"},
    "/api/rooms/{code}/settings/": {"patch"},
    "/api/rooms/{code}/playback/": {"post"},
    "/api/rooms/{code}/end/": {"post"},
    "/api/rooms/{code}/members/": {"get"},
    "/api/rooms/{code}/members/{user_id}/role/": {"patch"},
    "/api/rooms/{code}/events/": {"get"},
    "/api/rooms/{code}/queue/": {"post"},
    "/api/queue-items/{id}/": {"delete"},
    "/api/queue-items/{id}/vote/": {"post"},
    "/api/queue-items/{id}/pin/": {"post", "delete"},
    "/api/rooms/{code}/skip-vote/": {"post", "delete"},
    "/api/rooms/{code}/crates/": {"get"},
    "/api/rooms/{code}/crates/{id}/": {"get", "delete"},
    "/api/catalog/suggest/": {"get"},
    "/api/catalog/search/": {"post"},
    "/api/catalog/playlists/{id}/": {"get"},
    "/api/catalog/tracks/{id}/": {"get"},
    "/api/rooms/{code}/recap/": {"get"},
    "/api/rooms/{code}/reactions/": {"post"},
    "/api/rooms/{code}/chat/": {"get", "post"},
    "/api/rooms/{code}/chat/{message_id}/": {"delete"},
}


@pytest.mark.django_db
def test_every_contract_endpoint_is_in_the_schema():
    paths = SchemaGenerator().get_schema(request=None, public=True)["paths"]
    for path, methods in EXPECTED.items():
        assert path in paths, path
        assert methods <= set(paths[path]), (path, set(paths[path]))
