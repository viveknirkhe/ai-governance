from django.conf import settings
from django.db import models

ORGANIZATION = "accounts.Organization"


class TrustControl(models.Model):
    """One control in an organization's draft trust bar. The CIO edits these, then publishes them.

    Controls are retired, not deleted, so their short names are never reused for something else.

    The CIO's form has only the domain, short name, statement, lowest tier and evidence for now.
    The other fields are kept for when they return.
    """

    class Domain(models.TextChoices):
        """The value is the letter that short names in the domain usually start with."""

        GOVERNANCE = "G", "Governance and ownership"
        DATA = "D", "Data and knowledge"
        QUALITY = "Q", "Quality and grounding"
        SECURITY = "S", "Security"
        COST = "C", "Cost"
        RELEASE = "R", "Release and change"
        OPERATIONS = "O", "Operations and evidence"
        TOOLS = "T", "Tools and MCP"

    class Tier(models.TextChoices):
        """Risk tiers, lowest first."""

        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"

    class Stage(models.TextChoices):
        PLAN = "plan", "Plan"
        BUILD = "build", "Build"
        RELEASE = "release", "Release"
        OPERATE = "operate", "Operate"

    # What a published version keeps of each control.
    CONTENT = [
        "domain", "short_name", "statement", "lowest_tier", "critical_from", "stage", "tested_by", "test_method", "evidence", "mapping",
        "platform_notes",
    ]

    organization = models.ForeignKey(ORGANIZATION, on_delete=models.PROTECT, related_name="+")
    domain = models.CharField(max_length=1, choices=Domain.choices)
    short_name = models.CharField(max_length=10)  # such as G1
    statement = models.CharField(max_length=500)  # what must be true, in one sentence
    # The control applies to this tier and every higher one. Empty until the CIO decides.
    lowest_tier = models.CharField(max_length=10, choices=Tier.choices, blank=True)
    # From this tier up it is critical: not met means "not yet" at the gate. Empty means never.
    critical_from = models.CharField(max_length=10, choices=Tier.choices, blank=True)
    stage = models.CharField(max_length=10, choices=Stage.choices, blank=True)
    tested_by = models.CharField(max_length=100, blank=True)  # the catalogue item, such as A1
    test_method = models.TextField(blank=True, max_length=2000)
    evidence = models.TextField(blank=True, max_length=2000)  # what must exist for a pass
    mapping = models.CharField(max_length=500, blank=True)  # the frameworks it serves
    platform_notes = models.TextField(blank=True, max_length=2000)
    is_active = models.BooleanField(default=True)
    was_published = models.BooleanField(default=False)  # from then on its short name is fixed

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "short_name"], name="one_control_per_short_name")
        ]

    def __str__(self):
        return self.short_name


class TrustBarVersion(models.Model):
    """The bar as it was published. Never changed afterwards."""

    organization = models.ForeignKey(ORGANIZATION, on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField()
    note = models.TextField(max_length=2000)  # what changed, and any exceptions
    controls = models.JSONField()
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    published_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="one_trust_bar_version_per_number")
        ]

    def __str__(self):
        return f"version {self.number}"
