"""Keeping the register up to date: which repositories are due, and what a scan changes."""

import hashlib
import json
import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from audit.services import record
from proposals.models import Proposal, Repository
from proposals.rules import APPROVED_STAGES

from . import agent
from .models import AIUse, RepoScan
from .repo import RepoError, open_repo

log = logging.getLogger(__name__)

STALE = timedelta(minutes=15)  # a running scan silent for this long was interrupted


def scannable():
    """Repositories of verified applications, whose entries and addresses a manager has checked."""
    return Repository.objects.filter(
        application__is_active=True, application__is_verified=True, application__organization__is_active=True
    )


def queue(repository):
    """The repository's scan record, created if it has none."""
    scan, _ = RepoScan.objects.get_or_create(
        repository=repository,
        defaults={
            "application_id": repository.application_id,
            "organization_id": repository.application.organization_id,
        },
    )
    return scan


def repositories_removed(ids):
    """What was found in a repository that is no longer listed stays on record, as gone."""
    AIUse.objects.filter(repository__in=ids, removed_at__isnull=True).update(removed_at=timezone.now())


def repositories_changed(ids):
    """A new address or folder: read it from scratch at the next check."""
    RepoScan.objects.filter(repository__in=ids).update(commit="", started_at=None)


def claim_next():
    """The next repository due for a scan, marked as running, or None."""
    now = timezone.now()
    due = now - timedelta(hours=settings.AI_SCAN_INTERVAL_HOURS)
    free = ~Q(status=RepoScan.Status.RUNNING) | Q(started_at__lt=now - STALE)
    for repository in scannable().filter(scan__isnull=True).select_related("application"):
        queue(repository)
    candidates = RepoScan.objects.filter(
        free, Q(requested_at__isnull=False) | Q(started_at__isnull=True) | Q(started_at__lt=due),
        repository__in=scannable(),
    ).order_by("requested_at", "started_at")
    for scan in candidates:
        # The filter on the update means only one worker can take it.
        if RepoScan.objects.filter(free, pk=scan.pk, started_at=scan.started_at).update(
            status=RepoScan.Status.RUNNING, started_at=now
        ):
            return RepoScan.objects.select_related(
                "application__organization", "repository__application"
            ).get(pk=scan.pk)
    return None


def approved_use_cases(application):
    proposals = Proposal.objects.filter(
        application=application, organization=application.organization_id, status__in=APPROVED_STAGES
    ).select_related("ai_model__vendor").order_by("pk")
    return [
        {
            "id": p.pk, "title": p.title, "use_case": p.use_case, "ai_approach": p.ai_approach,
            "audience": p.audience,
            "approved_model": "any approved model" if p.any_ai_model else str(p.ai_model or "not stated"),
        }
        for p in proposals
    ]


def _digest(use_cases):
    return hashlib.sha256(json.dumps(use_cases, sort_keys=True).encode()).hexdigest()


def run(scan, client=None):
    """Scan one claimed repository. Failures are recorded on the scan, not raised."""
    application, repository = scan.application, scan.repository
    label = f"{application.name} [{repository.name}]"
    requested = scan.requested_at

    def progress(text):
        log.info("%s: %s", label, text)
        # Shows the scan is still alive, so another worker doesn't take it over.
        scan.started_at = timezone.now()
        RepoScan.objects.filter(pk=scan.pk).update(started_at=scan.started_at)

    try:
        progress("reading the repository")
        with open_repo(repository) as (repo, problem):
            progress(f"{len(repo.files)} files at commit {repo.commit[:8]} from the {repo.source} copy")
            unchanged = repo.commit == scan.commit and scan.complete and requested is None
            found = None
            if not unchanged:
                current = AIUse.objects.filter(repository=repository, removed_at__isnull=True)
                previous = [
                    {"id": u.pk, "name": u.name, "purpose": u.purpose, "files": u.files} for u in current
                ]
                found = agent.discover(repo, previous, client, progress)
                _save_uses(scan, repo, found)
            else:
                progress("the code hasn't changed since the last scan")
            scan.error = problem[:1000]
        _compare(scan, client, force=found is not None)
        scan.status = RepoScan.Status.OK
    except KeyboardInterrupt:
        # Stopped by hand: put it back, so the next run picks it up at once.
        status = RepoScan.Status.OK if scan.scanned_at else RepoScan.Status.WAITING
        RepoScan.objects.filter(pk=scan.pk).update(status=status, started_at=None)
        log.info("%s: scan stopped before it finished; nothing more was saved", label)
        raise
    except (RepoError, agent.AgentError) as error:
        scan.status, scan.error = RepoScan.Status.FAILED, str(error)[:1000]
    except Exception:
        log.exception("Scan of repository %s failed", repository.pk)
        scan.status, scan.error = RepoScan.Status.FAILED, "Something went wrong during the scan."
    if not RepoScan.objects.filter(pk=scan.pk).exists():
        return  # the repository was removed while it was being scanned
    scan.finished_at = timezone.now()
    scan.save()
    # Keep a request made while this scan was running.
    RepoScan.objects.filter(pk=scan.pk, requested_at=requested).update(requested_at=None)


