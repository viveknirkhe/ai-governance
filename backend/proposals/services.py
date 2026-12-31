"""Every change to a proposal goes through here.

Each function runs in a transaction, locks the proposal, checks the rules,
writes the audit entry and queues the emails, so these always agree.
"""

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import User
from audit.services import diff, record
from config.exceptions import Conflict

from . import emails
from .models import (
    Benefit, Comment, DataSource, Decision, Milestone, Proposal, ProposalVersion, Review, TeamMember,
)
from .rules import (
    NEXT_STAGE, abilities, check_complete, check_team, check_team_shape, comment_abilities, model_problem,
    outstanding_reviewers,
)

S = Proposal.Status

CONTENT_FIELDS = [
    "title", "application", "department", "category", "audience", "use_case", "ai_approach",
    "implementation_weeks", "upfront_cost", "ai_cost", "ai_cost_period", "risk_level",
    "data_sensitivity", "uses_personal_data", "uses_pii", "uses_financial_data", "uses_phi",
    "hate_sensitivity", "sexual_sensitivity", "self_harm_sensitivity", "violence_sensitivity",
    "ai_model", "any_ai_model", "no_data_sources",
    "security_risks", "mitigations",
    "human_oversight", "people_affected", "external_disclosure", "external_failure_impact",
]
# Filing details. Changing only these does not ask reviewers to start again.
MINOR_FIELDS = {"title", "department", "category"}


def _lock(pk, user):
    proposal = Proposal.objects.select_for_update().filter(Proposal.visible_to(user), pk=pk).first()
    if proposal is None:
        raise Conflict("This proposal is no longer available.")
    return proposal


def _require(proposal, user, ability):
    if not abilities(proposal, user)[ability]:
        raise PermissionDenied("You can't do this at the proposal's current stage, or with your role.")


def _require_version(proposal, version):
    if version != proposal.version:
        raise Conflict("The proposal changed while you were reading it. Review the latest version first.")


def _content(proposal):
    content = {field: getattr(proposal, field) for field in CONTENT_FIELDS}
    content["risk_level"] = proposal.get_risk_level_display() if proposal.risk_level else None
    content["benefits"] = [
        f"{b.get_kind_display()}: {b.description}"
        + (f" (${b.annual_value:,.2f} a year)" if b.annual_value is not None else "")
        for b in proposal.benefits.all()
    ]
    content["data_sources"] = [
        f"{s}. {s.get_data_sensitivity_display()} data. Purpose: {s.purpose}" for s in proposal.data_sources.all()
    ]
    return content


def _team_names(members):
    return sorted(f"{TeamMember.Role(role).label}: {user}" for user, role in members)


def _current_team(proposal):
    return [(m.user, m.role) for m in proposal.team.select_related("user")]


def _new_version(proposal, user):
    """Save a snapshot. Reviews belong to a version, so earlier ones stop counting."""
    proposal.version += 1
    content = _content(proposal)
    ProposalVersion.objects.create(
        proposal=proposal,
        version=proposal.version,
        created_by=user,
        content={k: str(v) if hasattr(v, "pk") else v for k, v in content.items()},
    )


def _set_data_sources(proposal, sources):
    proposal.data_sources.all().delete()
    DataSource.objects.bulk_create(DataSource(proposal=proposal, **s) for s in sources)


def _set_benefits(proposal, benefits):
    proposal.benefits.all().delete()
    Benefit.objects.bulk_create(Benefit(proposal=proposal, **b) for b in benefits)


def _replace_team(proposal, members):
    """Returns the team before the change."""
    check_team_shape(proposal, members)
    before = _current_team(proposal)
    if {(u.pk, r) for u, r in before} != {(u.pk, r) for u, r in members}:
        proposal.team.all().delete()
        TeamMember.objects.bulk_create(
            TeamMember(proposal=proposal, user=user, role=role) for user, role in members
        )
    return before


def _team_changes(before, after):
    return diff({"team": _team_names(before)}, {"team": _team_names(after)}, ["team"])


@transaction.atomic
def create(request, data, benefits, members, data_sources=None):
    organization = request.user.membership.organization
    proposal = Proposal(organization=organization, proposer=request.user, **data)
    if proposal.any_ai_model:
        proposal.ai_model = None
    proposal.save()
    _set_benefits(proposal, benefits or [])
    _set_data_sources(proposal, data_sources or [])
    _replace_team(proposal, members or [])
    record(request, "proposal.created", f"Started draft “{proposal.title}”", proposal=proposal)
    return proposal


