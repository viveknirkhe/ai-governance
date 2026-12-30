"""Serializer pieces that keep what a request can name inside its organization."""

from rest_framework import serializers


def organization_of(serializer):
    return serializer.context["request"].user.membership.organization


class OrganizationRelatedField(serializers.PrimaryKeyRelatedField):
    """Only rows of the request's organization can be referred to. Others don't exist."""

    def __init__(self, *, lookup="organization", **kwargs):
        self.lookup = lookup
        super().__init__(**kwargs)

    def get_queryset(self):
        return super().get_queryset().filter(**{self.lookup: organization_of(self)})


class UniqueNameInOrganization:
    """For serializers of lists where each organization has its own names."""

    def validate_name(self, value):
        model = self.Meta.model
        clash = model.objects.filter(organization=organization_of(self), name=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError(f"There is already an entry called {value}.")
        return value
