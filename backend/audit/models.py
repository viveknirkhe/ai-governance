from django.conf import settings
from django.db import models


class AppendOnlyError(RuntimeError):
    def __init__(self):
        super().__init__("The audit log can only be added to.")


class AppendOnlyQuerySet(models.QuerySet):
    def _refuse(self, *args, **kwargs):
        raise AppendOnlyError

    update = delete = bulk_update = _refuse


class AuditEvent(models.Model):
    """Who did what, and when. The application never changes or removes rows."""

    # Empty for sign-ins and passwords, which belong to the person and not to one organization.
    organization = models.ForeignKey(
        "accounts.Organization", null=True, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    actor_label = models.CharField(max_length=350)  # name and email at the time
    action = models.CharField(max_length=60, db_index=True)
    summary = models.CharField(max_length=500)
    target_type = models.CharField(max_length=60, blank=True)
    target_id = models.CharField(max_length=40, blank=True)
    proposal = models.ForeignKey(
        "proposals.Proposal", null=True, on_delete=models.PROTECT, related_name="audit_events"
    )
    changes = models.JSONField(default=dict)  # {field: {"from": ..., "to": ...}}
    ip_address = models.GenericIPAddressField(null=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        ordering = ["-id"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise AppendOnlyError
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError
