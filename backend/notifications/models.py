from django.conf import settings
from django.db import models
from django.utils import timezone


class OutgoingEmail(models.Model):
    """Email waiting to be sent.

    It is saved in the same transaction as the action that caused it, so no
    email goes out for something that failed, and none is lost if the mail
    server is down. `manage.py send_emails --watch` delivers it.
    """

    class Status(models.TextChoices):
        PENDING = "pending"
        SENT = "sent"
        FAILED = "failed"

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    to_address = models.EmailField()
    subject = models.CharField(max_length=250)
    body = models.TextField()
    sensitive = models.BooleanField(default=False)  # body holds a sign-in link; cleared once sent
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    last_error = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["status", "next_attempt_at"])]
