import re
from decimal import Decimal

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Exists, OuterRef, Q

USER = settings.AUTH_USER_MODEL
ORGANIZATION = "accounts.Organization"


class Category(models.Model):
    organization = models.ForeignKey(ORGANIZATION, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "name"], name="one_category_name_per_org")
        ]

    def __str__(self):
        return self.name


class Application(models.Model):
    """An existing application, system or service that could be augmented with AI."""

    class Kind(models.TextChoices):
        APPLICATION = "application", "Application"
        SYSTEM = "system", "System"
        SERVICE = "service", "Service"

    organization = models.ForeignKey(ORGANIZATION, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=180)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.APPLICATION)
    description = models.TextField(blank=True, max_length=2000)
    is_verified = models.BooleanField(default=False)  # a manager has checked the entry
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(USER, null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "name"], name="one_application_name_per_org")
        ]

    def __str__(self):
        return self.name


class Repository(models.Model):
    """Where some of an application's code is kept. Compliance tools and the AI register read it."""

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="repositories")
    url = models.CharField(max_length=500, blank=True)
    # A clone on the server, used when the address is not given or can't be reached.
    local_path = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.url or self.local_path

    @property
    def name(self):
        """The last part of the address or folder, which is usually what people call it."""
        parts = re.split(r"[/\\:]", str(self).rstrip("/\\"))
        return parts[-1].removesuffix(".git") or str(self)


class Deployment(models.Model):
    """An address where an application runs. Compliance tools check and monitor these."""

    class Environment(models.TextChoices):
        DEVELOPMENT = "development", "Development"
        TEST = "test", "Test"
        PRODUCTION = "production", "Production"

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="deployments")
    environment = models.CharField(max_length=12, choices=Environment.choices)
    url = models.URLField(max_length=500)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.get_environment_display()}: {self.url}"


class AIVendor(models.Model):
    """A company the CIO team has approved to supply AI."""

    organization = models.ForeignKey(ORGANIZATION, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "name"], name="one_vendor_name_per_org")
        ]

    def __str__(self):
        return self.name


class ContentLevels(models.Model):
    """A level for each kind of harmful content.

    On a proposal these are the levels it needs. On a model they are the highest levels
    it has passed internal testing for, and empty means it hasn't been tested.
    """

    class ContentLevel(models.TextChoices):
        """How strictly harmful content is blocked. Same scale as Microsoft Foundry guardrails."""

        OFF = "off", "Off"  # blocks nothing
        LOW = "low", "Low"  # blocks high-severity content only
        MEDIUM = "medium", "Medium"  # blocks medium and high severity
        HIGH = "high", "High"  # blocks low, medium and high severity

    CONTENT_RISKS = {
        "hate_sensitivity": "hate",
        "sexual_sensitivity": "sexual content",
        "self_harm_sensitivity": "self-harm",
        "violence_sensitivity": "violence",
    }

    hate_sensitivity = models.CharField(max_length=10, choices=ContentLevel.choices, blank=True)
    sexual_sensitivity = models.CharField(max_length=10, choices=ContentLevel.choices, blank=True)
    self_harm_sensitivity = models.CharField(max_length=10, choices=ContentLevel.choices, blank=True)
    violence_sensitivity = models.CharField(max_length=10, choices=ContentLevel.choices, blank=True)

    class Meta:
        abstract = True


class AIModel(ContentLevels):
    """A model the CIO team has approved. Retired models stay on the proposals that chose them."""

    vendor = models.ForeignKey(AIVendor, on_delete=models.PROTECT, related_name="models")
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=500, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["vendor__name", "name"]
        constraints = [models.UniqueConstraint(fields=["vendor", "name"], name="one_model_name_per_vendor")]

    def __str__(self):
        return f"{self.vendor.name} {self.name}"

    @property
    def organization(self):
        return self.vendor.organization

    @property
    def available(self):
        return self.is_active and self.vendor.is_active

    def shortfalls(self, proposal):
        """The risks this model isn't approved for at the level the proposal needs."""
        levels = self.ContentLevel.values  # least to most strict
        return [
            name
            for field, name in self.CONTENT_RISKS.items()
            if not getattr(self, field)
            or levels.index(getattr(self, field)) < levels.index(getattr(proposal, field) or "off")
        ]


