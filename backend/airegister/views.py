from django.db import transaction
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsOversight
from audit.services import record
from config.exceptions import Conflict
from proposals.models import Application

from .models import AIUse, RepoScan
from .services import scannable


class AIUseSerializer(serializers.ModelSerializer):
    proposal_reference = serializers.CharField(source="proposal.reference", default=None, read_only=True)
    proposal_title = serializers.CharField(source="proposal.title", default=None, read_only=True)

    class Meta:
        model = AIUse
        fields = [
            "id", "name", "purpose", "vendor", "model", "prompt", "files", "proposal", "proposal_reference",
            "proposal_title", "model_check", "match_reason", "first_seen", "last_seen",
        ]


class ScanSerializer(serializers.ModelSerializer):
    class Meta:
        model = RepoScan
        fields = [
            "status", "requested_at", "finished_at", "scanned_at", "error", "source", "commit", "complete", "notes",
        ]


class RegisterView(APIView):
    """Every application with the AI found in its code. For managers, administrators and the CIO."""

    permission_classes = [IsOversight]

    def get(self, request):
        current = AIUse.objects.filter(removed_at__isnull=True).select_related("proposal")
        applications = (
            Application.objects.filter(organization=request.user.membership.organization, is_active=True)
            .select_related("scan")
            .prefetch_related(Prefetch("ai_uses", queryset=current, to_attr="current_uses"))
        )
        rows = []
        for application in applications:
            scan = getattr(application, "scan", None)
            rows.append({
                "id": application.pk,
                "name": application.name,
                "is_verified": application.is_verified,
                "has_repository": bool(application.source_repo_url or application.local_repo_path),
                "scan": ScanSerializer(scan).data if scan else None,
                "uses": AIUseSerializer(application.current_uses, many=True).data,
            })
        return Response(rows)


class ScanNowView(APIView):
    """Ask the background agent to scan an application at its next check."""

    permission_classes = [IsOversight]

    @transaction.atomic
    def post(self, request, pk):
        organization = request.user.membership.organization
        application = get_object_or_404(Application, pk=pk, organization=organization)
        if not scannable().filter(pk=application.pk).exists():
            raise Conflict("Only a verified, active application with a repository can be scanned.")
        scan, _ = RepoScan.objects.get_or_create(application=application, organization=organization)
        RepoScan.objects.filter(pk=scan.pk).update(requested_at=timezone.now())
        record(request, "register.scan_requested", f"Asked for a scan of {application}", target=application)
        return Response({"detail": "The scan is queued."}, status=status.HTTP_202_ACCEPTED)
