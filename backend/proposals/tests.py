from django.core import mail
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import Department, Membership, Organization, User
from audit.models import AppendOnlyError, AuditEvent
from notifications.models import OutgoingEmail
from notifications.services import send_next

from .models import AIModel, AIVendor, Application, Category, Comment, DataSource, Proposal


def make_member(organization, email, name, **roles):
    user = User.objects.create_user(email, name)
    Membership.objects.create(organization=organization, user=user, **roles)
    return user


class WorkflowTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org = Organization.objects.create(name="Acme")
        cls.department = Department.objects.create(organization=cls.org, name="Finance")
        cls.category = Category.objects.create(organization=cls.org, name="Document processing")
        cls.app = Application.objects.create(organization=cls.org, name="SAP Invoicing", is_verified=True)
        cls.vendor = AIVendor.objects.create(organization=cls.org, name="Anthropic")
        cls.model = AIModel.objects.create(
            vendor=cls.vendor, name="Claude Sonnet 5.5", **dict.fromkeys(AIModel.CONTENT_RISKS, "high")
        )
        names = ["proposer", "responsible", "accountable", "consulted", "informed", "outsider", "admin"]
        for name in names:
            user = make_member(cls.org, f"{name}@example.com", name.title(), is_manager=name == "admin")
            setattr(cls, name, user)
        cls.system_admin = make_member(cls.org, "sys@example.com", "System", is_admin=True)

    def as_(self, user, organization=None):
        client = APIClient()
        client.force_authenticate(user)
        client.credentials(HTTP_X_ORGANIZATION=str((organization or self.org).pk))
        return client

    def team(self):
        return [
            {"user": self.responsible.pk, "role": "R"},
            {"user": self.accountable.pk, "role": "A"},
            {"user": self.consulted.pk, "role": "C"},
            {"user": self.informed.pk, "role": "I"},
        ]

    def payload(self, **extra):
        return {
            "title": "Invoice matching", "application": self.app.pk, "department": self.department.pk,
            "category": self.category.pk, "audience": "internal", "use_case": "Match invoices",
            "ai_approach": "LLM extraction", "implementation_weeks": 12, "upfront_cost": 60000,
            "ai_cost": 500, "ai_cost_period": "monthly", "risk_level": 2,
            "data_sensitivity": "confidential", "uses_personal_data": False, "ai_model": self.model.pk,
            "uses_pii": False, "uses_financial_data": True, "uses_phi": False,
            "hate_sensitivity": "medium", "sexual_sensitivity": "medium",
            "self_harm_sensitivity": "high", "violence_sensitivity": "off",
            "security_risks": "Data leakage", "mitigations": "Redaction", "human_oversight": "Clerk approves",
            "people_affected": "AP clerks",
            "benefits": [{"kind": "cost", "description": "Fewer hours", "annual_value": 126000}],
            "data_sources": [
                {"kind": "database", "name": "AP tables", "location": "sap-db / FIN", "purpose": "Match",
                 "data_sensitivity": "confidential"},
                {"kind": "sharepoint_folder", "name": "Invoices", "purpose": "Read PDFs",
                 "location": "https://example.sharepoint.com/sites/fin/Invoices", "data_sensitivity": "internal"},
            ],
            "team": self.team(), **extra,
        }

    def call(self, user, pk, path, data=None, method="post", expect=200):
        url = f"/api/proposals/{pk}" + (f"/{path}" if path else "")
        response = getattr(self.as_(user), method)(url, data or {}, format="json")
        self.assertEqual(response.status_code, expect, getattr(response, "data", None))
        return response.data

    def draft(self, **extra):
        response = self.as_(self.proposer).post("/api/proposals", self.payload(**extra), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data["id"]

    def in_review(self):
        pk = self.draft()
        self.call(self.proposer, pk, "submit")
        self.call(self.admin, pk, "team", {"team": self.team(), "confirm": True}, "put")
        OutgoingEmail.objects.all().delete()
        return pk

    def review(self, user, pk, version=1, expect=200, **extra):
        data = {"version": version, "recommendation": "support", **extra}
        return self.call(user, pk, "review", data, expect=expect)

    def decide(self, user, pk, outcome, version=1, comment="Because", expect=200, sources=None):
        data = {"version": version, "outcome": outcome, "comment": comment}
        if outcome == "approved":
            data["data_sources"] = sources if sources is not None else [
                {"id": s.pk, "approved": True} for s in DataSource.objects.filter(proposal_id=pk)
            ]
        return self.call(user, pk, "decision", data, expect=expect)

    def edit(self, user, pk, expect=200, **changes):
        revision = Proposal.objects.get(pk=pk).revision
        return self.call(user, pk, "", {"revision": revision, **changes}, "patch", expect)

    def emailed(self):
        return sorted(OutgoingEmail.objects.values_list("recipient__full_name", flat=True))

    def my_actions(self, user):
        return [a["kind"] for a in self.as_(user).get("/api/my-actions").data]


class WorkflowTests(WorkflowTestCase):
    def test_full_path_to_approval(self):
        pk = self.draft()
        self.assertEqual(self.emailed(), [])
        data = self.call(self.proposer, pk, "submit")
        self.assertEqual((data["status"], data["version"]), ("submitted", 1))
        self.assertEqual(self.emailed(), ["Admin"])
        self.assertEqual(self.my_actions(self.admin), ["confirm_team"])
        self.assertEqual(self.my_actions(self.responsible), [])

        OutgoingEmail.objects.all().delete()
        data = self.call(self.admin, pk, "team", {"team": self.team(), "confirm": True}, "put")
        self.assertEqual(data["status"], "in_review")
        self.assertEqual(self.emailed(), ["Accountable", "Consulted", "Informed", "Responsible"])
        self.assertEqual(self.my_actions(self.responsible), ["review"])
        self.assertEqual(self.my_actions(self.accountable), [])

        OutgoingEmail.objects.all().delete()
        self.decide(self.accountable, pk, "approved", expect=403)  # reviews are missing
        self.review(self.responsible, pk)
        self.assertEqual(self.emailed(), [])
        self.review(self.consulted, pk, recommendation="concerns", comment="Check retention")
        self.assertEqual(self.emailed(), ["Accountable"])
        self.assertEqual(self.my_actions(self.accountable), ["decide"])

        OutgoingEmail.objects.all().delete()
        data = self.decide(self.accountable, pk, "approved", comment="")
        self.assertEqual(data["status"], "approved")
        self.assertEqual(self.emailed(), ["Consulted", "Informed", "Proposer", "Responsible"])
        self.assertFalse(any(data["can"][k] for k in ("edit", "edit_team", "approve", "withdraw")))
        self.edit(self.proposer, pk, expect=403, use_case="Changed")

        actions = [e["action"] for e in self.call(self.informed, pk, "history", method="get")]
        self.assertEqual(actions, [
            "decision.approved", "review.submitted", "review.submitted", "team.confirmed",
            "proposal.submitted", "proposal.created",
        ])

    def test_significant_edit_resets_reviews_and_minor_edit_does_not(self):
        pk = self.in_review()
        self.review(self.consulted, pk)
        data = self.edit(self.responsible, pk, title="Better title")
        self.assertEqual((data["version"], data["waiting_for"]), (1, ["Responsible"]))
        data = self.edit(self.responsible, pk, upfront_cost=90000)
        self.assertEqual((data["version"], data["waiting_for"]), (2, ["Responsible", "Consulted"]))
        self.assertEqual(self.emailed(), ["Consulted"])
        event = AuditEvent.objects.filter(action="proposal.edited").first()
        self.assertEqual(event.changes, {"upfront_cost": {"from": "60000.00", "to": "90000.00"}})
        self.review(self.consulted, pk, version=1, expect=409)  # reviewed an out-of-date version

    def test_changes_requested_then_resubmitted_skips_team_confirmation(self):
        pk = self.in_review()
        self.decide(self.accountable, pk, "changes_requested", comment="", expect=400)
        self.decide(self.accountable, pk, "changes_requested")
        self.assertEqual(self.my_actions(self.proposer), ["revise"])
        self.edit(self.proposer, pk, use_case="Clearer")
        data = self.call(self.proposer, pk, "submit")
        self.assertEqual((data["status"], data["version"]), ("in_review", 2))
        self.assertEqual(len(data["waiting_for"]), 2)

    def test_admin_can_return_a_submission_before_confirming(self):
        pk = self.draft()
        self.call(self.proposer, pk, "submit")
        OutgoingEmail.objects.all().delete()
        self.decide(self.admin, pk, "approved", expect=403)
        self.decide(self.admin, pk, "changes_requested")
        self.assertEqual(self.emailed(), ["Proposer"])
        self.assertEqual(self.call(self.proposer, pk, "submit")["status"], "submitted")

    def test_replacing_people_during_review(self):
        pk = self.in_review()
        self.review(self.responsible, pk)
        team = [m for m in self.team() if m["role"] != "C"]
        self.call(self.proposer, pk, "team", {"team": team}, "put", expect=403)
        self.call(self.admin, pk, "team", {"team": team}, "put")
        self.assertEqual(self.emailed(), ["Accountable"])  # nothing left to wait for
        OutgoingEmail.objects.all().delete()
        team = [m if m["role"] != "A" else {"user": self.outsider.pk, "role": "A"} for m in team]
        self.call(self.admin, pk, "team", {"team": team}, "put")
        self.assertEqual(self.emailed(), ["Outsider", "Outsider"])  # assigned, and ready to decide
        self.decide(self.accountable, pk, "approved", expect=404)  # no longer on the team
        self.decide(self.outsider, pk, "approved")

    def test_roles_are_enforced(self):
        pk = self.in_review()
        for user in (self.proposer, self.informed, self.admin, self.accountable):
            self.review(user, pk, expect=403)
        for user in (self.proposer, self.informed, self.admin, self.responsible):
            self.decide(user, pk, "rejected", expect=403)
        self.call(self.informed, pk, "comment", {"body": "Hi"}, expect=403)
        for user in (self.consulted, self.accountable, self.admin):
            self.edit(user, pk, expect=403, title="Nope")
        self.call(self.responsible, pk, "withdraw", expect=403)
        self.call(self.proposer, pk, "withdraw")

    def test_team_rules(self):
        with_proposer = self.team() + [{"user": self.proposer.pk, "role": "I"}]
        response = self.as_(self.proposer).post(
            "/api/proposals", self.payload(team=with_proposer), format="json"
        )
        self.assertIn("team", response.data["fields"])
        pk = self.draft(team=self.team()[:1])
        self.assertIn("team", self.call(self.proposer, pk, "submit", expect=400)["fields"])

    def test_incomplete_drafts_can_be_saved_but_not_submitted(self):
        response = self.as_(self.proposer).post(
            "/api/proposals", {"title": "Idea", "application": self.app.pk}, format="json"
        )
        self.assertEqual(response.status_code, 201, response.data)
        fields = self.call(self.proposer, response.data["id"], "submit", expect=400)["fields"]
        self.assertIn("use_case", fields)
        self.assertIn("benefits", fields)
        self.assertNotIn("external_disclosure", fields)
        pk = self.draft(audience="external")
        self.assertIn("external_disclosure", self.call(self.proposer, pk, "submit", expect=400)["fields"])

    def test_submitted_proposal_cannot_be_emptied(self):
        pk = self.in_review()
        self.assertIn("use_case", self.edit(self.proposer, pk, expect=400, use_case=" ")["fields"])
        self.assertEqual(Proposal.objects.get(pk=pk).version, 1)

    def test_patch_with_partial_nested_items_is_rejected(self):
        pk = self.draft()
        self.edit(self.proposer, pk, expect=400, benefits=[{"kind": "cost"}])
        self.edit(self.proposer, pk, expect=400, team=[{"role": "R"}])

    def test_stale_edit_is_refused(self):
        pk = self.draft()
        self.call(self.proposer, pk, "", {"revision": 0, "title": "Old"}, "patch", expect=409)

    def assert_sees(self, pk, people):
        everyone = [self.proposer, self.responsible, self.accountable, self.consulted, self.informed,
                    self.outsider, self.admin, self.system_admin]
        for user in everyone:
            sees = user in people
            self.call(user, pk, "", method="get", expect=200 if sees else 404)
            self.call(user, pk, "history", method="get", expect=200 if sees else 404)
            self.assertEqual(self.as_(user).get("/api/proposals").data["count"], int(sees), user)

    def test_who_can_see_a_proposal(self):
        pk = self.draft()
        self.assert_sees(pk, [self.proposer])
        self.assertEqual(self.as_(self.admin).get("/api/audit").data["count"], 0)
        self.call(self.proposer, pk, "submit")
        admins = [self.admin, self.system_admin]
        self.assert_sees(pk, [self.proposer, *admins])  # the team is only a suggestion so far
        self.assertEqual(self.as_(self.admin).get("/api/audit").data["count"], 2)
        self.call(self.admin, pk, "team", {"team": self.team(), "confirm": True}, "put")
        team = [self.responsible, self.accountable, self.consulted, self.informed]
        self.assert_sees(pk, [self.proposer, *admins, *team])
        for path, data in [("comment", {"body": "x"}), ("submit", {}), ("withdraw", {})]:
            self.call(self.outsider, pk, path, data, expect=404)
        self.call(self.admin, pk, "team", {"team": self.team()[:3]}, "put")
        self.assert_sees(pk, [self.proposer, *admins, *team[:3]])

    def test_proposer_can_respond_to_reviewers(self):
        pk = self.in_review()
        data = self.review(self.consulted, pk, recommendation="concerns", comment="Where is data kept?")
        review = data["reviews"][0]["id"]
        reply = {"body": "In our region.", "reply_to": {"kind": "review", "id": review}}
        data = self.call(self.proposer, pk, "comment", reply)
        self.assertEqual(data["comments"][0]["review"], review)
        self.assertEqual(self.emailed(), ["Consulted"])

        OutgoingEmail.objects.all().delete()
        self.call(self.responsible, pk, "comment", reply)
        self.assertEqual(self.emailed(), ["Consulted", "Proposer"])

        OutgoingEmail.objects.all().delete()
        self.call(self.proposer, pk, "comment", {"body": "Any other questions?"})
        self.assertEqual(self.emailed(), ["Accountable", "Consulted", "Responsible"])

        other = self.in_review()
        self.call(self.proposer, other, "comment", reply, expect=400)  # belongs to another proposal
        nested = {"body": "x", "reply_to": {"kind": "comment", "id": data["comments"][0]["id"]}}
        self.call(self.proposer, pk, "comment", nested, expect=400)

    def test_governance_admin_can_confirm_their_own_proposal(self):
        pk = self.as_(self.admin).post("/api/proposals", self.payload(), format="json").data["id"]
        self.call(self.admin, pk, "submit")
        data = self.call(self.admin, pk, "team", {"team": self.team(), "confirm": True}, "put")
        self.assertEqual(data["status"], "in_review")
        self.review(self.admin, pk, expect=403)
        self.decide(self.admin, pk, "approved", expect=403)

    def test_costs(self):
        data = self.call(self.proposer, self.draft(), "", method="get")
        self.assertEqual(float(data["annual_ai_cost"]), 6000)
        self.assertEqual(float(data["first_year_cost"]), 66000)
        self.assertEqual(data["payback_months"], 6.0)
        self.assertEqual(Proposal(ai_cost=10, ai_cost_period="daily").annual_ai_cost, 3650)
        self.assertEqual(Proposal(ai_cost=10, ai_cost_period="weekly").annual_ai_cost, 520)

    def test_search_filter_sort(self):
        first = self.draft()
        second = self.draft(title="Chat assistant", audience="external", upfront_cost=10)
        client = self.as_(self.proposer)

        def ids(query):
            response = client.get(f"/api/proposals?{query}")
            self.assertEqual(response.status_code, 200, response.data)
            return [p["id"] for p in response.data["results"]]

        self.assertEqual(ids("audience=external"), [second])
        self.assertEqual(ids("search=invoice matching"), [first])
        self.assertEqual(ids(f"search=AI-{second:04d}"), [second])
        self.assertEqual(ids("ordering=first_year_cost"), [second, first])
        self.assertEqual(ids(f"department={self.department.pk}&category={self.category.pk}&ordering=id"),
                         [first, second])
        self.assertEqual(ids("involvement=team"), [])

    def test_applications(self):
        data = {"name": "New CRM", "kind": "system", "is_verified": True}
        response = self.as_(self.proposer).post("/api/applications", data, format="json")
        self.assertEqual((response.status_code, response.data["is_verified"]), (201, False))
        url = f"/api/applications/{response.data['id']}"
        self.assertEqual(self.as_(self.proposer).patch(url, {"is_verified": True}).status_code, 403)
        self.assertEqual(
            self.as_(self.admin).patch(url, {"is_verified": True}, format="json").status_code, 200
        )


class ApplicationTests(WorkflowTestCase):
    def totals(self, user):
        data = self.as_(user).get(f"/api/applications/{self.app.pk}").data
        listed = next(a for a in self.as_(user).get("/api/applications").data if a["id"] == self.app.pk)
        self.assertEqual(data, listed)
        return tuple(data[k] for k in ["proposal_count", "in_progress_count", "approved_count", "approved_cost"])

    def test_one_application_has_separately_approved_use_cases(self):
        first = self.in_review()
        second = self.in_review()
        self.draft()
        self.review(self.responsible, first)
        self.review(self.consulted, first)
        self.decide(self.accountable, first, "approved")
        self.assertEqual(Proposal.objects.get(pk=second).status, "in_review")
        self.assertEqual(self.totals(self.proposer), (3, 1, 1, 66000))
        # Totals never count what someone may not see: here, another person's draft, then everything.
        self.assertEqual(self.totals(self.admin), (2, 1, 1, 66000))
        self.assertEqual(self.totals(self.responsible), (2, 1, 1, 66000))
        self.assertEqual(self.totals(self.outsider), (0, 0, 0, 0))
        listed = self.as_(self.admin).get(f"/api/proposals?application={self.app.pk}").data["results"]
        self.assertEqual({p["id"] for p in listed}, {first, second})

    def test_a_proposal_must_be_for_an_active_application(self):
        api = self.as_(self.proposer)
        missing = self.payload()
        del missing["application"]
        for body in [missing, self.payload(application=None)]:
            self.assertIn("application", api.post("/api/proposals", body, format="json").data["fields"])
        pk = self.draft()
        self.edit(self.proposer, pk, application=None, expect=400)
        Application.objects.update(is_active=False)
        self.assertIn("application", api.post("/api/proposals", self.payload(), format="json").data["fields"])

    def test_older_drafts_without_an_application_can_still_be_edited(self):
        pk = self.draft()
        Proposal.objects.filter(pk=pk).update(application=None)
        self.edit(self.proposer, pk, application=None, title="Still a draft")
        self.assertIn("application", self.call(self.proposer, pk, "submit", expect=400)["fields"])


class RiskProfileTests(WorkflowTestCase):
    DECLARATIONS = ["uses_personal_data", "uses_pii", "uses_financial_data", "uses_phi"]
    LEVELS = ["hate_sensitivity", "sexual_sensitivity", "self_harm_sensitivity", "violence_sensitivity"]

    def test_every_declaration_and_level_must_be_answered(self):
        blank = {**dict.fromkeys(self.DECLARATIONS), **dict.fromkeys(self.LEVELS, "")}
        pk = self.draft(**blank)
        fields = self.call(self.proposer, pk, "submit", expect=400)["fields"]
        self.assertEqual(set(fields), set(blank))
        # "No" and "Off" are answers.
        self.edit(self.proposer, pk, **dict.fromkeys(self.DECLARATIONS, False), **dict.fromkeys(self.LEVELS, "off"))
        self.call(self.proposer, pk, "submit")

    def test_pii_or_phi_contradicts_no_personal_data(self):
        for field in ["uses_pii", "uses_phi"]:
            pk = self.draft(**{field: True})
            fields = self.call(self.proposer, pk, "submit", expect=400)["fields"]
            self.assertEqual(set(fields), {"uses_personal_data"})
            self.edit(self.proposer, pk, uses_personal_data=True)
            self.call(self.proposer, pk, "submit")

    def test_unknown_level_is_refused(self):
        response = self.as_(self.proposer).post(
            "/api/proposals", self.payload(hate_sensitivity="extreme"), format="json"
        )
        self.assertIn("hate_sensitivity", response.data["fields"])

    def test_changes_during_review_are_recorded_and_reviewed_again(self):
        pk = self.in_review()
        self.review(self.responsible, pk)
        data = self.edit(self.proposer, pk, uses_financial_data=False, violence_sensitivity="high")
        self.assertEqual((data["version"], len(data["waiting_for"])), (2, 2))
        changes = AuditEvent.objects.filter(proposal_id=pk, action="proposal.edited").latest("id").changes
        self.assertEqual(changes["uses_financial_data"], {"from": True, "to": False})
        self.assertEqual(changes["violence_sensitivity"], {"from": "off", "to": "high"})


class ModelLevelTests(WorkflowTestCase):
    """The proposal in payload() needs medium, medium, high and off."""

    def set_levels(self, **levels):
        AIModel.objects.filter(pk=self.model.pk).update(**levels)

    def problem(self, pk):
        fields = self.call(self.proposer, pk, "submit", expect=400)["fields"]
        self.assertEqual(set(fields), {"ai_model"})
        return str(fields["ai_model"])

    def test_model_must_be_approved_for_each_level(self):
        pk = self.draft()
        self.set_levels(self_harm_sensitivity="medium")
        self.assertIn("needed for self-harm.", self.problem(pk))
        self.set_levels(self_harm_sensitivity="high", hate_sensitivity="medium", violence_sensitivity="off")
        self.call(self.proposer, pk, "submit")

    def test_untested_model_is_refused_even_when_the_level_is_off(self):
        self.set_levels(violence_sensitivity="")
        self.assertIn("needed for violence.", self.problem(self.draft()))

    def test_any_model_needs_one_available_model_that_qualifies(self):
        AIModel.objects.create(vendor=self.vendor, name="Untested")
        pk = self.draft(ai_model=None, any_ai_model=True)
        shown = self.call(self.proposer, pk, "", method="get")["suitable_models"]
        self.assertEqual(shown, ["Anthropic Claude Sonnet 5.5"])
        self.set_levels(is_active=False)
        self.assertIn("No model is approved", self.problem(pk))

    def test_approval_is_blocked_if_the_model_no_longer_qualifies(self):
        pk = self.in_review()
        self.review(self.responsible, pk)
        self.review(self.consulted, pk)
        self.set_levels(hate_sensitivity="low")
        self.assertIn("hate", self.call(self.accountable, pk, "", method="get")["model_problem"])
        self.decide(self.accountable, pk, "approved", expect=409)
        self.set_levels(hate_sensitivity="high")
        self.decide(self.accountable, pk, "approved")

    def test_only_the_cio_team_sets_levels_and_it_is_recorded(self):
        cio = make_member(self.org, "cio@example.com", "CIO", is_cio=True)
        url, body = f"/api/ai-models/{self.model.pk}", {"hate_sensitivity": "low"}
        self.assertEqual(self.as_(self.admin).patch(url, body, format="json").status_code, 403)
        self.assertEqual(self.as_(cio).patch(url, body, format="json").status_code, 200)
        event = AuditEvent.objects.get(action="ai_model.changed")
        self.assertEqual(event.changes, {"hate_sensitivity": {"from": "high", "to": "low"}})


class DataSourceAndModelTests(WorkflowTestCase):
    def test_submission_needs_a_model_choice_and_data_sources(self):
        pk = self.draft(ai_model=None, data_sources=[])
        fields = self.call(self.proposer, pk, "submit", expect=400)["fields"]
        self.assertEqual(set(fields), {"ai_model", "data_sources"})
        data = self.edit(self.proposer, pk, any_ai_model=True, no_data_sources=True)
        self.assertEqual((data["ai_model"], data["any_ai_model"]), (None, True))
        self.call(self.proposer, pk, "submit")

    def test_choosing_any_model_clears_the_specific_one(self):
        pk = self.draft()
        self.assertIsNone(self.edit(self.proposer, pk, any_ai_model=True)["ai_model"])

    def test_retired_models_cannot_be_newly_chosen_but_stay_on_proposals(self):
        pk = self.draft()
        self.model.is_active = False
        self.model.save()
        self.edit(self.proposer, pk, title="Still fine", ai_model=self.model.pk)
        response = self.as_(self.proposer).post("/api/proposals", self.payload(), format="json")
        self.assertIn("ai_model", response.data["fields"])

    def test_data_source_locations_are_checked(self):
        for location, kind in [("example.sharepoint.com/sites/x", "sharepoint_site"),
                               ("Server=db;Password=hunter2", "database")]:
            source = {"kind": kind, "name": "X", "location": location, "purpose": "p", "data_sensitivity": "public"}
            response = self.as_(self.proposer).post(
                "/api/proposals", self.payload(data_sources=[source]), format="json"
            )
            self.assertIn("data_sources", response.data["fields"], location)

    def test_accountable_approves_or_excludes_each_data_source(self):
        pk = self.in_review()
        self.review(self.responsible, pk)
        self.review(self.consulted, pk)
        first, second = DataSource.objects.filter(proposal_id=pk)
        self.decide(self.accountable, pk, "approved", sources=[{"id": first.pk, "approved": True}], expect=409)
        excluded = [{"id": first.pk, "approved": True}, {"id": second.pk, "approved": False}]
        self.decide(self.accountable, pk, "approved", sources=excluded, expect=400)  # needs a reason
        excluded[1]["note"] = "Contains HR data"
        self.decide(self.accountable, pk, "approved", sources=excluded)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.approved, second.approved, second.decision_note), (True, False, "Contains HR data"))
        email = OutgoingEmail.objects.get(recipient=self.proposer)
        self.assertIn("Invoices (https://example.sharepoint.com/sites/fin/Invoices): Contains HR data", email.body)
        event = AuditEvent.objects.get(action="decision.approved")
        self.assertEqual(len(event.changes["data_sources"]["to"]), 2)

    def test_changing_data_sources_during_review_needs_a_new_review(self):
        pk = self.in_review()
        self.review(self.consulted, pk)
        data = self.edit(self.responsible, pk, data_sources=self.payload()["data_sources"][:1])
        self.assertEqual(data["version"], 2)

    def test_only_the_cio_team_manages_models(self):
        cio = make_member(self.org, "cio@example.com", "CIO", is_cio=True)
        body = {"vendor": self.vendor.pk, "name": "Claude Opus 5.5"}
        self.assertEqual(self.as_(self.admin).post("/api/ai-models", body, format="json").status_code, 403)
        self.assertEqual(self.as_(cio).post("/api/ai-models", body, format="json").status_code, 201)
        self.assertEqual(self.as_(cio).post("/api/ai-models", body, format="json").status_code, 400)  # duplicate
        self.assertEqual(self.as_(self.proposer).get("/api/ai-models").status_code, 200)
        self.assertTrue(AuditEvent.objects.filter(action="ai_model.added").exists())


