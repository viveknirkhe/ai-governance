from django.db import models

ORGANIZATION = "accounts.Organization"


class RepoScan(models.Model):
    """Where scanning one of an application's repositories stands."""

    class Status(models.TextChoices):
        WAITING = "waiting", "Not scanned yet"
        RUNNING = "running", "Scanning"
        OK = "ok", "Scanned"
        FAILED = "failed", "Scan failed"

    organization = models.ForeignKey(ORGANIZATION, on_delete=models.PROTECT, related_name="+")
    application = models.ForeignKey("proposals.Application", on_delete=models.CASCADE, related_name="scans")
    repository = models.OneToOneField("proposals.Repository", on_delete=models.CASCADE, related_name="scan")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.WAITING)
    requested_at = models.DateTimeField(null=True)  # someone pressed "Scan now"
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=1000, blank=True)
    # What the entries in the register came from.
    source = models.CharField(max_length=10, blank=True)  # "remote" or "local"
    commit = models.CharField(max_length=64, blank=True)
    scanned_at = models.DateTimeField(null=True)
    complete = models.BooleanField(default=True)  # False if the agent couldn't look at everything
    notes = models.TextField(blank=True)
    approvals_digest = models.CharField(max_length=64, blank=True)  # the approvals last compared against


class AIUse(models.Model):
    """One use of AI that an application implements, as found in its code."""

    class ModelCheck(models.TextChoices):
        SAME = "same", "The approved model"
        DIFFERENT = "different", "Not the approved model"
        UNKNOWN = "unknown", "Unknown"

    organization = models.ForeignKey(ORGANIZATION, on_delete=models.PROTECT, related_name="+")
    application = models.ForeignKey("proposals.Application", on_delete=models.CASCADE, related_name="ai_uses")
    repository = models.ForeignKey(  # where it was found; empty once that repository is removed
        "proposals.Repository", null=True, on_delete=models.SET_NULL, related_name="ai_uses"
    )
    name = models.CharField(max_length=200)
    purpose = models.TextField()
    vendor = models.CharField(max_length=200, blank=True)
    model = models.CharField(max_length=200, blank=True)
    prompt = models.TextField(blank=True)
    files = models.JSONField(default=list)  # "path:line"
    # The approved use case that covers it. None means it isn't approved.
    proposal = models.ForeignKey(
        "proposals.Proposal", null=True, on_delete=models.SET_NULL, related_name="ai_uses"
    )
    model_check = models.CharField(max_length=10, choices=ModelCheck.choices, default=ModelCheck.UNKNOWN)
    match_reason = models.TextField(blank=True)
    first_seen = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField()
    removed_at = models.DateTimeField(null=True)  # no longer in the code

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.name