@transaction.atomic
def edit(request, pk, revision, data, benefits=None, members=None, data_sources=None):
    proposal = _lock(pk, request.user)
    _require(proposal, request.user, "edit")
    if revision != proposal.revision:
        raise Conflict("Someone else changed this proposal while you were editing. Reload to see their changes.")

    before = _content(proposal)
    for field, value in data.items():
        setattr(proposal, field, value)
    if proposal.any_ai_model:
        proposal.ai_model = None
    if benefits is not None:
        _set_benefits(proposal, benefits)
    if data_sources is not None:
        _set_data_sources(proposal, data_sources)
    changes = diff(before, _content(proposal), CONTENT_FIELDS + ["benefits", "data_sources"])
    significant = set(changes) - MINOR_FIELDS

    if members is not None:
        old_team = _current_team(proposal)
        if {(u.pk, r) for u, r in old_team} != {(u.pk, r) for u, r in members}:
            _require(proposal, request.user, "edit_team")
            if proposal.team_confirmed_at:  # set_team also tells the new members
                raise ValidationError({"team": ["This team is confirmed. Change it from the proposal page."]})
            _replace_team(proposal, members)
            changes.update(_team_changes(old_team, members))
    if not changes:
        return proposal

    if proposal.status != S.DRAFT:
        check_complete(proposal)
        if members is not None:
            check_team(proposal, _current_team(proposal))
    new_version = bool(significant) and proposal.status in {S.SUBMITTED, S.IN_REVIEW}
    if new_version:
        _new_version(proposal, request.user)
    proposal.save()
    summary = f"Edited the proposal, creating version {proposal.version}" if new_version else "Edited the proposal"
    record(request, "proposal.edited", summary, proposal=proposal, changes=changes)
    if new_version and proposal.status == S.IN_REVIEW:
        emails.new_version(proposal, outstanding_reviewers(proposal), editor=request.user)
    return proposal


@transaction.atomic
def submit(request, pk):
    proposal = _lock(pk, request.user)
    _require(proposal, request.user, "submit")
    check_complete(proposal)
    check_team(proposal, _current_team(proposal))
    _new_version(proposal, request.user)
    proposal.submitted_at = proposal.submitted_at or timezone.now()
    # Once a team has been confirmed, revised proposals go straight back to it.
    proposal.status = S.IN_REVIEW if proposal.team_confirmed_at else S.SUBMITTED
    proposal.save()
    record(request, "proposal.submitted", f"Submitted version {proposal.version}", proposal=proposal)
    if proposal.status == S.SUBMITTED:
        emails.team_needs_confirming(proposal, User.objects.managers(proposal.organization_id))
    else:
        emails.new_version(proposal, outstanding_reviewers(proposal), editor=request.user)
    return proposal


@transaction.atomic
def set_team(request, pk, members, confirm=False):
    proposal = _lock(pk, request.user)
    _require(proposal, request.user, "confirm_team" if confirm else "edit_team")
    was_waiting = bool(outstanding_reviewers(proposal))
    before = _replace_team(proposal, members)
    if proposal.status != S.DRAFT:
        check_team(proposal, members)
    changes = _team_changes(before, members)

    if confirm:
        proposal.status = S.IN_REVIEW
        proposal.team_confirmed_at = timezone.now()
        proposal.save()
        record(request, "team.confirmed", "Confirmed the RACI team", proposal=proposal, changes=changes)
        emails.assigned(proposal, members)
        return proposal

    if changes:
        proposal.save()
        record(request, "team.changed", "Changed the RACI team", proposal=proposal, changes=changes)
        if proposal.team_confirmed_at:
            old = {(user.pk, role) for user, role in before}
            added = [(u, r) for u, r in members if (u.pk, r) not in old]
            emails.assigned(proposal, added)
            new_decider = any(role == TeamMember.Role.ACCOUNTABLE for _, role in added)
            ready = proposal.status == S.IN_REVIEW and not outstanding_reviewers(proposal)
            if ready and (was_waiting or new_decider):
                emails.ready_to_decide(proposal)
    return proposal


@transaction.atomic
def review(request, pk, version, recommendation, comment):
    proposal = _lock(pk, request.user)
    _require(proposal, request.user, "review")
    _require_version(proposal, version)
    if recommendation == Review.Recommendation.CONCERNS and not comment:
        raise ValidationError({"comment": ["Describe your concerns."]})
    was_waiting = bool(outstanding_reviewers(proposal))
    role = proposal.team.get(user=request.user).role
    item, _ = Review.objects.update_or_create(
        proposal=proposal, version=version, user=request.user,
        defaults={"role": role, "recommendation": recommendation, "comment": comment},
    )
    record(
        request, "review.submitted",
        f"Reviewed version {version}: {item.get_recommendation_display().lower()}",
        proposal=proposal,
        changes={"comment": {"from": None, "to": comment}} if comment else None,
    )
    if was_waiting and not outstanding_reviewers(proposal):
        emails.ready_to_decide(proposal)
    return proposal


