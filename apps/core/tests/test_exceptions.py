from rest_framework import status
from rest_framework.exceptions import ValidationError

from apps.core.exceptions import DomainError, api_exception_handler


def test_domain_error_uses_standard_error_envelope():
    response = api_exception_handler(
        DomainError("STALE_TRACK", "Track changed.", status.HTTP_409_CONFLICT, {"id": 8}),
        {},
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.data == {
        "error": {
            "code": "STALE_TRACK",
            "message": "Track changed.",
            "details": {"id": 8},
        }
    }


def test_validation_error_preserves_field_details_in_error_envelope():
    response = api_exception_handler(ValidationError({"email": ["Invalid address."]}), {})

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data == {
        "error": {
            "code": "VALIDATION_ERROR",
            "message": "The request contains invalid data.",
            "details": {"email": ["Invalid address."]},
        }
    }