class Proposal(ContentLevels):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Awaiting team confirmation"
        IN_REVIEW = "in_review", "In review"
        CHANGES_REQUESTED = "changes_requested", "Changes requested"
        APPROVED = "approved", "Approved"
        # After approval, the use case is built and deployed. Compliance tools check it at each stage.
        DEVELOPMENT_COMPLETE = "development_complete", "Development complete"
        TEST_DEPLOYED = "test_deployed", "Test deployment complete"
        PRODUCTION_DEPLOYED = "production_deployed", "Production deployment complete"
        REJECTED = "rejected", "Rejected"
        WITHDRAWN = "withdrawn", "Withdrawn"

    class Audience(models.TextChoices):
        INTERNAL = "internal", "Internal"
        EXTERNAL = "external", "External"

    class CostPeriod(models.TextChoices):
        DAILY = "daily", "Per day"
        WEEKLY = "weekly", "Per week"
        MONTHLY = "monthly", "Per month"

    class DataSensitivity(models.TextChoices):
        PUBLIC = "public", "Public"
        INTERNAL = "internal", "Internal"
        CONFIDENTIAL = "confidential", "Confidential"
        RESTRICTED = "restricted", "Restricted"

    class RiskLevel(models.IntegerChoices):
        LOW = 1, "Low"
        MEDIUM = 2, "Medium"
        HIGH = 3, "High"

    PERIODS_PER_YEAR = {"daily": 365, "weekly": 52, "monthly": 12}

    organization = models.ForeignKey(ORGANIZATION, on_delete=models.PROTECT, related_name="+")

    # What is proposed. Most fields may be empty while the proposal is a draft.
    title = models.CharField(max_length=200)
    application = models.ForeignKey(Application, null=True, on_delete=models.PROTECT)
    department = models.ForeignKey("accounts.Department", null=True, on_delete=models.PROTECT)
    category = models.ForeignKey(Category, null=True, on_delete=models.PROTECT)
    audience = models.CharField(max_length=10, choices=Audience.choices, default=Audience.INTERNAL)
    use_case = models.TextField(blank=True)
    ai_approach = models.TextField(blank=True)

    # Budget, in US dollars
    implementation_weeks = models.PositiveIntegerField(
        null=True, validators=[MinValueValidator(1), MaxValueValidator(520)]
    )
    upfront_cost = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, validators=[MinValueValidator(0)]
    )
    ai_cost = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, validators=[MinValueValidator(0)]
    )
    ai_cost_period = models.CharField(
        max_length=10, choices=CostPeriod.choices, default=CostPeriod.MONTHLY
    )
    first_year_cost = models.DecimalField(max_digits=15, decimal_places=2, null=True, editable=False)

    # Risk and security
    risk_level = models.PositiveSmallIntegerField(choices=RiskLevel.choices, null=True)
    data_sensitivity = models.CharField(max_length=15, choices=DataSensitivity.choices, blank=True)
    # Declarations by the proposer. None means not answered yet.
    uses_personal_data = models.BooleanField(null=True)
    uses_pii = models.BooleanField(null=True)
    uses_financial_data = models.BooleanField(null=True)
    uses_phi = models.BooleanField(null=True)
    ai_model = models.ForeignKey(AIModel, null=True, on_delete=models.PROTECT)
    any_ai_model = models.BooleanField(default=False)  # any approved vendor or model will do
    no_data_sources = models.BooleanField(default=False)  # the proposer says no data is used
    security_risks = models.TextField(blank=True)
    mitigations = models.TextField(blank=True)
    human_oversight = models.TextField(blank=True)
    people_affected = models.TextField(blank=True)
    external_disclosure = models.TextField(blank=True)  # external only
    external_failure_impact = models.TextField(blank=True)  # external only

    # Workflow
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True)
    proposer = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="proposals")
    version = models.PositiveIntegerField(default=0)  # what reviewers review; 0 until submitted
    revision = models.PositiveIntegerField(default=0)  # changes on every save; stops lost edits
    team_confirmed_at = models.DateTimeField(null=True)
    submitted_at = models.DateTimeField(null=True)
    decided_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.reference} {self.title}"

    @property
    def reference(self):
        return f"AI-{self.pk:04d}"

    @property
    def annual_ai_cost(self):
        if self.ai_cost is None:
            return None
        return self.ai_cost * self.PERIODS_PER_YEAR[self.ai_cost_period]

    @property
    def annual_benefit(self):
        return sum((b.annual_value or Decimal(0) for b in self.benefits.all()), Decimal(0))

    @property
    def payback_months(self):
        """Months until savings cover the upfront cost, or None if they never do."""
        if self.upfront_cost is None or self.annual_ai_cost is None:
            return None
        net = self.annual_benefit - self.annual_ai_cost
        if net <= 0:
            return None
        return round(self.upfront_cost / (net / 12), 1)

    def save(self, *args, **kwargs):
        if self.upfront_cost is None or self.annual_ai_cost is None:
            self.first_year_cost = None
        else:
            self.first_year_cost = self.upfront_cost + self.annual_ai_cost
        self.revision += 1
        super().save(*args, **kwargs)

    @staticmethod
    def visible_to(user):
        """Within the organization of the request: the proposer, the confirmed RACI team,
        administrators and managers. Drafts are the proposer's alone."""
        membership = user.membership
        on_team = TeamMember.objects.filter(proposal=OuterRef("pk"), user=user)
        visible = Q(proposer=user) | (Q(team_confirmed_at__isnull=False) & Exists(on_team))
        if membership.is_admin or membership.is_manager:
            visible |= Q(submitted_at__isnull=False)
        return Q(organization=membership.organization_id) & visible


