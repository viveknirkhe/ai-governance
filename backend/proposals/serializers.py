import re

from rest_framework import serializers

from accounts.fields import OrganizationRelatedField, UniqueNameInOrganization, organization_of
from accounts.models import Department, User
from airegister.repo import local_path_problem
from airegister.services import repositories_changed, repositories_removed

from .models import (
    AIModel, AIVendor, Application, Benefit, Category, Comment, DataSource, Decision, Deployment, Milestone,
    Proposal, Repository, Review, TeamMember,
)
from .rules import NEXT_STAGE, abilities, comment_abilities, model_problem, outstanding_reviewers, role_of, suitable_models


class CategorySerializer(UniqueNameInOrganization, serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "is_active"]


REPO_URL = re.compile(r"(https://|ssh://)\S+|git@[\w.-]+:\S+")


def repo_url_field():
    """Where the code is kept: an https or ssh address, or git@host:path."""
    return serializers.CharField(max_length=500, allow_blank=True, required=False, validators=[check_repo_url])


def check_repo_url(value):
    if value and not REPO_URL.fullmatch(value.strip()):
        raise serializers.ValidationError(
            "Enter the repository's address, for example https://github.com/company/app or git@github.com:company/app.git."
        )


def deployment_url_field():
    return serializers.URLField(max_length=500, allow_blank=True, required=False)


MAX_ADDRESSES = 30


class RepositorySerializer(serializers.Serializer):
    id = serializers.IntegerField(required=False)
    url = repo_url_field()
    local_path = serializers.CharField(max_length=500, allow_blank=True, required=False)


class DeploymentSerializer(serializers.Serializer):
    id = serializers.IntegerField(required=False)
    environment = serializers.ChoiceField(choices=Deployment.Environment.choices)
    url = serializers.URLField(max_length=500)


