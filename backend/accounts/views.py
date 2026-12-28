from django.contrib.auth import authenticate, login, logout, password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import generics, mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from audit.services import diff, record
from config.exceptions import Conflict

from .models import Department, User
from .permissions import GovernanceAdminOrReadOnly, IsSystemAdmin
from .serializers import DepartmentSerializer, MeSerializer, PersonSerializer, UserSerializer
from .services import send_invitation, send_password_reset, user_for_token


class IPThrottle(SimpleRateThrottle):
    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class LoginIPThrottle(IPThrottle):
    scope = "login_ip"


class ResetIPThrottle(IPThrottle):
    scope = "reset_ip"


class LoginEmailThrottle(SimpleRateThrottle):
    scope = "login_email"

    def get_cache_key(self, request, view):
        email = request.data.get("email", "") if isinstance(request.data, dict) else ""
        email = User.objects.normalize_email(str(email))[:60]
        # Hex, because cache keys cannot contain spaces or control characters.
        return self.cache_format % {"scope": self.scope, "ident": email.encode().hex()[:160]}


@method_decorator(ensure_csrf_cookie, name="dispatch")
class MeView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        user = request.user
        return Response({"user": MeSerializer(user).data if user.is_authenticated else None})


class LoginSerializer(serializers.Serializer):
    email = serializers.CharField(max_length=191)
    password = serializers.CharField(max_length=256, trim_whitespace=False)


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [LoginIPThrottle, LoginEmailThrottle]

    def post(self, request):
        data = LoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        email = User.objects.normalize_email(data.validated_data["email"])
        user = authenticate(request, username=email, password=data.validated_data["password"])
        if user is None:
            record(request, "auth.login_failed", f"Failed sign-in for {email}", actor=None)
            raise serializers.ValidationError("That email and password don't match an active account.")
        login(request, user)
        record(request, "auth.login", "Signed in", actor=user)
        return Response({"user": MeSerializer(user).data})


class LogoutView(APIView):
    def post(self, request):
        record(request, "auth.logout", "Signed out")
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class EmailSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=191)


@method_decorator(csrf_protect, name="dispatch")
class ForgotPasswordView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ResetIPThrottle]

    def post(self, request):
        data = EmailSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        email = User.objects.normalize_email(data.validated_data["email"])
        user = User.objects.active().filter(email=email).first()
        if user:
            with transaction.atomic():
                send_password_reset(user)
                record(request, "auth.reset_requested", "Asked for a password reset", actor=user)
        # Same answer either way, so this cannot be used to find out who has an account.
        return Response({"detail": "If that address has an account, a link is on its way."})


class SetPasswordSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=100)
    token = serializers.CharField(max_length=200)
    password = serializers.CharField(max_length=256, trim_whitespace=False)


@method_decorator(csrf_protect, name="dispatch")
class SetPasswordView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ResetIPThrottle]

    def post(self, request):
        data = SetPasswordSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = user_for_token(data.validated_data["uid"], data.validated_data["token"])
        if user is None:
            raise serializers.ValidationError(
                "This link has expired or was already used. Ask for a new one."
            )
        password = data.validated_data["password"]
        try:
            password_validation.validate_password(password, user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages})
        with transaction.atomic():
            user.set_password(password)  # this also ends the person's other sessions
            user.save(update_fields=["password"])
            record(request, "auth.password_set", "Set a new password", actor=user)
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return Response({"user": MeSerializer(user).data})


class PeopleView(generics.ListAPIView):
    """Active colleagues, for choosing a RACI team."""

    serializer_class = PersonSerializer
    pagination_class = None
    queryset = User.objects.filter(is_active=True).select_related("department")


AUDITED_USER_FIELDS = [
    "email", "full_name", "job_title", "department", "is_active", "is_system_admin", "is_governance_admin",
    "is_cio_team",
]


class UserViewSet(
    mixins.ListModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet
):
    """People are deactivated, never deleted, so the audit trail stays complete."""

    permission_classes = [IsSystemAdmin]
    serializer_class = UserSerializer
    queryset = User.objects.select_related("department")
    pagination_class = None
    http_method_names = ["get", "post", "patch", "head", "options"]

    @transaction.atomic
    def perform_create(self, serializer):
        user = User.objects.create_user(**serializer.validated_data)
        serializer.instance = user
        record(
            self.request, "user.added", f"Added {user}", target=user,
            changes=diff({}, user, AUDITED_USER_FIELDS),
        )
        if user.is_active:
            send_invitation(user)

    @transaction.atomic
    def perform_update(self, serializer):
        # Lock the administrators so two simultaneous edits cannot remove the last one.
        list(User.objects.select_for_update().filter(is_system_admin=True).values_list("pk", flat=True))
        before = User.objects.get(pk=serializer.instance.pk)
        user = serializer.save()
        if not User.objects.active().filter(is_system_admin=True).exists():
            raise Conflict("There must be at least one active system administrator.")
        changes = diff(before, user, AUDITED_USER_FIELDS)
        if changes:
            record(self.request, "user.changed", f"Changed {user}", target=user, changes=changes)

    @action(detail=True, methods=["post"])
    def invite(self, request, pk=None):
        user = self.get_object()
        if not user.is_active:
            raise Conflict("Reactivate this person before sending a sign-in link.")
        with transaction.atomic():
            if user.has_usable_password():
                send_password_reset(user)
            else:
                send_invitation(user)
            record(request, "user.invited", f"Sent a sign-in link to {user.email}", target=user)
        return Response({"detail": f"Sign-in link sent to {user.email}."})


class AuditedLookupViewSet(
    mixins.ListModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet
):
    """Base for the lists governance admins maintain. Entries are retired, not deleted."""

    permission_classes = [GovernanceAdminOrReadOnly]
    pagination_class = None
    http_method_names = ["get", "post", "patch", "head", "options"]
    label = ""  # for the audit log's action names
    noun = ""  # for its summaries
    audited_fields = ["name", "is_active"]

    @transaction.atomic
    def perform_create(self, serializer):
        obj = serializer.save()
        record(
            self.request, f"{self.label}.added", f"Added {self.noun or self.label} {obj}", target=obj,
            changes=diff({}, obj, self.audited_fields),
        )

    @transaction.atomic
    def perform_update(self, serializer):
        before = type(serializer.instance).objects.get(pk=serializer.instance.pk)
        obj = serializer.save()
        changes = diff(before, obj, self.audited_fields)
        if changes:
            record(
                self.request, f"{self.label}.changed", f"Changed {self.noun or self.label} {obj}",
                target=obj, changes=changes,
            )


class DepartmentViewSet(AuditedLookupViewSet):
    queryset = Department.objects.all()
    serializer_class = DepartmentSerializer
    label = "department"
