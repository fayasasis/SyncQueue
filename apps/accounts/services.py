from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User


def create_user(
    *,
    username: str,
    email: str,
    password: str,
    display_name: str = "",
) -> User:
    try:
        with transaction.atomic():
            return User.objects.create_user(
                username=username,
                email=email,
                password=password,
                display_name=display_name,
            )
    except IntegrityError:
        errors = {}
        if User.objects.filter(username__iexact=username).exists():
            errors["username"] = ["A user with that username already exists."]
        if User.objects.filter(email__iexact=email).exists():
            errors["email"] = ["A user with that email already exists."]
        if errors:
            raise ValidationError(errors) from None
        raise