ABILITY_FOR_OUTCOME = {
    Decision.Outcome.APPROVED: "approve",
    Decision.Outcome.REJECTED: "reject",
    Decision.Outcome.CHANGES_REQUESTED: "request_changes",
}


def _decide_data_sources(proposal, decisions):
    """Approve or exclude every data source. Returns a readable list for the audit log."""
    sources = list(proposal.data_sources.all())
    by_id = {d["id"]: d for d in decisions or []}
    if set(by_id) != {s.pk for s in sources}:
        raise Conflict("The data sources changed. Reload, then approve or exclude each one.")
    if any(not by_id[s.pk]["approved"] and not by_id[s.pk]["note"].strip() for s in sources):
        raise ValidationError({"data_sources": ["Say why each excluded data source isn't approved."]})
    for source in sources:
        source.approved = by_id[source.pk]["approved"]
        source.decision_note = by_id[source.pk]["note"].strip() if not source.approved else ""
    DataSource.objects.bulk_update(sources, ["approved", "decision_note"])
    return [
        f"Approved: {s}" if s.approved else f"Not approved: {s}. Reason: {s.decision_note}" for s in sources
    ]


@transaction.atomic
def decide(request, pk, version, outcome, comment, data_sources=None):
    proposal = _lock(pk, request.user)
    _require(proposal, request.user, ABILITY_FOR_OUTCOME[outcome])
    _require_version(proposal, version)
    if outcome != Decision.Outcome.APPROVED and not comment:
        raise ValidationError({"comment": ["Explain your decision so the proposer knows what to do next."]})
    changes = {"comment": {"from": None, "to": comment}} if comment else {}
    if outcome == Decision.Outcome.APPROVED:
        # The CIO team may have changed the model's levels since this was submitted.
        if problem := model_problem(proposal):
            raise Conflict(problem)
        source_results = _decide_data_sources(proposal, data_sources)
        if source_results:
            changes["data_sources"] = {"from": None, "to": source_results}
    decision = Decision.objects.create(
        proposal=proposal, version=version, user=request.user, outcome=outcome, comment=comment
    )
    proposal.status = outcome  # each outcome has a status of the same name
    proposal.decided_at = None if outcome == Decision.Outcome.CHANGES_REQUESTED else timezone.now()
    proposal.save()
    record(
        request, f"decision.{outcome}", f"{decision.get_outcome_display()} (version {version})",
        proposal=proposal,
        changes=changes,
    )
    emails.decided(proposal, decision)
    return proposal


@transaction.atomic
def withdraw(request, pk):
    proposal = _lock(pk, request.user)
    _require(proposal, request.user, "withdraw")
    proposal.status = S.WITHDRAWN
    proposal.save()
    record(request, "proposal.withdrawn", "Withdrew the proposal", proposal=proposal)
    if proposal.team_confirmed_at:
        emails.withdrawn(proposal)
    return proposal


@transaction.atomic
def comment(request, pk, body, reply_to=None, section=Comment.Section.GENERAL):
    """`reply_to` is {"kind": "review" | "decision" | "comment", "id": ...}, or None.

    A comment that isn't a reply stays open until it is resolved or rejected.
    """
    proposal = _lock(pk, request.user)
    _require(proposal, request.user, "comment")
    target, fields = None, {}
    if reply_to:
        items = {"review": proposal.reviews, "decision": proposal.decisions, "comment": proposal.comments}
        target = items[reply_to["kind"]].select_related("user").filter(pk=reply_to["id"]).first()
        if target is None or getattr(target, "is_reply", False):
            raise ValidationError({"reply_to": ["You can't reply to this."]})
        fields = {"parent" if reply_to["kind"] == "comment" else reply_to["kind"]: target}
    else:
        fields = {"section": section, "status": Comment.Status.OPEN, "version": proposal.version}
    earlier = _thread_people(target) if target else []
    Comment.objects.create(proposal=proposal, user=request.user, body=body, **fields)
    summary = f"Replied to {target.user.full_name}" if target else "Added a comment"
    changes = {"comment": {"from": None, "to": body}}
    if not target:
        changes["section"] = {"from": None, "to": Comment.Section(section).label}
    record(request, "comment.added", summary, proposal=proposal, changes=changes)
    emails.commented(proposal, request.user, body, earlier if target else None)
    return proposal


def _thread_people(target):
    return [target.user, *(r.user for r in target.replies.select_related("user"))]