class ApplicationSerializer(UniqueNameInOrganization, serializers.ModelSerializer):
    """Repositories and deployments are given as whole lists: an entry left out is removed."""

    created_by_name = serializers.CharField(source="created_by.full_name", default=None, read_only=True)
    repositories = RepositorySerializer(many=True, required=False)
    deployments = DeploymentSerializer(many=True, required=False)
    proposal_count = serializers.SerializerMethodField()
    in_progress_count = serializers.SerializerMethodField()
    approved_count = serializers.SerializerMethodField()
    approved_cost = serializers.SerializerMethodField()

    class Meta:
        model = Application
        fields = [
            "id", "name", "kind", "description", "repositories", "deployments", "is_verified", "is_active",
            "created_by_name",
            "proposal_count", "in_progress_count", "approved_count", "approved_cost",
        ]

    def _existing(self, items, related):
        """The application's rows by id, after checking that the request names only those."""
        if len(items) > MAX_ADDRESSES:
            raise serializers.ValidationError(f"Give at most {MAX_ADDRESSES}.")
        rows = {r.pk: r for r in getattr(self.instance, related).all()} if self.instance else {}
        ids = [i["id"] for i in items if "id" in i]
        if len(ids) != len(set(ids)) or not set(ids) <= set(rows):
            raise serializers.ValidationError("The list has changed. Reload and try again.")
        return rows

    def validate_repositories(self, items):
        rows = self._existing(items, "repositories")
        membership = self.context["request"].user.membership
        seen = set()
        for item in items:
            old = rows.get(item.get("id"))
            url = item["url"] = item.get("url", old.url if old else "").strip()
            path = item["local_path"] = item.get("local_path", old.local_path if old else "").strip()
            if not url and not path:
                raise serializers.ValidationError("Give each repository an address or a local clone.")
            if (url, path) in seen:
                raise serializers.ValidationError(f"{url or path} is listed twice.")
            seen.add((url, path))
            if path and path != (old.local_path if old else ""):
                if not membership.is_manager:
                    raise serializers.ValidationError("Only a manager can set a local clone.")
                problem = local_path_problem(path, membership.organization_id)
                if problem:
                    raise serializers.ValidationError(problem)
        return items

    def validate_deployments(self, items):
        self._existing(items, "deployments")
        seen = {(i["environment"], i["url"]) for i in items}
        if len(seen) != len(items):
            raise serializers.ValidationError("An address is listed twice.")
        return items

    def _save_list(self, application, related, model, items, fields):
        """Make the application's rows match the list. Returns (ids removed, rows whose values changed)."""
        rows = {r.pk: r for r in model.objects.filter(application=application)}
        changed = []
        for item in items:
            row = rows.pop(item.get("id"), None)
            if row is None:
                model.objects.create(application=application, **{f: item[f] for f in fields})
            elif any(getattr(row, f) != item[f] for f in fields):
                for field in fields:
                    setattr(row, field, item[field])
                row.save()
                changed.append(row.pk)
        return list(rows), changed

    def _save_addresses(self, application, repositories, deployments):
        if repositories is not None:
            removed, changed = self._save_list(
                application, "repositories", Repository, repositories, ["url", "local_path"]
            )
            repositories_removed(removed)
            Repository.objects.filter(pk__in=removed).delete()
            repositories_changed(changed)
        if deployments is not None:
            removed, _ = self._save_list(
                application, "deployments", Deployment, deployments, ["environment", "url"]
            )
            Deployment.objects.filter(pk__in=removed).delete()

    def create(self, validated_data):
        repositories = validated_data.pop("repositories", None)
        deployments = validated_data.pop("deployments", None)
        application = super().create(validated_data)
        self._save_addresses(application, repositories, deployments)
        return application

    def update(self, instance, validated_data):
        repositories = validated_data.pop("repositories", None)
        deployments = validated_data.pop("deployments", None)
        application = super().update(instance, validated_data)
        self._save_addresses(application, repositories, deployments)
        return application

    def _total(self, application, name):
        return getattr(application, name, None) or 0  # none for an application just added

    def get_proposal_count(self, application) -> int:
        return self._total(application, "proposal_count")

    def get_in_progress_count(self, application) -> int:
        return self._total(application, "in_progress_count")

    def get_approved_count(self, application) -> int:
        return self._total(application, "approved_count")

    def get_approved_cost(self, application):
        return self._total(application, "approved_cost")


class AIVendorSerializer(UniqueNameInOrganization, serializers.ModelSerializer):
    class Meta:
        model = AIVendor
        fields = ["id", "name", "is_active"]


class AIModelSerializer(serializers.ModelSerializer):
    vendor = OrganizationRelatedField(queryset=AIVendor.objects.all())
    vendor_name = serializers.CharField(source="vendor.name", read_only=True)

    class Meta:
        model = AIModel
        fields = ["id", "vendor", "vendor_name", "name", "description", "is_active", *AIModel.CONTENT_RISKS]

    def validate(self, attrs):
        vendor = attrs.get("vendor", getattr(self.instance, "vendor", None))
        name = attrs.get("name", getattr(self.instance, "name", None))
        clash = AIModel.objects.filter(vendor=vendor, name=name).exclude(pk=getattr(self.instance, "pk", None))
        if clash.exists():
            raise serializers.ValidationError({"name": ["This vendor already has a model with this name."]})
        return attrs


class DataSourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = DataSource
        fields = ["id", "kind", "name", "location", "purpose", "data_sensitivity", "approved", "decision_note"]
        read_only_fields = ["approved", "decision_note"]


SECRET_HINT = re.compile(r"(password|pwd|secret|token|apikey|api_key|accountkey|sig)\s*=", re.IGNORECASE)


class BenefitSerializer(serializers.ModelSerializer):
    class Meta:
        model = Benefit
        fields = ["kind", "description", "annual_value"]


