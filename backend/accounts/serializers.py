from rest_framework import serializers

from .models import Department, User


class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = ["id", "name", "is_active"]


class PersonSerializer(serializers.ModelSerializer):
    """What every signed-in person can see about a colleague."""

    department_name = serializers.CharField(source="department.name", default=None, read_only=True)

    class Meta:
        model = User
        fields = ["id", "full_name", "email", "job_title", "department", "department_name", "is_active"]
        read_only_fields = fields


class MeSerializer(PersonSerializer):
    class Meta(PersonSerializer.Meta):
        fields = PersonSerializer.Meta.fields + ["is_system_admin", "is_governance_admin", "is_cio_team"]
        read_only_fields = fields


class UserSerializer(serializers.ModelSerializer):
    """Used by system administrators to manage who can sign in."""

    department_name = serializers.CharField(source="department.name", default=None, read_only=True)
    has_password = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id", "email", "full_name", "job_title", "department", "department_name", "is_active",
            "is_system_admin", "is_governance_admin", "is_cio_team", "has_password", "last_login", "created_at",
        ]
        read_only_fields = ["last_login", "created_at"]
        extra_kwargs = {"email": {"validators": []}}  # checked below, after normalizing

    def get_has_password(self, user) -> bool:
        return user.has_usable_password()

    def validate_email(self, value):
        value = User.objects.normalize_email(value)
        if len(value) > 191:
            raise serializers.ValidationError("This email address is too long.")
        clash = User.objects.filter(email=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError("Someone with this email address has already been added.")
        return value