class CommentThreadTests(WorkflowTestCase):
    def add(self, user, pk, body="Check the hourly rate", **extra):
        data = self.call(user, pk, "comment", {"body": body, **extra})
        return data["comments"][-1]

    def mark(self, user, pk, comment, action, note="", expect=200):
        data = {"comment": comment["id"], "action": action, "note": note}
        return self.call(user, pk, "comment-status", data, expect=expect)

    def status(self, comment):
        return Comment.objects.get(pk=comment["id"]).status

    def test_comment_stays_open_until_answered(self):
        pk = self.in_review()
        point = self.add(self.consulted, pk, section="budget")
        self.assertEqual((point["status"], point["section"], point["version"]), ("open", "budget", 1))
        rows = self.as_(self.proposer).get("/api/proposals").data["results"]
        self.assertEqual(rows[0]["open_comments"], 1)
        self.assertIn("answer_comments", self.my_actions(self.proposer))
        self.assertIn("answer_comments", self.my_actions(self.responsible))
        self.assertNotIn("answer_comments", self.my_actions(self.consulted))

        mine = self.call(self.proposer, pk, "", method="get")["comments"][0]["can"]
        self.assertEqual(mine, {"resolve": True, "reject": True, "reopen": False})
        theirs = self.call(self.accountable, pk, "", method="get")["comments"][0]["can"]
        self.assertEqual(theirs, {"resolve": False, "reject": False, "reopen": False})

    def test_reject_needs_a_reason_and_can_be_reopened(self):
        pk = self.in_review()
        point = self.add(self.consulted, pk)
        OutgoingEmail.objects.all().delete()
        self.mark(self.proposer, pk, point, "rejected", expect=400)
        data = self.mark(self.proposer, pk, point, "rejected", note="The rate is set by HR")
        self.assertEqual(self.status(point), "rejected")
        reply = data["comments"][-1]
        self.assertEqual((reply["parent"], reply["action"], reply["body"]), (point["id"], "rejected", "The rate is set by HR"))
        self.assertEqual(self.emailed(), ["Consulted"])
        self.assertIn("Proposer rejected your comment", OutgoingEmail.objects.get().body)
        event = AuditEvent.objects.filter(action="comment.rejected").get()
        self.assertEqual(event.changes["status"], {"from": "Open", "to": "Rejected"})
        self.assertNotIn("answer_comments", self.my_actions(self.proposer))

        OutgoingEmail.objects.all().delete()
        self.mark(self.consulted, pk, point, "reopened", note="HR says otherwise")
        self.assertEqual(self.status(point), "open")
        self.assertEqual(self.emailed(), ["Proposer", "Responsible"])
        self.mark(self.responsible, pk, point, "resolved")
        self.assertEqual(self.status(point), "resolved")
        self.mark(self.proposer, pk, point, "resolved", expect=409)  # someone already did

    def test_who_may_answer_a_comment(self):
        pk = self.in_review()
        point = self.add(self.consulted, pk)
        for user in (self.accountable, self.informed, self.admin):
            self.mark(user, pk, point, "resolved", expect=403)
        self.mark(self.outsider, pk, point, "resolved", expect=404)
        self.mark(self.consulted, pk, point, "rejected", note="x", expect=403)  # resolve your own instead
        self.mark(self.consulted, pk, point, "resolved")

        reply = self.call(self.proposer, pk, "comment", {"body": "Ok", "reply_to": {"kind": "comment", "id": point["id"]}})
        reply = reply["comments"][-1]
        self.assertEqual((reply["status"], reply["section"]), ("", ""))
        self.mark(self.proposer, pk, reply, "resolved", expect=400)  # replies have no status

    def test_threads_are_kept_once_decided(self):
        pk = self.in_review()
        point = self.add(self.consulted, pk)
        self.review(self.responsible, pk)
        self.review(self.consulted, pk)
        self.decide(self.accountable, pk, "approved")
        self.mark(self.proposer, pk, point, "resolved", expect=403)
        self.assertEqual(self.status(point), "open")


class DeliveryStageTests(WorkflowTestCase):
    def approved(self):
        pk = self.in_review()
        self.review(self.responsible, pk)
        self.review(self.consulted, pk)
        self.decide(self.accountable, pk, "approved")
        OutgoingEmail.objects.all().delete()
        return pk

    def advance(self, user, pk, stage, expect=200, **extra):
        return self.call(user, pk, "stage", {"stage": stage, **extra}, expect=expect)

    def test_stages_in_order_with_what_the_tools_need(self):
        pk = self.approved()
        data = self.call(self.proposer, pk, "", method="get")
        self.assertEqual((data["next_stage"], data["can"]["advance"]), ("development_complete", True))
        for user in (self.accountable, self.consulted, self.informed, self.admin):
            self.advance(user, pk, "development_complete", expect=403, reference="main")
        self.advance(self.proposer, pk, "test_deployed", expect=409)  # stages can't be skipped
        self.advance(self.proposer, pk, "development_complete", expect=400, reference="")
        errors = self.advance(self.proposer, pk, "development_complete", expect=400, reference="main")
        self.assertIn("source_repo_url", errors["fields"])
        self.advance(self.proposer, pk, "development_complete", expect=400, reference="main",
                     source_repo_url="not a repo")
        data = self.advance(self.proposer, pk, "development_complete", reference="PR #42",
                            source_repo_url="git@github.com:company/sap-invoicing.git")
        self.assertEqual(data["status"], "development_complete")
        self.assertEqual(data["application_repos"], ["git@github.com:company/sap-invoicing.git"])
        self.assertEqual(data["milestones"][0]["reference"], "PR #42")
        self.assertEqual(self.emailed(), ["Accountable", "Consulted", "Informed", "Responsible"])
        self.assertTrue(AuditEvent.objects.filter(action="application.updated", target_id=str(self.app.pk)).exists())
        self.assertTrue(AuditEvent.objects.filter(action="proposal.development_complete").exists())

        errors = self.advance(self.responsible, pk, "test_deployed", expect=400)
        self.assertIn("test_deployment_url", errors["fields"])
        self.advance(self.responsible, pk, "test_deployed", note="Deployed to UAT",
                     test_deployment_url="https://invoicing-uat.example.com")
        errors = self.advance(self.responsible, pk, "production_deployed", expect=400)
        self.assertIn("deployment_url", errors["fields"])
        data = self.advance(self.responsible, pk, "production_deployed", deployment_url="https://invoicing.example.com")
        self.assertEqual((data["status"], data["next_stage"], data["can"]["advance"]), ("production_deployed", None, False))
        self.assertEqual([m["stage"] for m in data["milestones"]], ["development_complete", "test_deployed", "production_deployed"])
        self.advance(self.responsible, pk, "production_deployed", expect=403)

        app = self.as_(self.proposer).get(f"/api/applications/{self.app.pk}").data
        self.assertEqual(app["approved_count"], 1)
        self.assertEqual(
            [(d["environment"], d["url"]) for d in app["deployments"]],
            [("test", "https://invoicing-uat.example.com"), ("production", "https://invoicing.example.com")],
        )

    def test_an_existing_repository_is_not_replaced(self):
        self.app.repositories.create(url="https://git.example.com/sap")
        pk = self.approved()
        data = self.advance(self.proposer, pk, "development_complete", reference="v1.2",
                            source_repo_url="https://git.example.com/other")
        self.assertEqual(data["application_repos"], ["https://git.example.com/sap"])

    def test_only_approved_proposals_move_on(self):
        pk = self.in_review()
        self.advance(self.proposer, pk, "development_complete", expect=403, reference="main")

    def test_application_addresses_are_checked(self):
        url = f"/api/applications/{self.app.pk}"

        def patch(**data):
            return self.as_(self.admin).patch(url, data, format="json")

        self.assertEqual(patch(repositories=[{"url": "sap-invoicing"}]).status_code, 400)
        self.assertEqual(patch(repositories=[{"url": ""}]).status_code, 400)
        self.assertEqual(patch(repositories=[{"id": 999999, "url": "https://git.example.com/a"}]).status_code, 400)
        self.assertEqual(patch(deployments=[{"environment": "test", "url": "invoicing"}]).status_code, 400)
        good = patch(
            repositories=[{"url": "https://github.com/company/sap"}, {"url": "https://github.com/company/sap-ui"}],
            deployments=[
                {"environment": "development", "url": "https://dev.sap.example.com"},
                {"environment": "test", "url": "https://qa.sap.example.com"},
                {"environment": "test", "url": "https://uat.sap.example.com"},
            ],
        )
        self.assertEqual(good.status_code, 200, good.data)


class AuditAndEmailTests(WorkflowTestCase):
    def test_audit_log_is_append_only(self):
        self.draft()
        event = AuditEvent.objects.first()
        for attempt in (
            event.save, event.delete, AuditEvent.objects.all().delete,
            lambda: AuditEvent.objects.update(summary="x"),
        ):
            with self.assertRaises(AppendOnlyError):
                attempt()

    def test_audit_log_is_for_admins(self):
        self.assertEqual(self.as_(self.outsider).get("/api/audit").status_code, 403)
        self.assertEqual(self.as_(self.admin).get("/api/audit?search=draft").status_code, 200)

    def test_emails_link_to_the_proposal_and_retry(self):
        pk = self.draft()
        self.call(self.proposer, pk, "submit")
        with self.settings(EMAIL_BACKEND="does.not.Exist"):
            self.assertTrue(send_next())
        email = OutgoingEmail.objects.get()
        self.assertEqual((email.status, email.attempts), ("pending", 1))
        self.assertFalse(send_next())  # waits before trying again
        OutgoingEmail.objects.update(next_attempt_at=email.created_at)
        self.assertTrue(send_next())
        self.assertIn(f"/proposals/{pk}", mail.outbox[0].body)
        self.assertEqual(OutgoingEmail.objects.get().status, "sent")
