import re

from rest_framework import serializers

from accounts.fields import organization_of

from .models import TrustBarVersion, TrustControl
from .services import next_short_name

SHORT_NAME = re.compile(r"[A-Z0-9][A-Z0-9.-]*")


class TrustControlSerializer(serializers.ModelSerializer):
    """A control in the draft. Leave the short name out to take the next one in the domain."""

    short_name = serializers.CharField(max_length=10, required=False, allow_blank=True)

    class Meta:
        model = TrustControl
        fields = ["id", *TrustControl.CONTENT, "is_active", "was_published"]
        read_only_fields = ["was_published"]

    def validate_short_name(self, value):
        value = value.upper()
        if value and not SHORT_NAME.fullmatch(value):
            raise serializers.ValidationError("Use letters and numbers without spaces, such as G1.")
        return value

    def validate(self, attrs):
        control = self.instance
        organization = organization_of(self)
        name = attrs.get("short_name", getattr(control, "short_name", ""))
        if control and control.was_published and name != control.short_name:
            raise serializers.ValidationError(
                {"short_name": [f"{control.short_name} has been published, so its short name can't change."]}
            )
        if not name:
            domain = attrs.get("domain", getattr(control, "domain", None))
            name = attrs["short_name"] = next_short_name(organization, domain)
        clash = TrustControl.objects.filter(organization=organization, short_name=name)
        if clash.exclude(pk=getattr(control, "pk", None)).exists():
            raise serializers.ValidationError(
                {"short_name": [f"{name} is already used, perhaps by a retired control."]}
            )
        lowest = attrs.get("lowest_tier", getattr(control, "lowest_tier", ""))
        critical = attrs.get("critical_from", getattr(control, "critical_from", ""))
        tiers = TrustControl.Tier.values
        if critical and (not lowest or tiers.index(critical) < tiers.index(lowest)):
            raise serializers.ValidationError(
                {"critical_from": ["A control can only be critical in tiers it applies to."]}
            )
        return attrs


class VersionSummarySerializer(serializers.ModelSerializer):
    published_by = serializers.CharField(source="published_by.full_name", read_only=True)

    class Meta:
        model = TrustBarVersion
        fields = ["number", "note", "published_by", "published_at"]


class VersionSerializer(VersionSummarySerializer):
    class Meta(VersionSummarySerializer.Meta):
        fields = [*VersionSummarySerializer.Meta.fields, "controls"]


class PublishSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=2000)
    base = serializers.IntegerField(min_value=0)
