from django.conf import settings

from accounts.models import User
from notifications.services import queue_email

from .models import TeamMember

Role = TeamMember.Role

ROLE_INSTRUCTIONS = {
    Role.RESPONSIBLE: "Please read the proposal, edit it if needed, and submit your review.",
    Role.ACCOUNTABLE: "You make the final decision. We will email you when the reviews are in.",
    Role.CONSULTED: "Please read the proposal and submit your review.",
    Role.INFORMED: "You don't need to do anything. We will email you the outcome.",
}


def _send(user, proposal, subject, text):
    organization = proposal.organization_id
    # Someone who has left the organization must not be sent anything more from it.
    if not User.objects.members(organization).filter(pk=user.pk).exists():
        return
    queue_email(
        user,
        f"[{proposal.reference}] {subject}",
        f"Hello {user.full_name},\n\n{text}\n\n"
        f"{proposal.reference}: {proposal.title}\n"
        f"Application: {proposal.application}\n"
        f"Organization: {proposal.organization}\n"
        f"{settings.FRONTEND_URL}/o/{organization}/proposals/{proposal.pk}",
    )


def _everyone(proposal, exclude):
    people = {proposal.proposer_id: proposal.proposer}
    people.update({m.user_id: m.user for m in proposal.team.select_related("user")})
    people.pop(exclude.pk, None)
    return people.values()


def _managers(proposal):
    return set(User.objects.managers(proposal.organization_id).values_list("pk", flat=True))


def team_needs_confirming(proposal, admins):
    for admin in admins:
        _send(
            admin, proposal, "Confirm the RACI team",
            f"{proposal.proposer.full_name} submitted a proposal. "
            "Please check the suggested RACI team and confirm or change it.",
        )


def assigned(proposal, members):
    for user, role in members:
        _send(
            user, proposal, f"You are {Role(role).label} for an AI proposal",
            f"You have been assigned as {Role(role).label} for this proposal. {ROLE_INSTRUCTIONS[role]}",
        )


def new_version(proposal, reviewers, editor):
    for user in reviewers:
        if user.pk != editor.pk:
            _send(
                user, proposal, f"Version {proposal.version} needs your review",
                f"{editor.full_name} changed the proposal, so earlier reviews no longer count. "
                f"Please review version {proposal.version}.",
            )


def ready_to_decide(proposal):
    for member in proposal.team.select_related("user").filter(role=Role.ACCOUNTABLE):
        _send(
            member.user, proposal, "Ready for your decision",
            "All reviews are in. Please approve, reject or request changes.",
        )


def decided(proposal, decision):
    text = f"{decision.user.full_name} made a decision: {decision.get_outcome_display().lower()}."
    if decision.comment:
        text += f"\n\n{decision.comment}"
    excluded = proposal.data_sources.filter(approved=False)
    if decision.outcome == decision.Outcome.APPROVED and excluded:
        text += "\n\nThese data sources were not approved and must not be used:\n" + "\n".join(
            f"- {s.name} ({s.location}): {s.decision_note}" for s in excluded
        )
    people = _everyone(proposal, exclude=decision.user)
    if proposal.team_confirmed_at is None:  # the suggested team has not been told about it yet
        people = [proposal.proposer]
    for user in people:
        extra = ""
        if decision.outcome == decision.Outcome.CHANGES_REQUESTED and user.pk == proposal.proposer_id:
            extra = "\n\nPlease update the proposal and submit it again."
        _send(user, proposal, decision.get_outcome_display(), text + extra)


def withdrawn(proposal):
    for user in _everyone(proposal, exclude=proposal.proposer):
        _send(
            user, proposal, "Withdrawn",
            f"{proposal.proposer.full_name} withdrew this proposal. You don't need to do anything.",
        )


def commented(proposal, author, body, thread=None):
    """Tell whoever should answer. `thread` lists the people in the conversation being replied to."""
    team = proposal.team.select_related("user") if proposal.team_confirmed_at else []
    contributors = {m.user_id: m.user for m in team if m.role != Role.INFORMED}
    contributors[proposal.proposer_id] = proposal.proposer
    if thread is None:
        # The proposer speaks to the whole team; everyone else speaks to the proposer.
        people = dict(contributors) if author.pk == proposal.proposer_id else {}
    else:
        # Someone who has since left the team should not be sent its discussion.
        managers = _managers(proposal)
        people = {u.pk: u for u in thread if u.pk in contributors or u.pk in managers}
    people[proposal.proposer_id] = proposal.proposer
    people.pop(author.pk, None)
    subject, verb = ("New comment", "commented") if thread is None else ("New reply", "replied")
    for user in people.values():
        _send(user, proposal, subject, f"{author.full_name} {verb}:\n\n{body}")


def comment_status_changed(proposal, actor, point, action, note, thread):
    """Tell the people in a comment's thread. Reopening also tells those who answer comments."""
    team = proposal.team.select_related("user") if proposal.team_confirmed_at else []
    contributors = {m.user_id: m.user for m in team if m.role != Role.INFORMED}
    contributors[proposal.proposer_id] = proposal.proposer
    managers = _managers(proposal)
    people = {u.pk: u for u in thread if u.pk in contributors or u.pk in managers}
    if action == "reopened":
        people[proposal.proposer_id] = proposal.proposer
        people.update({m.user_id: m.user for m in team if m.role == Role.RESPONSIBLE})
    people.pop(actor.pk, None)
    note = f"\n\nTheir note:\n{note}" if note else ""
    for user in people.values():
        if point.user_id == actor.pk:
            whose = "their own"
        else:
            whose = "your" if point.user_id == user.pk else f"{point.user.full_name}'s"
        _send(user, proposal, f"Comment {action}", f"{actor.full_name} {action} {whose} comment:\n\n{point.body}{note}")


def stage_reached(proposal, actor, reference, note):
    """Progress after approval goes to everyone on the proposal."""
    text = f"{actor.full_name} reported: {proposal.get_status_display()}."
    if reference:
        text += f"\nCode: {reference}"
    if note:
        text += f"\n\n{note}"
    for user in _everyone(proposal, exclude=actor):
        _send(user, proposal, proposal.get_status_display(), text)
