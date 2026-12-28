import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .models import OutgoingEmail

log = logging.getLogger(__name__)


def queue_email(user, subject, body, sensitive=False):
    if not user.is_active:
        return None
    subject = " ".join(subject.split())[:250]  # a header must be a single line
    return OutgoingEmail.objects.create(
        recipient=user, to_address=user.email, subject=subject, body=body, sensitive=sensitive
    )


def send_next():
    """Send one due email. Returns False when there is nothing to send."""
    with transaction.atomic():
        email = (
            OutgoingEmail.objects.select_for_update(skip_locked=True)
            .filter(status=OutgoingEmail.Status.PENDING, next_attempt_at__lte=timezone.now())
            .first()
        )
        if email is None:
            return False
        email.attempts += 1
        try:
            send_mail(email.subject, email.body, settings.DEFAULT_FROM_EMAIL, [email.to_address])
        except Exception as exc:  # whatever went wrong, record it and retry later
            log.warning("Email %s failed (attempt %s): %s", email.pk, email.attempts, exc)
            email.last_error = str(exc)[:500]
            email.next_attempt_at = timezone.now() + timedelta(seconds=30 * 2 ** (email.attempts - 1))
            if email.attempts >= settings.EMAIL_MAX_ATTEMPTS:
                email.status = OutgoingEmail.Status.FAILED
        else:
            email.status = OutgoingEmail.Status.SENT
            email.sent_at = timezone.now()
            email.last_error = ""
        if email.sensitive and email.status != OutgoingEmail.Status.PENDING:
            email.body = "(removed)"
        email.save()
        return True
