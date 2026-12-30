"""Who may do what, and when. The API enforces these and the UI shows the same answers."""

from rest_framework.exceptions import ValidationError

from accounts.models import User

from .models import AIModel, Proposal, TeamMember

S = Proposal.Status
Role = TeamMember.Role
REVIEWER_ROLES = {Role.RESPONSIBLE, Role.CONSULTED}


# Approved, and then built and deployed. Each counts as approved.
APPROVED_STAGES = {S.APPROVED, S.DEVELOPMENT_COMPLETE, S.TEST_DEPLOYED, S.PRODUCTION_DEPLOYED}
NEXT_STAGE = {
    S.APPROVED: S.DEVELOPMENT_COMPLETE,
    S.DEVELOPMENT_COMPLETE: S.TEST_DEPLOYED,
    S.TEST_DEPLOYED: S.PRODUCTION_DEPLOYED,
}


def role_of(proposal, user):
    return next((m.role for m in proposal.team.all() if m.user_id == user.pk), None)


def outstanding_reviewers(proposal):
    """Responsible and Consulted members who have not reviewed the current version."""
    done = {r.user_id for r in proposal.reviews.all() if r.version == proposal.version}
    return [m.user for m in proposal.team.all() if m.role in REVIEWER_ROLES and m.user_id not in done]


def abilities(proposal, user):
    status = proposal.status
    role = role_of(proposal, user)
    proposer = proposal.proposer_id == user.pk
    membership = user.membership
    admin = membership.organization_id == proposal.organization_id and membership.is_manager
    in_review = status == S.IN_REVIEW
    open_statuses = {S.SUBMITTED, S.IN_REVIEW, S.CHANGES_REQUESTED}
    author = proposer or role == Role.RESPONSIBLE
    accountable = in_review and role == Role.ACCOUNTABLE

    return {
        "edit": (proposer and status in {S.DRAFT, S.SUBMITTED})
        or (author and status in {S.IN_REVIEW, S.CHANGES_REQUESTED}),
        "edit_team": (admin and status in open_statuses)
        or (
            proposer
            and proposal.team_confirmed_at is None
            and status in {S.DRAFT, S.SUBMITTED, S.CHANGES_REQUESTED}
        ),
        "submit": (proposer and status == S.DRAFT) or (author and status == S.CHANGES_REQUESTED),
        "confirm_team": admin and status == S.SUBMITTED,
        "review": in_review and role in REVIEWER_ROLES,
        "approve": accountable and not outstanding_reviewers(proposal),
        "reject": accountable,
        "request_changes": accountable or (admin and status == S.SUBMITTED),
        "withdraw": proposer and status in open_statuses | {S.DRAFT},
        # The proposer and Responsible members report progress after approval.
        "advance": author and status in NEXT_STAGE,
        "comment": proposal.submitted_at is not None
        and (proposer or admin or role in {Role.RESPONSIBLE, Role.ACCOUNTABLE, Role.CONSULTED}),
    }


CLOSED = APPROVED_STAGES | {S.REJECTED, S.WITHDRAWN}


def comment_abilities(proposal, comment, user):
    """What `user` may do with a comment that starts a thread.

    The proposer and Responsible members answer comments: they resolve them, or reject them with a reason.
    Whoever wrote a comment may also resolve it, or reopen it if they disagree with how it was handled.
    Once the proposal is decided or withdrawn, the threads are kept as they were left.
    """
    if not comment.status or proposal.status in CLOSED or not abilities(proposal, user)["comment"]:
        return {"resolve": False, "reject": False, "reopen": False}
    answers = proposal.proposer_id == user.pk or role_of(proposal, user) == Role.RESPONSIBLE
    wrote = comment.user_id == user.pk
    is_open = comment.status == comment.Status.OPEN
    return {
        "resolve": is_open and (answers or wrote),
        "reject": is_open and answers and not wrote,
        "reopen": not is_open and (answers or wrote),
    }


