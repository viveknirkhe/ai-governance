from django.conf import settings
from django.contrib.auth import password_validation
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework.exceptions import ValidationError

from audit.services import diff, record
from config.exceptions import Conflict
from notifications.services import queue_email
from proposals.models import Category
from trustbar.services import add_default_controls

from .models import Department, Membership, Organization, User

STARTER_DEPARTMENTS = [
    "Customer Support", "Engineering", "Finance", "Human Resources", "IT", "Legal",
    "Marketing", "Operations", "Sales",
]
STARTER_CATEGORIES = [
    "Content generation", "Customer service", "Data analysis and forecasting", "Decision support",
    "Document processing", "Search and knowledge", "Software development", "Workflow automation",
]
AUDITED_MEMBER_FIELDS = ["job_title", "department", "is_active", "is_admin", "is_manager", "is_cio"]


def _actor(request):
    """Management commands have no request, so the audit log says "System"."""
    return {"actor": None} if request is None else {}


def password_link(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    # The token is in the fragment so it never reaches server or proxy logs.
    return f"{settings.FRONTEND_URL}/set-password#uid={uid}&token={token}"


def user_for_token(uid, token):
    try:
        user = User.objects.get(pk=urlsafe_base64_decode(uid).decode(), is_active=True)
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        return None
    return user if default_token_generator.check_token(user, token) else None


def send_invitation(membership):
    """A new person chooses a password. Someone with a sign-in already is told where to go."""
    user, organization = membership.user, membership.organization
    start = f"Hello {user.full_name},\n\nYou have been added to {organization.name} on AI Governance.\n\n"
    if user.has_usable_password():
        text = (
            f"Sign in with your usual email address and password:\n"
            f"{settings.FRONTEND_URL}/o/{organization.pk}/"
        )
    else:
        text = (
            f"Choose a password to get started:\n{password_link(user)}\n\n"
            "This link works once and expires in 3 days."
        )
    queue_email(user, f"You have been added to {organization.name}", start + text, sensitive=True)


def send_password_reset(user):
    queue_email(
        user,
        "Reset your AI Governance password",
        f"Hello {user.full_name},\n\n"
        f"Use this link to choose a new password:\n{password_link(user)}\n\n"
        "The link works once and expires in 3 days. If you did not ask for this, you can ignore it.",
        sensitive=True,
    )


def _check_new_password(existing, email, full_name, password):
    if not settings.ALLOW_PASSWORD_USERS:
        raise ValidationError({"password": ["Setting passwords is turned off. Send an invitation instead."]})
    # Setting one for an existing sign-in would hand over that person's other organizations.
    if existing is not None:
        raise ValidationError(
            {"password": ["This email already has a sign-in. Leave the password empty to add them."]}
        )
    try:
        password_validation.validate_password(password, User(email=email, full_name=full_name))
    except DjangoValidationError as exc:
        raise ValidationError({"password": exc.messages})


@transaction.atomic
def add_member(request, organization, email, full_name, password="", **details):
    """Add a person to an organization, creating their sign-in if they don't have one.

    With a password (test users only) they can sign in at once, and no email is sent.
    """
    email = User.objects.normalize_email(email)
    user = User.objects.filter(email=email).first()
    if password:
        _check_new_password(user, email, full_name, password)
    if user is None:
        user = User.objects.create_user(email, full_name, password or None)
    elif not user.is_active:
        raise Conflict("This sign-in has been disabled. Ask the platform operator.")
    if Membership.objects.filter(organization=organization, user=user).exists():
        raise Conflict("This person is already on the list. Edit them instead.")
    membership = Membership.objects.create(organization=organization, user=user, **details)
    how = " with a password" if password else ""
    record(
        request, "user.added", f"Added {user}{how}", target=user, organization=organization, **_actor(request),
        changes=diff({}, membership, AUDITED_MEMBER_FIELDS),
    )
    if membership.is_active and not password:
        send_invitation(membership)
    return membership


@transaction.atomic
def create_organization(request, name, admin_email, admin_name, admin_password="", starter_lists=True):
    """A new organization, with its first administrator, who starts with every role."""
    organization = Organization.objects.create(name=name)
    if starter_lists:
        Department.objects.bulk_create(
            Department(organization=organization, name=n) for n in STARTER_DEPARTMENTS
        )
        Category.objects.bulk_create(
            Category(organization=organization, name=n) for n in STARTER_CATEGORIES
        )
        add_default_controls(organization)
    record(
        request, "organization.created", f"Created the organization {organization}",
        target=organization, organization=organization, **_actor(request),
    )
    add_member(
        request, organization, admin_email, admin_name, admin_password,
        is_admin=True, is_manager=True, is_cio=True,
    )
    return organization
