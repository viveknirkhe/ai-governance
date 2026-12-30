import datetime
import ipaddress
from decimal import Decimal

from django.conf import settings
from django.db import models

from .models import AuditEvent

_FROM_REQUEST = object()


def plain(value):
    """A JSON-friendly, readable version of a field value."""
    if isinstance(value, models.Model):
        return str(value)
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    return value


def diff(before, after, fields):
    """Fields that differ between two objects (or dicts), with both values."""

    def read(source, field):
        return plain(source.get(field) if isinstance(source, dict) else getattr(source, field))

    pairs = {field: (read(before, field), read(after, field)) for field in fields}
    return {field: {"from": old, "to": new} for field, (old, new) in pairs.items() if old != new}


def client_ip(request):
    if request is None:
        return None
    ip = request.META.get("REMOTE_ADDR", "")
    if settings.NUM_PROXIES:
        hops = [h.strip() for h in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if h.strip()]
        if hops:
            ip = hops[-min(settings.NUM_PROXIES, len(hops))]
    try:
        return str(ipaddress.ip_address(ip))
    except ValueError:
        return None


def record(request, action, summary, *, actor=_FROM_REQUEST, target=None, proposal=None, changes=None,
           organization=None):
    """Add an audit entry. Call this inside the transaction that makes the change."""
    if actor is _FROM_REQUEST:
        actor = request.user
    target = target or proposal
    if organization is None:
        # What was changed says whose it is. Otherwise it is the organization the request was made in.
        membership = getattr(getattr(request, "user", None), "membership", None)
        owner = proposal or target
        organization = getattr(owner, "organization", None) or (membership and membership.organization)
    return AuditEvent.objects.create(
        organization=organization,
        actor=actor,
        actor_label=str(actor) if actor else "System",
        action=action,
        summary=summary[:500],
        target_type=target._meta.model_name if target else "",
        target_id=str(target.pk) if target else "",
        proposal=proposal,
        changes=changes or {},
        ip_address=client_ip(request),
    )
