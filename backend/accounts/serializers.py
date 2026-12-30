from django.conf import settings
from rest_framework import serializers

from .fields import OrganizationRelatedField, UniqueNameInOrganization
from .models import Department, Membership, Organization, User
from .permissions import memberships_of


class DepartmentSerializer(UniqueNameInOrganization, serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = ["id", "name", "is_active"]


class PersonSerializer(serializers.ModelSerializer):
    """What every member can see about a colleague. Reads a Membership; `id` is the person's."""

    id = serializers.IntegerField(source="user.id", read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    department_name = serializers.CharField(source="department.name", default=None, read_only=True)

    class Meta:
        model = Membership
        fields = ["id", "full_name", "email", "job_title", "department", "department_name", "is_active"]
        read_only_fields = fields


class OwnMembershipSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source="organization.id", read_only=True)
    name = serializers.CharField(source="organization.name", read_only=True)

    class Meta:
        model = Membership
        fields = ["id", "name", "department", "job_title", "is_admin", "is_manager", "is_cio"]
        read_only_fields = fields


class MeSerializer(serializers.ModelSerializer):
    organizations = serializers.SerializerMethodField()
    can_set_passwords = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "full_name", "email", "is_platform_operator", "organizations", "can_set_passwords"]
        read_only_fields = fields

    def get_can_set_passwords(self, user) -> bool:
        return settings.ALLOW_PASSWORD_USERS

    def get_organizations(self, user):
        return OwnMembershipSerializer(memberships_of(user), many=True).data


class MemberSerializer(serializers.ModelSerializer):
    """Used by an organization's administrators to manage its people. Reads a Membership.

    The email and name belong to the person's sign-in, which other organizations may share,
    so they are given when the person is added and can't be changed here afterwards.
    """

    id = serializers.IntegerField(source="user.id", read_only=True)
    email = serializers.EmailField(source="user.email", max_length=191)
    full_name = serializers.CharField(source="user.full_name", max_length=150)
    department = OrganizationRelatedField(
        queryset=Department.objects.all(), allow_null=True, required=False
    )
    department_name = serializers.CharField(source="department.name", default=None, read_only=True)
    has_password = serializers.SerializerMethodField()
    password = serializers.CharField(
        write_only=True, required=False, allow_blank=True, max_length=256, trim_whitespace=False
    )

    class Meta:
        model = Membership
        fields = [
            "id", "email", "full_name", "job_title", "department", "department_name", "is_active",
            "is_admin", "is_manager", "is_cio", "has_password", "password", "created_at",
        ]
        read_only_fields = ["created_at"]

    def get_has_password(self, membership) -> bool:
        return membership.user.has_usable_password()

    def validate(self, attrs):
        if self.instance and "password" in attrs:
            raise serializers.ValidationError({"password": ["A password can only be set when adding someone."]})
        if self.instance and "user" in attrs:
            given = attrs.pop("user")
            email = given.get("email")
            if email is not None and User.objects.normalize_email(email) != self.instance.user.email:
                raise serializers.ValidationError({"email": ["An email address can't be changed."]})
            if given.get("full_name") not in (None, self.instance.user.full_name):
                raise serializers.ValidationError({"full_name": ["A name can't be changed here."]})
        return attrs


class OrganizationSerializer(serializers.ModelSerializer):
    """For platform operators. Deliberately says nothing about what is inside an organization."""

    member_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Organization
        fields = ["id", "name", "is_active", "member_count", "created_at"]
        read_only_fields = ["created_at"]


class NewOrganizationSerializer(OrganizationSerializer):
    admin_email = serializers.EmailField(max_length=191, write_only=True)
    admin_name = serializers.CharField(max_length=150, write_only=True)
    admin_password = serializers.CharField(
        write_only=True, required=False, allow_blank=True, max_length=256, trim_whitespace=False
    )

    class Meta(OrganizationSerializer.Meta):
        fields = OrganizationSerializer.Meta.fields + ["admin_email", "admin_name", "admin_password"]
