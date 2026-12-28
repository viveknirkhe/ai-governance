from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from notifications.services import queue_email

from .models import User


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


def send_invitation(user):
    queue_email(
        user,
        "You have been added to AI Governance",
        f"Hello {user.full_name},\n\n"
        "You can now sign in to AI Governance to propose and review uses of AI.\n\n"
        f"Choose a password to get started:\n{password_link(user)}\n\n"
        "This link works once and expires in 3 days.",
        sensitive=True,
    )


def send_password_reset(user):
    queue_email(
        user,
        "Reset your AI Governance password",
        f"Hello {user.full_name},\n\n"
        f"Use this link to choose a new password:\n{password_link(user)}\n\n"
        "The link works once and expires in 3 days. If you did not ask for this, you can ignore it.",
        sensitive=True,
    )