class TeamMemberSerializer(serializers.ModelSerializer):
    user = OrganizationRelatedField(
        queryset=User.objects.filter(is_active=True, memberships__is_active=True),
        lookup="memberships__organization",
    )
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    is_active = serializers.SerializerMethodField()

    class Meta:
        model = TeamMember
        fields = ["user", "role", "full_name", "email", "is_active"]

    def get_is_active(self, member) -> bool:
        """Still able to use the organization, so able to do their part."""
        if "member_ids" not in self.context:
            members = User.objects.members(organization_of(self).pk)
            self.context["member_ids"] = set(members.values_list("pk", flat=True))
        return member.user_id in self.context["member_ids"]


class ReviewSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.full_name", read_only=True)

    class Meta:
        model = Review
        fields = ["id", "version", "user", "user_name", "role", "recommendation", "comment", "updated_at"]
        read_only_fields = ["user", "role"]


class DecisionSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.full_name", read_only=True)

    class Meta:
        model = Decision
        fields = ["id", "version", "user", "user_name", "outcome", "comment", "created_at"]
        read_only_fields = ["user"]


class MilestoneSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.full_name", read_only=True)

    class Meta:
        model = Milestone
        fields = ["id", "stage", "user", "user_name", "reference", "note", "created_at"]


class CommentSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.full_name", read_only=True)

    class Meta:
        model = Comment
        fields = [
            "id", "user", "user_name", "body", "review", "decision", "parent", "section", "status", "version",
            "action", "created_at",
        ]
        read_only_fields = ["user"]


class ProposalListSerializer(serializers.ModelSerializer):
    application_name = serializers.CharField(source="application.name", default=None, read_only=True)
    department_name = serializers.CharField(source="department.name", default=None, read_only=True)
    category_name = serializers.CharField(source="category.name", default=None, read_only=True)
    proposer_name = serializers.CharField(source="proposer.full_name", read_only=True)
    open_comments = serializers.IntegerField(read_only=True, default=None)

    class Meta:
        model = Proposal
        fields = [
            "id", "reference", "title", "status", "audience", "application", "application_name", "department_name",
            "category_name", "proposer_name", "risk_level", "first_year_cost", "open_comments", "updated_at",
            "submitted_at",
        ]


LONG_TEXT = {"max_length": 10000}


