"""Nothing belonging to one organization can be read, changed or referred to from another."""

from accounts.models import Department, Membership, Organization
from notifications.models import OutgoingEmail

from .models import AIModel, AIVendor, Application, Category, Proposal
from .tests import WorkflowTestCase, make_member


class TenancyTests(WorkflowTestCase):
    def setUp(self):
        self.other = Organization.objects.create(name="Globex")
        # Holds every role in the other organization, and none here.
        self.stranger = make_member(
            self.other, "stranger@globex.example", "Stranger", is_admin=True, is_manager=True, is_cio=True
        )

    def there(self):
        return self.as_(self.stranger, self.other)

    def test_another_organizations_proposals_cannot_be_read_or_changed(self):
        pk = self.in_review()
        self.assertEqual(self.there().get("/api/proposals").data["count"], 0)
        self.assertEqual(self.there().get("/api/my-actions").data, [])
        self.assertEqual(self.there().get("/api/audit").data["count"], 0)
        self.assertEqual(self.there().get(f"/api/audit?proposal={pk}").data["count"], 0)
        for path in ["", "/history"]:
            self.assertEqual(self.there().get(f"/api/proposals/{pk}{path}").status_code, 404, path)
        for path in ["submit", "review", "decision", "comment", "comment-status", "stage", "withdraw"]:
            response = self.there().post(f"/api/proposals/{pk}/{path}", {}, format="json")
            self.assertEqual(response.status_code, 404, path)
        self.assertEqual(self.there().put(f"/api/proposals/{pk}/team", {}, format="json").status_code, 404)
        self.assertEqual(self.there().patch(f"/api/proposals/{pk}", {}, format="json").status_code, 404)
        # Naming this organization doesn't help someone who isn't in it.
        self.assertEqual(self.as_(self.stranger).get(f"/api/proposals/{pk}").status_code, 403)

    def test_another_organizations_lists_are_not_shown_or_editable(self):
        for url in ["applications", "categories", "departments", "ai-vendors", "ai-models"]:
            self.assertEqual(self.there().get(f"/api/{url}").data, [], url)
        for url, obj in [
            ("applications", self.app), ("categories", self.category), ("departments", self.department),
            ("ai-vendors", self.vendor), ("ai-models", self.model),
        ]:
            response = self.there().patch(f"/api/{url}/{obj.pk}", {"is_active": False}, format="json")
            self.assertEqual(response.status_code, 404, url)
        self.assertEqual(self.there().get(f"/api/applications/{self.app.pk}").status_code, 404)

    def test_ids_from_another_organization_cannot_be_used(self):
        app = Application.objects.create(organization=self.other, name="Theirs")
        department = Department.objects.create(organization=self.other, name="Theirs")
        category = Category.objects.create(organization=self.other, name="Theirs")
        vendor = AIVendor.objects.create(organization=self.other, name="Theirs")
        model = AIModel.objects.create(vendor=vendor, name="Theirs")
        for field, value in [
            ("application", app.pk), ("department", department.pk), ("category", category.pk),
            ("ai_model", model.pk), ("team", [{"user": self.stranger.pk, "role": "R"}]),
        ]:
            data = self.payload(**{field: value})
            response = self.as_(self.proposer).post("/api/proposals", data, format="json")
            self.assertEqual(response.status_code, 400, field)
            self.assertIn(field, response.data["fields"])
        pk = self.draft()
        self.call(self.proposer, pk, "submit")
        team = [*self.team()[1:], {"user": self.stranger.pk, "role": "R"}]
        self.call(self.admin, pk, "team", {"team": team, "confirm": True}, "put", expect=400)
        cio = make_member(self.org, "cio@example.com", "CIO", is_cio=True)
        response = self.as_(cio).post("/api/ai-models", {"vendor": vendor.pk, "name": "X"}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_each_organization_has_its_own_names_and_approved_models(self):
        for url, name in [("applications", self.app.name), ("categories", self.category.name),
                          ("departments", self.department.name), ("ai-vendors", self.vendor.name)]:
            response = self.there().post(f"/api/{url}", {"name": name}, format="json")
            self.assertEqual(response.status_code, 201, (url, response.data))
            again = self.there().post(f"/api/{url}", {"name": name}, format="json")
            self.assertEqual(again.status_code, 400, url)
        # This organization's approved model is no help to the other one.
        theirs = Application.objects.get(organization=self.other)
        response = self.there().post(
            "/api/proposals", {"title": "Theirs", "application": theirs.pk, "any_ai_model": True}, format="json"
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["suitable_models"], [])

    def test_roles_apply_only_in_their_own_organization(self):
        Membership.objects.create(organization=self.other, user=self.proposer, is_manager=True)
        pk = self.draft()
        self.call(self.proposer, pk, "submit")
        # A manager elsewhere is an ordinary member here.
        body = {"team": self.team(), "confirm": True}
        self.call(self.proposer, pk, "team", body, "put", expect=403)
        # And while working in the other organization, their own proposal here isn't there.
        self.assertEqual(self.as_(self.proposer, self.other).get(f"/api/proposals/{pk}").status_code, 404)

    def test_someone_removed_from_the_organization_is_sent_nothing_more(self):
        pk = self.in_review()
        Membership.objects.filter(organization=self.org, user=self.informed).update(is_active=False)
        self.call(self.responsible, pk, "comment", {"body": "Question"})
        self.decide(self.accountable, pk, "rejected")
        recipients = set(OutgoingEmail.objects.values_list("to_address", flat=True))
        self.assertIn(self.proposer.email, recipients)
        self.assertNotIn(self.informed.email, recipients)
        link = f"/o/{self.org.pk}/proposals/{pk}"
        self.assertIn(link, OutgoingEmail.objects.first().body)
        self.assertEqual(Proposal.objects.get(pk=pk).organization, self.org)