REQUIRED_TO_SUBMIT = {
    "application": "Choose the application, system or service.",
    "department": "Choose a department.",
    "category": "Choose a category.",
    "use_case": "Describe the use case.",
    "ai_approach": "Describe how AI would be used.",
    "implementation_weeks": "Estimate how long it will take.",
    "upfront_cost": "Enter the upfront cost. Use 0 if there is none.",
    "ai_cost": "Enter the ongoing cost of AI. Use 0 if there is none.",
    "risk_level": "Choose a risk level.",
    "data_sensitivity": "Choose the most sensitive data involved.",
    "uses_personal_data": "Say whether personal data is involved.",
    "uses_pii": "Say whether PII is involved.",
    "uses_financial_data": "Say whether financial data is involved.",
    "uses_phi": "Say whether PHI is involved.",
    "hate_sensitivity": "Choose a level for hate.",
    "sexual_sensitivity": "Choose a level for sexual content.",
    "self_harm_sensitivity": "Choose a level for self-harm.",
    "violence_sensitivity": "Choose a level for violence.",
    "security_risks": "Describe the security risks.",
    "mitigations": "Describe how the risks will be reduced.",
    "human_oversight": "Describe how people will oversee the AI.",
    "people_affected": "Say who is affected.",
}
REQUIRED_IF_EXTERNAL = {
    "external_disclosure": "Say how people will be told they are dealing with AI.",
    "external_failure_impact": "Describe what happens to customers if the AI is wrong.",
}


def suitable_models(proposal):
    """Available models the CIO team has approved for every level this proposal needs."""
    models = AIModel.objects.select_related("vendor").filter(
        vendor__organization=proposal.organization_id, is_active=True, vendor__is_active=True
    )
    return [m for m in models if not m.shortfalls(proposal)]


def model_problem(proposal):
    """Why the chosen model can't be used at the proposal's levels, or None."""
    if proposal.any_ai_model:
        if not suitable_models(proposal):
            return "No model is approved for all of these levels. Lower a level, or ask the CIO team."
    elif proposal.ai_model and (missing := proposal.ai_model.shortfalls(proposal)):
        return (
            f"{proposal.ai_model} isn't approved at the level needed for {', '.join(missing)}. "
            "Choose another model, or ask the CIO team."
        )
    return None


def check_complete(proposal):
    required = dict(REQUIRED_TO_SUBMIT)
    if proposal.audience == Proposal.Audience.EXTERNAL:
        required.update(REQUIRED_IF_EXTERNAL)
    errors = {
        field: [message]
        for field, message in required.items()
        if getattr(proposal, field) is None or not str(getattr(proposal, field)).strip()
    }
    if proposal.uses_personal_data is False and (proposal.uses_pii or proposal.uses_phi):
        errors["uses_personal_data"] = ["PII and PHI are personal data, so this should be Yes."]
    if not proposal.benefits.exists():
        errors["benefits"] = ["Add at least one benefit."]
    if proposal.ai_model_id is None and not proposal.any_ai_model:
        errors["ai_model"] = ["Choose an approved model, or say any approved model will do."]
    elif problem := model_problem(proposal):
        errors["ai_model"] = [problem]
    has_sources = proposal.data_sources.exists()
    if not has_sources and not proposal.no_data_sources:
        errors["data_sources"] = ["Add the data the AI will use, or confirm it uses none."]
    if has_sources and proposal.no_data_sources:
        errors["data_sources"] = ["You listed data sources but also said the AI uses none. Choose one."]
    if errors:
        raise ValidationError(errors)


def check_team(proposal, members):
    """`members` is a list of (user, role) pairs for a team that is ready to work."""
    roles = [role for _, role in members]
    problems = []
    if roles.count(Role.ACCOUNTABLE) != 1:
        problems.append("Choose exactly one Accountable person.")
    if Role.RESPONSIBLE not in roles:
        problems.append("Choose at least one Responsible person.")
    current = set(User.objects.members(proposal.organization_id).values_list("pk", flat=True))
    inactive = [user.full_name for user, _ in members if user.pk not in current]
    if inactive:
        problems.append(f"No longer active, please replace: {', '.join(inactive)}.")
    if problems:
        raise ValidationError({"team": problems})


def check_team_shape(proposal, members):
    """Rules that apply even to a team that is still being put together."""
    ids = [user.pk for user, _ in members]
    if len(ids) != len(set(ids)):
        raise ValidationError({"team": ["Each person can have only one role."]})
    if proposal.proposer_id in ids:
        raise ValidationError({"team": ["The proposer cannot be on their own review team."]})