class ProposalSerializer(serializers.ModelSerializer):
    """Reads and writes a whole proposal. Saving is done by proposals.services."""

    application = OrganizationRelatedField(
        queryset=Application.objects.all(), allow_null=True, required=False
    )
    department = OrganizationRelatedField(
        queryset=Department.objects.all(), allow_null=True, required=False
    )
    category = OrganizationRelatedField(
        queryset=Category.objects.all(), allow_null=True, required=False
    )
    benefits = BenefitSerializer(many=True, required=False, max_length=30)
    data_sources = DataSourceSerializer(many=True, required=False, max_length=50)
    ai_model = OrganizationRelatedField(
        queryset=AIModel.objects.select_related("vendor"), lookup="vendor__organization",
        allow_null=True, required=False,
    )
    ai_model_name = serializers.CharField(source="ai_model.__str__", default=None, read_only=True)
    team = TeamMemberSerializer(many=True, required=False, max_length=50)
    revision = serializers.IntegerField(required=False)

    application_name = serializers.CharField(source="application.name", default=None, read_only=True)
    application_verified = serializers.BooleanField(
        source="application.is_verified", default=None, read_only=True
    )
    department_name = serializers.CharField(source="department.name", default=None, read_only=True)
    category_name = serializers.CharField(source="category.name", default=None, read_only=True)
    proposer_name = serializers.CharField(source="proposer.full_name", read_only=True)
    annual_ai_cost = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    annual_benefit = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    payback_months = serializers.FloatField(read_only=True)
    reviews = ReviewSerializer(many=True, read_only=True)
    decisions = DecisionSerializer(many=True, read_only=True)
    comments = serializers.SerializerMethodField()
    milestones = MilestoneSerializer(many=True, read_only=True)
    next_stage = serializers.SerializerMethodField()
    application_repos = serializers.SerializerMethodField()
    application_test_urls = serializers.SerializerMethodField()
    application_deployment_urls = serializers.SerializerMethodField()
    model_problem = serializers.SerializerMethodField()
    suitable_models = serializers.SerializerMethodField()
    my_role = serializers.SerializerMethodField()
    waiting_for = serializers.SerializerMethodField()
    can = serializers.SerializerMethodField()

    class Meta:
        model = Proposal
        fields = [
            "id", "reference", "title", "application", "application_name", "application_verified",
            "application_repos", "application_test_urls", "application_deployment_urls",
            "department", "department_name", "category", "category_name", "audience", "use_case",
            "ai_approach", "benefits", "implementation_weeks", "upfront_cost", "ai_cost", "ai_cost_period",
            "annual_ai_cost", "first_year_cost", "annual_benefit", "payback_months", "risk_level",
            "data_sensitivity", "uses_personal_data", "uses_pii", "uses_financial_data", "uses_phi",
            "hate_sensitivity", "sexual_sensitivity", "self_harm_sensitivity", "violence_sensitivity",
            "ai_model", "ai_model_name", "any_ai_model",
            "no_data_sources", "data_sources", "security_risks", "mitigations",
            "human_oversight", "people_affected", "external_disclosure", "external_failure_impact",
            "status", "proposer", "proposer_name", "version", "revision", "team", "team_confirmed_at",
            "reviews", "decisions", "comments", "milestones", "next_stage", "model_problem", "suitable_models", "my_role", "waiting_for", "can", "submitted_at",
            "decided_at", "created_at", "updated_at",
        ]
        read_only_fields = [
            "status", "proposer", "version", "first_year_cost", "team_confirmed_at", "submitted_at",
            "decided_at",
        ]
        extra_kwargs = {
            name: LONG_TEXT
            for name in [
                "use_case", "ai_approach", "security_risks", "mitigations", "human_oversight",
                "people_affected", "external_disclosure", "external_failure_impact",
            ]
        }

    def validate(self, attrs):
        """Every proposal is made for an application. Only drafts from before this rule may lack one."""
        current = self.instance.application if self.instance else None
        if attrs.get("application", current) is None and (current or self.instance is None):
            raise serializers.ValidationError({"application": ["Choose the application this use case is for."]})
        return attrs

    def _must_be_current(self, value, field):
        """Retired entries can stay on a proposal but cannot be newly chosen."""
        unchanged = self.instance is not None and getattr(self.instance, f"{field}_id") == getattr(
            value, "pk", None
        )
        if value is not None and not value.is_active and not unchanged:
            raise serializers.ValidationError("This entry is no longer available. Choose another.")
        return value

    def validate_application(self, value):
        return self._must_be_current(value, "application")

    def validate_department(self, value):
        return self._must_be_current(value, "department")

    def validate_category(self, value):
        return self._must_be_current(value, "category")

    # A PATCH makes every field optional, including those inside these lists, so check them here.
    def validate_ai_model(self, value):
        unchanged = self.instance is not None and self.instance.ai_model_id == getattr(value, "pk", None)
        if value is not None and not value.available and not unchanged:
            raise serializers.ValidationError("This model is no longer approved. Choose another.")
        return value

    def validate_data_sources(self, value):
        required = ["kind", "name", "location", "purpose", "data_sensitivity"]
        if any(not str(s.get(field, "")).strip() for s in value for field in required):
            raise serializers.ValidationError(
                "Every data source needs a type, name, location, purpose and sensitivity."
            )
        for source in value:
            location = source["location"].strip()
            if source["kind"] in DataSource.WEB_KINDS and not re.match(r"https?://\S+$", location):
                raise serializers.ValidationError(f"Enter the full web address for {source['name']}, starting https://")
            if SECRET_HINT.search(location):
                raise serializers.ValidationError(
                    f"Remove the password or key from the location of {source['name']}. Never enter credentials here."
                )
            source["location"] = location
        return value

    def validate_benefits(self, value):
        if any("kind" not in b or not b.get("description") for b in value):
            raise serializers.ValidationError("Every benefit needs a type and a description.")
        return value

    def validate_team(self, value):
        if any("user" not in m or "role" not in m for m in value):
            raise serializers.ValidationError("Every team member needs a person and a role.")
        return value

    def get_model_problem(self, proposal):
        closed = {Proposal.Status.REJECTED, Proposal.Status.WITHDRAWN}
        return None if proposal.status in closed else model_problem(proposal)

    def get_suitable_models(self, proposal):
        """What "any approved model" means for this proposal today."""
        return [str(m) for m in suitable_models(proposal)] if proposal.any_ai_model else []

    def get_my_role(self, proposal):
        return role_of(proposal, self.context["request"].user)

    def get_waiting_for(self, proposal):
        if proposal.status != Proposal.Status.IN_REVIEW:
            return []
        return [user.full_name for user in outstanding_reviewers(proposal)]

    def get_can(self, proposal):
        return abilities(proposal, self.context["request"].user)

    def get_application_repos(self, proposal) -> list:
        application = proposal.application
        return [str(r) for r in application.repositories.all()] if application else []

    def _urls(self, proposal, environment):
        application = proposal.application
        return [d.url for d in application.deployments.all() if d.environment == environment] if application else []

    def get_application_test_urls(self, proposal) -> list:
        return self._urls(proposal, "test")

    def get_application_deployment_urls(self, proposal) -> list:
        return self._urls(proposal, "production")

    def get_next_stage(self, proposal):
        return NEXT_STAGE.get(proposal.status)

    def get_comments(self, proposal):
        """Each comment says what the reader may do with it."""
        user = self.context["request"].user
        comments = proposal.comments.all()
        data = CommentSerializer(comments, many=True).data
        for comment, row in zip(comments, data):
            row["can"] = comment_abilities(proposal, comment, user)
        return data


