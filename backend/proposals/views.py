import re

import django_filters
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.filters import OrderingFilter
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import CioOrReadOnly, IsMember
from accounts.views import AuditedLookupViewSet
from audit.services import diff, record
from audit.views import AuditEventSerializer

from . import services
from .models import AIModel, AIVendor, Application, Category, Comment, Proposal, Review, TeamMember
from .rules import APPROVED_STAGES, outstanding_reviewers
from .serializers import (
    AdvanceInputSerializer,
    AIModelSerializer,
    AIVendorSerializer,
    ApplicationSerializer,
    CategorySerializer,
    CommentInputSerializer,
    CommentStatusInputSerializer,
    DecisionInputSerializer,
    ProposalListSerializer,
    ProposalSerializer,
    ReviewInputSerializer,
    TeamInputSerializer,
)

S = Proposal.Status
Role = TeamMember.Role


class CategoryViewSet(AuditedLookupViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    label = "category"


class AIVendorViewSet(AuditedLookupViewSet):
    permission_classes = [CioOrReadOnly]
    queryset = AIVendor.objects.all()
    serializer_class = AIVendorSerializer
    label, noun = "ai_vendor", "AI vendor"


class AIModelViewSet(AuditedLookupViewSet):
    permission_classes = [CioOrReadOnly]
    queryset = AIModel.objects.select_related("vendor")
    serializer_class = AIModelSerializer
    label, noun = "ai_model", "AI model"
    audited_fields = ["vendor", "name", "description", "is_active", *AIModel.CONTENT_RISKS]
    organization_lookup = "vendor__organization"


class ApplicationViewSet(mixins.RetrieveModelMixin, AuditedLookupViewSet):
    """Applications, each with totals for the use cases the signed-in person can see."""

    queryset = Application.objects.select_related("created_by").prefetch_related("repositories", "deployments")
    serializer_class = ApplicationSerializer
    label = "application"
    audited_fields = ["name", "kind", "description", "repositories", "deployments", "is_verified", "is_active"]

    def get_permissions(self):
        # Anyone can add a missing application; only managers can change one.
        return [IsMember()] if self.action == "create" else super().get_permissions()

    def get_queryset(self):
        visible = Proposal.objects.filter(
            Proposal.visible_to(self.request.user), application=OuterRef("pk")
        ).order_by().values("application")
        approved = visible.filter(status__in=APPROVED_STAGES)
        in_progress = visible.filter(status__in=[S.SUBMITTED, S.IN_REVIEW, S.CHANGES_REQUESTED])

        def total(proposals, value):
            return Subquery(proposals.annotate(total=value).values("total"))

        return super().get_queryset().annotate(
            proposal_count=total(visible, Count("pk")),
            in_progress_count=total(in_progress, Count("pk")),
            approved_count=total(approved, Count("pk")),
            approved_cost=total(approved, Sum("first_year_cost")),
        )

    def perform_create(self, serializer):
        with transaction.atomic():
            application = serializer.save(
                organization=self.request.user.membership.organization,
                created_by=self.request.user,
                is_verified=self.request.user.membership.is_manager,
                is_active=True,
            )
            record(
                self.request, "application.added", f"Added application {application}", target=application,
                changes=diff({}, self._values(application.pk), self.audited_fields),
            )

    @transaction.atomic
    def perform_update(self, serializer):
        before = self._values(serializer.instance.pk)
        application = serializer.save()
        changes = diff(before, self._values(application.pk), self.audited_fields)
        if changes:
            record(
                self.request, "application.changed", f"Changed application {application}",
                target=application, changes=changes,
            )
        application._prefetched_objects_cache = {}  # show the lists as saved

    def _values(self, pk):
        """For the audit log, with the lists written out."""
        application = Application.objects.get(pk=pk)
        values = {field: getattr(application, field) for field in self.audited_fields}
        values["repositories"] = [" | ".join(filter(None, [r.url, r.local_path])) for r in application.repositories.all()]
        values["deployments"] = [str(d) for d in application.deployments.all()]
        return values


class ProposalFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(method="filter_search")
    involvement = django_filters.ChoiceFilter(
        choices=[("proposer", "I proposed"), ("team", "I'm on the team")], method="filter_involvement"
    )

    # Plain numbers: a choice field would say whether another organization's id exists.
    department = django_filters.NumberFilter(field_name="department_id")
    category = django_filters.NumberFilter(field_name="category_id")
    application = django_filters.NumberFilter(field_name="application_id")

    class Meta:
        model = Proposal
        fields = ["status", "audience", "risk_level"]

    def filter_search(self, queryset, name, value):
        match = (
            Q(title__icontains=value)
            | Q(use_case__icontains=value)
            | Q(application__name__icontains=value)
            | Q(proposer__full_name__icontains=value)
        )
        reference = re.fullmatch(r"(?:AI-)?0*(\d{1,9})", value.strip(), re.IGNORECASE)
        if reference:
            match |= Q(pk=int(reference.group(1)))
        return queryset.filter(match)

    def filter_involvement(self, queryset, name, value):
        user = self.request.user
        if value == "proposer":
            return queryset.filter(proposer=user)
        return queryset.filter(Exists(TeamMember.objects.filter(proposal=OuterRef("pk"), user=user)))


def with_open_comments(queryset):
    open_comments = (
        Comment.objects.filter(proposal=OuterRef("pk"), status=Comment.Status.OPEN)
        .order_by().values("proposal").annotate(n=Count("pk")).values("n")
    )
    return queryset.annotate(open_comments=Coalesce(Subquery(open_comments), 0))


class ProposalViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_class = ProposalFilter
    ordering_fields = [
        "id", "title", "status", "audience", "department__name", "category__name", "application__name",
        "proposer__full_name", "risk_level", "first_year_cost", "submitted_at", "updated_at",
    ]
    lookup_value_regex = r"\d+"

    def get_queryset(self):
        queryset = Proposal.objects.filter(Proposal.visible_to(self.request.user)).select_related(
            "application", "department", "category", "proposer", "ai_model__vendor"
        )
        if self.action == "list":
            return with_open_comments(queryset)
        return queryset.prefetch_related(
            "application__repositories", "application__deployments", "benefits", "data_sources", "team__user", "reviews__user", "decisions__user", "comments__user", "milestones__user"
        )

    def get_serializer_class(self):
        return ProposalListSerializer if self.action == "list" else ProposalSerializer

    def filter_queryset(self, queryset):
        # Filters belong to the list. They must not hide a single proposal.
        return super().filter_queryset(queryset) if self.action == "list" else queryset

    def _respond(self, proposal, code=status.HTTP_200_OK):
        fresh = self.get_queryset().get(pk=proposal.pk)
        return Response(self.get_serializer(fresh).data, status=code)

    def _read_input(self, request, instance=None):
        serializer = self.get_serializer(instance, data=request.data, partial=instance is not None)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        team = data.pop("team", None)
        members = None if team is None else [(m["user"], m["role"]) for m in team]
        self._data_sources = data.pop("data_sources", None)
        return data, data.pop("benefits", None), members, data.pop("revision", None)

    def _validated(self, serializer_class, request):
        serializer = serializer_class(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def create(self, request):
        data, benefits, members, _ = self._read_input(request)
        return self._respond(services.create(request, data, benefits, members, self._data_sources), status.HTTP_201_CREATED)

    def partial_update(self, request, pk=None):
        data, benefits, members, revision = self._read_input(request, self.get_object())
        if revision is None:
            raise ValidationError({"revision": ["Send the revision you are editing."]})
        return self._respond(services.edit(request, pk, revision, data, benefits, members, self._data_sources))

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        self.get_object()
        return self._respond(services.submit(request, pk))

    @action(detail=True, methods=["put"])
    def team(self, request, pk=None):
        self.get_object()
        data = self._validated(TeamInputSerializer, request)
        members = [(m["user"], m["role"]) for m in data["team"]]
        return self._respond(services.set_team(request, pk, members, confirm=data["confirm"]))

    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        self.get_object()
        return self._respond(services.review(request, pk, **self._validated(ReviewInputSerializer, request)))

    @action(detail=True, methods=["post"])
    def decision(self, request, pk=None):
        self.get_object()
        return self._respond(services.decide(request, pk, **self._validated(DecisionInputSerializer, request)))

    @action(detail=True, methods=["post"])
    def comment(self, request, pk=None):
        self.get_object()
        return self._respond(services.comment(request, pk, **self._validated(CommentInputSerializer, request)))

    @action(detail=True, methods=["post"], url_path="comment-status")
    def comment_status(self, request, pk=None):
        self.get_object()
        data = self._validated(CommentStatusInputSerializer, request)
        return self._respond(services.set_comment_status(request, pk, **data))

    @action(detail=True, methods=["post"])
    def stage(self, request, pk=None):
        self.get_object()
        return self._respond(services.advance(request, pk, **self._validated(AdvanceInputSerializer, request)))

    @action(detail=True, methods=["post"])
    def withdraw(self, request, pk=None):
        self.get_object()
        return self._respond(services.withdraw(request, pk))

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        events = self.get_object().audit_events.select_related("proposal")
        data = AuditEventSerializer(events, many=True).data
        for event in data:
            event.pop("ip_address")  # only administrators see addresses, in the full audit log
        return Response(data)


class MyActionsView(APIView):
    """What the signed-in person needs to do next."""

    def get(self, request):
        user = request.user
        base = with_open_comments(
            Proposal.objects.filter(organization=user.membership.organization)
            .select_related("application", "department", "category", "proposer")
        )
        found = []

        if user.membership.is_manager:
            found += [("confirm_team", p) for p in base.filter(status=S.SUBMITTED)]

        reviewed = Review.objects.filter(proposal=OuterRef("pk"), user=user, version=OuterRef("version"))
        to_review = base.filter(
            ~Exists(reviewed),
            status=S.IN_REVIEW,
            team__user=user,
            team__role__in=[Role.RESPONSIBLE, Role.CONSULTED],
        )
        found += [("review", p) for p in to_review]

        to_decide = base.filter(
            status=S.IN_REVIEW, team__user=user, team__role=Role.ACCOUNTABLE
        ).prefetch_related("team__user", "reviews")
        found += [("decide", p) for p in to_decide if not outstanding_reviewers(p)]

        revise = list(base.filter(status=S.CHANGES_REQUESTED, proposer=user))
        found += [("revise", p) for p in revise]

        # The proposer and Responsible members answer comments, except their own.
        others_open = Comment.objects.filter(proposal=OuterRef("pk"), status=Comment.Status.OPEN).exclude(user=user)
        to_answer = base.filter(
            Q(proposer=user) | Q(team__user=user, team__role=Role.RESPONSIBLE),
            Exists(others_open),
            status__in=[S.SUBMITTED, S.IN_REVIEW, S.CHANGES_REQUESTED],
        ).exclude(pk__in=[p.pk for p in revise]).distinct()
        found += [("answer_comments", p) for p in to_answer]
        found += [("finish_draft", p) for p in base.filter(status=S.DRAFT, proposer=user)]
        return Response([{"kind": kind, "proposal": ProposalListSerializer(p).data} for kind, p in found])
