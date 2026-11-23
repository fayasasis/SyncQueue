from collections.abc import Mapping

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.accounts.models import User


class EmptySerializer(serializers.Serializer):
    pass


class UserPublicSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "display_name", "avatar_color")
        read_only_fields = fields


class UserDetailSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username", "email", "display_name", "avatar_color")
        read_only_fields = fields


class RegisterSerializer(serializers.Serializer):
    username = serializers.RegexField(
        regex=r"^[A-Za-z0-9_.]{3,30}$",
        min_length=3,
        max_length=30,
    )
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    display_name = serializers.CharField(max_length=40, allow_blank=True, required=False)

    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            return super().to_internal_value(data)
        extra_fields = set(data) - {"username", "email", "password", "display_name"}
        if extra_fields:
            raise serializers.ValidationError(
                {field: ["Unknown field."] for field in sorted(extra_fields)}
            )
        return super().to_internal_value(data)

    def validate_username(self, value: str) -> str:
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("A user with that username already exists.")
        return value

    def validate_email(self, value: str) -> str:
        email = value.strip().casefold()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError("A user with that email already exists.")
        return email

    def validate(self, attrs):
        user = User(username=attrs["username"], email=attrs["email"])
        try:
            validate_password(attrs["password"], user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from exc
        return attrs


class LoginSerializer(serializers.Serializer):
    username_or_email = serializers.CharField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            return super().to_internal_value(data)
        extra_fields = set(data) - {"username_or_email", "password"}
        if extra_fields:
            raise serializers.ValidationError(
                {field: ["Unknown field."] for field in sorted(extra_fields)}
            )
        return super().to_internal_value(data)


class ProfileUpdateSerializer(serializers.Serializer):
    display_name = serializers.CharField(max_length=40, allow_blank=True, required=False)
    avatar_color = serializers.RegexField(regex=r"^#[0-9A-Fa-f]{6}$", required=False)

    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            return super().to_internal_value(data)
        extra_fields = set(data) - {"display_name", "avatar_color"}
        if extra_fields:
            raise serializers.ValidationError(
                {field: ["Unknown field."] for field in sorted(extra_fields)}
            )
        return super().to_internal_value(data)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one profile field to update.")
        return attrs
