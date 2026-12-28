from rest_framework.permissions import SAFE_METHODS, BasePermission


class IsSystemAdmin(BasePermission):
    message = "Only a system administrator can do this."

    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and request.user.is_system_admin)


class IsAnyAdmin(BasePermission):
    message = "Only an administrator can do this."

    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and request.user.is_any_admin)


class CioTeamOrReadOnly(BasePermission):
    message = "Only the CIO team can change the approved AI vendors and models."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        return request.method in SAFE_METHODS or request.user.is_cio_team


class GovernanceAdminOrReadOnly(BasePermission):
    message = "Only a governance administrator can change this."

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        return request.method in SAFE_METHODS or request.user.is_governance_admin