class TeamInputSerializer(serializers.Serializer):
    team = TeamMemberSerializer(many=True, max_length=50)
    confirm = serializers.BooleanField(default=False)


class ReviewInputSerializer(serializers.Serializer):
    version = serializers.IntegerField()
    recommendation = serializers.ChoiceField(choices=Review.Recommendation.choices)
    comment = serializers.CharField(max_length=5000, allow_blank=True, default="")


class DataSourceDecisionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    approved = serializers.BooleanField()
    note = serializers.CharField(max_length=2000, allow_blank=True, default="")


class DecisionInputSerializer(serializers.Serializer):
    version = serializers.IntegerField()
    outcome = serializers.ChoiceField(choices=Decision.Outcome.choices)
    comment = serializers.CharField(max_length=5000, allow_blank=True, default="")
    data_sources = DataSourceDecisionSerializer(many=True, required=False, max_length=50)


class ReplyToSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["review", "decision", "comment"])
    id = serializers.IntegerField()


class CommentInputSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=5000)
    reply_to = ReplyToSerializer(required=False, allow_null=True)
    section = serializers.ChoiceField(choices=Comment.Section.choices, default=Comment.Section.GENERAL)


class CommentStatusInputSerializer(serializers.Serializer):
    comment = serializers.IntegerField()
    action = serializers.ChoiceField(choices=Comment.Action.choices)
    note = serializers.CharField(max_length=5000, allow_blank=True, default="")


class AdvanceInputSerializer(serializers.Serializer):
    stage = serializers.ChoiceField(choices=list(NEXT_STAGE.values()))
    reference = serializers.CharField(max_length=300, allow_blank=True, default="")
    note = serializers.CharField(max_length=2000, allow_blank=True, default="")
    # Saved on the application if it has none yet.
    source_repo_url = repo_url_field()
    test_deployment_url = deployment_url_field()
    deployment_url = deployment_url_field()
