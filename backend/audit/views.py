import django_filters
from django.db.models import Q
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import generics, serializers

from accounts.permissions import IsAdminOrManager

from .models import AuditEvent


class AuditEventSerializer(serializers.ModelSerializer):
    proposal_reference = serializers.CharField(source="proposal.reference", default=None, read_only=True)

    class Meta:
        model = AuditEvent
        fields = [
            "id", "created_at", "actor", "actor_label", "action", "summary", "target_type", "target_id",
            "proposal", "proposal_reference", "changes", "ip_address",
        ]


class AuditFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(method="filter_search")
    action = django_filters.CharFilter(lookup_expr="startswith")
    since = django_filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    until = django_filters.DateFilter(field_name="created_at", lookup_expr="date__lte")

    # Plain numbers: a choice field would say whether another organization's id exists.
    actor = django_filters.NumberFilter(field_name="actor_id")
    proposal = django_filters.NumberFilter(field_name="proposal_id")

    class Meta:
        model = AuditEvent
        fields = []

    def filter_search(self, queryset, name, value):
        return queryset.filter(Q(summary__icontains=value) | Q(actor_label__icontains=value))


class AuditListView(generics.ListAPIView):
    permission_classes = [IsAdminOrManager]
    serializer_class = AuditEventSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_class = AuditFilter

    def get_queryset(self):
        # Drafts are private. Their entries appear here once the proposal is submitted.
        private = Q(proposal__isnull=False, proposal__submitted_at__isnull=True)
        events = AuditEvent.objects.filter(organization=self.request.user.membership.organization)
        return events.select_related("proposal").exclude(private & ~Q(proposal__proposer=self.request.user))