COMMENT_ACTIONS = {
    # action: (ability needed, status before, status after)
    Comment.Action.RESOLVED: ("resolve", Comment.Status.OPEN, Comment.Status.RESOLVED),
    Comment.Action.REJECTED: ("reject", Comment.Status.OPEN, Comment.Status.REJECTED),
    Comment.Action.REOPENED: ("reopen", None, Comment.Status.OPEN),
}


@transaction.atomic
def set_comment_status(request, pk, comment, action, note=""):
    """Resolve, reject or reopen a comment. The note is added to its thread, so the reason stays with it."""
    proposal = _lock(pk, request.user)
    point = proposal.comments.select_related("user").filter(pk=comment).exclude(status="").first()
    if point is None:
        raise ValidationError({"comment": ["This comment can't be resolved or rejected."]})
    ability, before, after = COMMENT_ACTIONS[action]
    if (before and point.status != before) or (not before and point.status == Comment.Status.OPEN):
        raise Conflict(f"Someone has already marked this comment {point.get_status_display().lower()}.")
    if not comment_abilities(proposal, point, request.user)[ability]:
        raise PermissionDenied("You can't do this to this comment.")
    if action == Comment.Action.REJECTED and not note.strip():
        raise ValidationError({"note": ["Say why, so the person who commented understands."]})
    earlier = _thread_people(point)
    old_status = point.get_status_display()
    point.status = after
    point.save(update_fields=["status"])
    Comment.objects.create(proposal=proposal, user=request.user, body=note, parent=point, action=action)
    owner = "their own" if point.user_id == request.user.pk else f"{point.user.full_name}'s"
    changes = {"status": {"from": old_status, "to": point.get_status_display()}}
    if note:
        changes["note"] = {"from": None, "to": note}
    record(
        request, f"comment.{action}", f"{Comment.Action(action).label.capitalize()} {owner} comment",
        proposal=proposal, changes=changes,
    )
    emails.comment_status_changed(proposal, request.user, point, action, note, earlier)
    return proposal


# What the compliance tools need before a stage can be reported. The application keeps both.
STAGE_NEEDS = {
    S.DEVELOPMENT_COMPLETE: ("source_repo_url", "Give the source repository, so the code can be checked."),
    S.TEST_DEPLOYED: ("test_deployment_url", "Give the test deployment URL, so it can be checked."),
    S.PRODUCTION_DEPLOYED: ("deployment_url", "Give the production deployment URL, so the use can be monitored."),
}


@transaction.atomic
def advance(request, pk, stage, reference="", note="", source_repo_url="", test_deployment_url="", deployment_url=""):
    """Report the next stage after approval. A missing repository or deployment URL can be given here,
    and is saved on the application."""
    proposal = _lock(pk, request.user)
    _require(proposal, request.user, "advance")
    if NEXT_STAGE.get(proposal.status) != stage:
        raise Conflict(f"This proposal is now {proposal.get_status_display().lower()}. Reload the page.")
    if stage == S.DEVELOPMENT_COMPLETE and not reference.strip():
        raise ValidationError({"reference": ["Say which commit, branch, tag or pull request holds the code."]})

    application = proposal.application
    added = {}
    if application:
        application = type(application).objects.select_for_update().get(pk=application.pk)
        if source_repo_url.strip() and not application.repositories.exists():
            application.repositories.create(url=source_repo_url.strip())
            added["repositories"] = source_repo_url.strip()
        for environment, url in [("test", test_deployment_url.strip()), ("production", deployment_url.strip())]:
            if url and not application.deployments.filter(environment=environment).exists():
                application.deployments.create(environment=environment, url=url)
                added[f"{environment}_url"] = url
    if stage in STAGE_NEEDS:
        field, message = STAGE_NEEDS[stage]
        has = application and (
            application.repositories.exists() if field == "source_repo_url"
            else application.deployments.filter(
                environment="test" if field == "test_deployment_url" else "production"
            ).exists()
        )
        if not has:
            raise ValidationError({field: [message]})
    if added:
        record(
            request, "application.updated", f"Added details to {application.name}", target=application,
            changes={field: {"from": "", "to": value} for field, value in added.items()},
        )

    before = proposal.get_status_display()
    proposal.status = stage
    proposal.save()
    Milestone.objects.create(proposal=proposal, stage=stage, user=request.user, reference=reference, note=note)
    changes = {"status": {"from": before, "to": proposal.get_status_display()}}
    if reference:
        changes["reference"] = {"from": None, "to": reference}
    if note:
        changes["note"] = {"from": None, "to": note}
    record(request, f"proposal.{stage}", proposal.get_status_display(), proposal=proposal, changes=changes)
    emails.stage_reached(proposal, request.user, reference, note)
    return proposal