class Benefit(models.Model):
    class Kind(models.TextChoices):
        EFFICIENCY = "efficiency", "Efficiency gain"
        COST = "cost", "Cost reduction"
        QUALITY = "quality", "Quality improvement"
        TIME = "time", "Time saved"
        REVENUE = "revenue", "Revenue growth"
        OTHER = "other", "Other"

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="benefits")
    kind = models.CharField(max_length=15, choices=Kind.choices)
    description = models.TextField(max_length=2000)
    annual_value = models.DecimalField(  # optional: many benefits have no dollar value
        max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)]
    )

    class Meta:
        ordering = ["id"]


class DataSource(models.Model):
    """Data the AI would use. Each one is approved or excluded when the proposal is approved."""

    class Kind(models.TextChoices):
        SHAREPOINT_SITE = "sharepoint_site", "SharePoint site"
        SHAREPOINT_FOLDER = "sharepoint_folder", "SharePoint folder"
        DATABASE = "database", "Database"
        EXTERNAL_URL = "external_url", "External URL"
        OTHER = "other", "Other"

    WEB_KINDS = {Kind.SHAREPOINT_SITE, Kind.SHAREPOINT_FOLDER, Kind.EXTERNAL_URL}

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="data_sources")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    name = models.CharField(max_length=200)
    # A URL, or for a database its server, database and tables. Never credentials.
    location = models.CharField(max_length=1000)
    purpose = models.TextField(max_length=2000)
    data_sensitivity = models.CharField(max_length=15, choices=Proposal.DataSensitivity.choices)
    approved = models.BooleanField(null=True)  # set by the Accountable person when approving
    decision_note = models.TextField(blank=True, max_length=2000)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.name} ({self.location})"


class TeamMember(models.Model):
    class Role(models.TextChoices):
        RESPONSIBLE = "R", "Responsible"
        ACCOUNTABLE = "A", "Accountable"
        CONSULTED = "C", "Consulted"
        INFORMED = "I", "Informed"

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="team")
    user = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="raci_roles")
    role = models.CharField(max_length=1, choices=Role.choices)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["proposal", "user"], name="one_role_per_person")]


class ProposalVersion(models.Model):
    """The exact content that was reviewed, kept as a record."""

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveIntegerField()
    content = models.JSONField(encoder=DjangoJSONEncoder)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["proposal", "version"], name="one_row_per_version")]


class Review(models.Model):
    class Recommendation(models.TextChoices):
        SUPPORT = "support", "Supports"
        CONCERNS = "concerns", "Has concerns"

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="reviews")
    version = models.PositiveIntegerField()
    user = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    role = models.CharField(max_length=1, choices=TeamMember.Role.choices)
    recommendation = models.CharField(max_length=10, choices=Recommendation.choices)
    comment = models.TextField(blank=True, max_length=5000)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-version", "id"]
        constraints = [
            models.UniqueConstraint(fields=["proposal", "version", "user"], name="one_review_per_version")
        ]


class Decision(models.Model):
    class Outcome(models.TextChoices):
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CHANGES_REQUESTED = "changes_requested", "Requested changes"

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="decisions")
    version = models.PositiveIntegerField()
    user = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    outcome = models.CharField(max_length=20, choices=Outcome.choices)
    comment = models.TextField(blank=True, max_length=5000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]


class Comment(models.Model):
    """A comment on the proposal, which stays open until it is resolved or rejected, or a reply."""

    class Section(models.TextChoices):
        GENERAL = "general", "The proposal as a whole"
        PURPOSE = "purpose", "What is being augmented"
        DATA_SOURCES = "data_sources", "Data sources"
        BENEFITS = "benefits", "Benefits"
        BUDGET = "budget", "Budget"
        RISK = "risk", "Risk and security"
        TEAM = "team", "RACI team"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        RESOLVED = "resolved", "Resolved"
        REJECTED = "rejected", "Rejected"

    class Action(models.TextChoices):
        """A reply that also changed the comment's status."""

        RESOLVED = "resolved", "resolved"
        REJECTED = "rejected", "rejected"
        REOPENED = "reopened", "reopened"

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="comments")
    user = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    body = models.TextField(max_length=5000, blank=True)
    # At most one of these is set, when the comment replies to something.
    review = models.ForeignKey(Review, null=True, on_delete=models.CASCADE, related_name="replies")
    decision = models.ForeignKey(Decision, null=True, on_delete=models.CASCADE, related_name="replies")
    parent = models.ForeignKey("self", null=True, on_delete=models.CASCADE, related_name="replies")
    # Set on comments that start a thread. Blank on replies.
    section = models.CharField(max_length=20, choices=Section.choices, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, blank=True)
    version = models.PositiveIntegerField(null=True)  # the proposal's version when it was written
    # Set on replies that resolved, rejected or reopened their comment.
    action = models.CharField(max_length=10, choices=Action.choices, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    @property
    def is_reply(self):
        return bool(self.review_id or self.decision_id or self.parent_id)


class Milestone(models.Model):
    """A stage reached after approval, such as development complete."""

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="milestones")
    stage = models.CharField(max_length=20, choices=Proposal.Status.choices)
    user = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    # What the compliance tools should check: a commit, tag, branch, pull request or release.
    reference = models.CharField(max_length=300, blank=True)
    note = models.TextField(blank=True, max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
