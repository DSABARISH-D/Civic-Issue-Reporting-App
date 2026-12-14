from django.conf import settings
from rest_framework import serializers

from departments.models import Department

from .models import User


class InputSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = data.keys() - self.fields.keys()
            if unknown:
                raise serializers.ValidationError(
                    {name: ["This field is not allowed."] for name in unknown}
                )
        return super().to_internal_value(data)


class EmailInput(InputSerializer):
    email = serializers.EmailField(max_length=254)

    def validate_email(self, value):
        return User.objects.normalize_email(value)


class LoginInput(EmailInput):
    password = serializers.CharField(trim_whitespace=False, max_length=256)


class ProfileInput(InputSerializer):
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    language = serializers.ChoiceField(choices=settings.LANGUAGES, required=False)


class PasswordInput(InputSerializer):
    token = serializers.CharField(max_length=2048)
    password = serializers.CharField(trim_whitespace=False, max_length=256)


class VerifyInput(PasswordInput, ProfileInput):
    pass


class StaffInput(EmailInput):
    role = serializers.ChoiceField(
        choices=[User.Role.ADMIN, User.Role.OFFICER, User.Role.WORKER]
    )
    department_id = serializers.PrimaryKeyRelatedField(
        source="department",
        queryset=Department.objects.filter(is_active=True),
        pk_field=serializers.UUIDField(),
        required=False,
    )

    def validate(self, attrs):
        needs_team = attrs["role"] in (User.Role.OFFICER, User.Role.WORKER)
        if needs_team != ("department" in attrs):
            raise serializers.ValidationError(
                {
                    "department_id": "Only officers and workers need an active department."
                }
            )
        return attrs


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "language",
            "role",
            "department_id",
        )
        read_only_fields = fields
