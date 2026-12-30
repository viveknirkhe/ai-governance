from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import CioOnly, CioOrReadOnly
from accounts.views import AuditedLookupViewSet
from audit.services import record
from config.exceptions import Conflict

from . import services
from .models import TrustBarVersion, TrustControl
from .serializers import PublishSerializer, TrustControlSerializer, VersionSerializer, VersionSummarySerializer


class TrustBarView(APIView):
    """The published bar, which every member can read. The CIO also sees what isn't published yet."""

    permission_classes = [CioOrReadOnly]

    def get(self, request):
        membership = request.user.membership
        organization = membership.organization
        versions = TrustBarVersion.objects.filter(organization=organization).select_related("published_by")
        latest = services.latest_version(organization)
        data = {
            "published": VersionSerializer(latest).data if latest else None,
            "versions": VersionSummarySerializer(versions, many=True).data,
        }
        if membership.is_cio:
            data["pending"] = services.pending_changes(organization, latest)
            data["missing_defaults"] = [c["short_name"] for c in services.missing_defaults(organization)]
        return Response(data)


class VersionView(APIView):
    permission_classes = [CioOrReadOnly]

    def get(self, request, number):
        version = get_object_or_404(
            TrustBarVersion, organization=request.user.membership.organization, number=number
        )
        return Response(VersionSerializer(version).data)


class PublishView(APIView):
    permission_classes = [CioOnly]

    def post(self, request):
        data = PublishSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        version = services.publish(request, request.user.membership.organization, **data.validated_data)
        return Response(VersionSerializer(version).data, status=status.HTTP_201_CREATED)


class DefaultControlsView(APIView):
    permission_classes = [CioOnly]

    @transaction.atomic
    def post(self, request):
        organization = request.user.membership.organization
        try:
            added = services.add_default_controls(organization)
        except IntegrityError:
            raise Conflict("The controls changed while adding these. Reload and try again.")
        if added:
            record(
                request, "trust_control.added", f"Added default controls {', '.join(added)}",
                organization=organization,
            )
        return Response({"added": added})


class TrustControlViewSet(AuditedLookupViewSet):
    """The draft. Only the CIO works on it."""

    permission_classes = [CioOnly]
    queryset = TrustControl.objects.all()
    serializer_class = TrustControlSerializer
    label = "trust_control"
    noun = "control"
    audited_fields = [*TrustControl.CONTENT, "is_active"]

    def list(self, request, *args, **kwargs):
        controls = list(self.get_queryset())
        controls.sort(key=lambda c: services.order(c.domain, c.short_name))
        return Response(self.get_serializer(controls, many=True).data)
