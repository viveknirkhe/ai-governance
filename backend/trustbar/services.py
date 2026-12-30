import re

from django.db import transaction
from rest_framework.exceptions import ValidationError

from accounts.models import Organization
from audit.services import record
from config.exceptions import Conflict

from .defaults import DEFAULT_CONTROLS
from .models import TrustBarVersion, TrustControl

DOMAIN_ORDER = TrustControl.Domain.values


def order(domain, short_name):
    """By domain as the bar lists them, then by short name with numbers as numbers: D2 before D10."""
    parts = re.split(r"(\d+)", short_name)
    return DOMAIN_ORDER.index(domain), [int(p) if i % 2 else p for i, p in enumerate(parts)]


def in_order(entries):
    return sorted(entries, key=lambda c: order(c["domain"], c["short_name"]))


def snapshot(control):
    return {"id": control.pk, **{field: getattr(control, field) for field in TrustControl.CONTENT}}


def next_short_name(organization, domain):
    """The domain's letter and the number after the highest one used with it."""
    names = TrustControl.objects.filter(organization=organization).values_list("short_name", flat=True)
    used = [int(n[1:]) for n in names if n[:1] == domain and n[1:].isdigit()]
    return f"{domain}{max(used, default=0) + 1}"


def draft(organization):
    controls = TrustControl.objects.filter(organization=organization, is_active=True)
    return in_order([snapshot(c) for c in controls])


def latest_version(organization):
    return TrustBarVersion.objects.filter(organization=organization).select_related("published_by").first()


def pending_changes(organization, latest=None):
    """The codes that differ between the draft and the last published version."""
    latest = latest or latest_version(organization)
    before = {c["id"]: c for c in latest.controls} if latest else {}
    after = {c["id"]: c for c in draft(organization)}
    return {
        "added": [c["short_name"] for key, c in after.items() if key not in before],
        "changed": [c["short_name"] for key, c in after.items() if key in before and before[key] != c],
        "removed": [c["short_name"] for key, c in before.items() if key not in after],
    }


def missing_defaults(organization):
    taken = set(TrustControl.objects.filter(organization=organization).values_list("short_name", flat=True))
    return [c for c in DEFAULT_CONTROLS if c["short_name"] not in taken]


def add_default_controls(organization):
    """Copy in the default controls whose short names this organization doesn't have. Returns those."""
    added = TrustControl.objects.bulk_create(
        TrustControl(organization=organization, **control) for control in missing_defaults(organization)
    )
    return [c.short_name for c in added]


@transaction.atomic
def publish(request, organization, note, base):
    """Make the draft the next version. `base` is the version number the publisher was looking at."""
    Organization.objects.select_for_update().get(pk=organization.pk)  # one publish at a time
    latest = latest_version(organization)
    if (latest.number if latest else 0) != base:
        raise Conflict("Someone else has published since you loaded this page. Reload and check the changes.")
    controls = draft(organization)
    if not controls:
        raise ValidationError("Add at least one control before publishing.")
    unset = [c["short_name"] for c in controls if not c["lowest_tier"]]
    if unset:
        raise ValidationError(f"Choose the lowest risk tier these apply to: {', '.join(unset)}.")
    changes = pending_changes(organization, latest)
    if not any(changes.values()):
        raise ValidationError("Nothing has changed since the last version.")
    version = TrustBarVersion.objects.create(
        organization=organization, number=base + 1, note=note, controls=controls, published_by=request.user
    )
    TrustControl.objects.filter(pk__in=[c["id"] for c in controls]).update(was_published=True)
    record(
        request, "trust_bar.published", f"Published version {version.number} of the trust bar", target=version,
        changes={key: {"from": None, "to": codes} for key, codes in changes.items() if codes},
    )
    return version
