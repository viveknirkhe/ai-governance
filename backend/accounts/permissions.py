"""Every API request, except signing in and running the platform, is made inside one organization.

The browser names it in the X-Organization header. `IsMember` checks that the signed-in person
belongs to it and puts their membership on `request.user`. It is the default permission, and
every role check builds on it, so views never have to remember to check the organization.
"""

from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import Membership, Organization

ORGANIZATION_HEADER = "X-Organization"


def _named_organization(request):
    """The id in the X-Organization header, or None."""
    value = request.headers.get(ORGANIZATION_HEADER, "")
    return int(value) if value.isascii() and value.isdigit() and len(value) < 18 else None


def memberships_of(user):
    """The organizations this person can use now."""
    return (
        Membership.objects.filter(user=user, is_active=True, organization__is_active=True)
        .select_related("organization", "department")
        .order_by("organization__name")
    )


class IsMember(BasePermission):
    role_message = "You can't do this."

    def has_permission(self, request, view):
        user = request.user
        if not user.is_authenticated:
            return False
        organization = _named_organization(request)
        membership = memberships_of(user).filter(organization_id=organization).first() if organization else None
        user.membership = membership
        if membership is None:
            self.message = "You don't have access to this organization."
            return False
        self.message = self.role_message
        return self.allows(request, membership)

    def allows(self, request, membership):
        return True


class IsOrgAdmin(IsMember):
    role_message = "Only an administrator can do this."

    def allows(self, request, membership):
        return membership.is_admin


def _allow_operator(request):
    """Let a platform operator into the named organization, without any role in it."""
    if not (request.user.is_authenticated and request.user.is_platform_operator):
        return False
    organization = Organization.objects.filter(pk=_named_organization(request)).first()
    if organization is None:
        return False
    request.user.membership = Membership(organization=organization, user=request.user)  # never saved
    return True


class ManagesPeople(IsOrgAdmin):
    """An organization's administrators, and platform operators. Only for managing its people."""

    def has_permission(self, request, view):
        return super().has_permission(request, view) or _allow_operator(request)


class IsAdminOrManager(IsMember):
    role_message = "Only an administrator or manager can do this."

    def allows(self, request, membership):
        return membership.is_admin or membership.is_manager


class IsOversight(IsMember):
    role_message = "Only a manager, administrator or the CIO team can see this."

    def allows(self, request, membership):
        return membership.is_admin or membership.is_manager or membership.is_cio


class CioOrReadOnly(IsMember):
    role_message = "Only the CIO team can change this."

    def allows(self, request, membership):
        return request.method in SAFE_METHODS or membership.is_cio


class CioOnly(IsMember):
    role_message = "Only the CIO team can change the trust bar."

    def allows(self, request, membership):
        return membership.is_cio


class ManagerOrReadOnly(IsMember):
    role_message = "Only a manager can change this."

    def allows(self, request, membership):
        return request.method in SAFE_METHODS or membership.is_manager


class DepartmentAccess(ManagerOrReadOnly):
    """Operators can also read departments, to choose one when adding a person."""

    def has_permission(self, request, view):
        if super().has_permission(request, view):
            return True
        return request.method in SAFE_METHODS and _allow_operator(request)


class IsPlatformOperator(BasePermission):
    """Creates and suspends organizations."""

    message = "Only a platform operator can do this."

    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and request.user.is_platform_operator)