@transaction.atomic
def _save_uses(scan, repo, found):
    application, now = scan.application, timezone.now()
    current = {u.pk: u for u in AIUse.objects.filter(repository=scan.repository_id, removed_at__isnull=True)}
    for item in found["uses"]:
        use = current.pop(item["previous_id"], None) or AIUse(
            application=application, repository_id=scan.repository_id,
            organization_id=application.organization_id,
        )
        use.name, use.vendor, use.model = item["name"][:200], item["vendor"][:200], item["model"][:200]
        use.purpose, use.prompt = item["purpose"], item["prompt"][:20000]
        use.files, use.last_seen = item["files"][:50], now
        use.save()
    if found["complete"]:  # an incomplete scan doesn't show that something is gone
        AIUse.objects.filter(pk__in=current).update(removed_at=now)
    scan.commit, scan.source, scan.scanned_at = repo.commit, repo.source, now
    scan.complete, scan.notes = found["complete"], found["notes"][:30000]
    scan.approvals_digest = ""  # compare again


def _compare(scan, client, force):
    """Decide which uses are approved. Runs again when the approvals change, even if the code didn't."""
    application = scan.application
    use_cases = approved_use_cases(application)
    digest = _digest(use_cases)
    if not force and digest == scan.approvals_digest:
        return
    uses = list(AIUse.objects.filter(repository=scan.repository_id, removed_at__isnull=True))
    matches = agent.match(
        [{"id": u.pk, "name": u.name, "purpose": u.purpose, "vendor": u.vendor, "model": u.model} for u in uses],
        use_cases, client,
    )
    with transaction.atomic():
        for use in uses:
            use.proposal_id, use.model_check, use.match_reason = (
                matches[use.pk][0] or None, matches[use.pk][1], matches[use.pk][2]
            )
            use.save(update_fields=["proposal", "model_check", "match_reason"])
        unapproved = [u.name for u in uses if not u.proposal_id]
        record(
            None, "register.compared",
            f"AI register for {application} [{scan.repository.name}]: {len(uses)} uses of AI, "
            f"{len(unapproved)} shadow AI",
            actor=None, target=application, organization=application.organization,
            changes={"shadow_ai": {"from": None, "to": unapproved}} if unapproved else {},
        )
    scan.approvals_digest = digest


def _report(scan):
    """Say in the worker's output what came of a scan."""
    name = f"{scan.application.name} [{scan.repository.name}]"
    if scan.status == RepoScan.Status.FAILED:
        log.info("%s: scan FAILED. %s", name, scan.error)
        return
    uses = AIUse.objects.filter(repository=scan.repository_id, removed_at__isnull=True).select_related("proposal")
    log.info(
        "%s: scan finished%s. %s use(s) of AI in the register.",
        name, "" if scan.complete else " (INCOMPLETE: not everything was read)", len(uses),
    )
    for use in uses:
        verdict = f"approved ({use.proposal.reference})" if use.proposal else "SHADOW AI"
        log.info("  - %s | %s %s | %s", use.name, use.vendor or "vendor unknown", use.model or "model unknown", verdict)


def run_due(client=None):
    """Scan everything that is due. Returns how many were scanned."""
    count = 0
    while scan := claim_next():
        run(scan, client)
        _report(scan)
        count += 1
    return count
