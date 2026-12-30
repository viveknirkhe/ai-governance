from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from accounts.models import Organization
from accounts.services import create_organization
from audit.models import AuditEvent
from proposals.tests import make_member

from .models import TrustControl


class TrustBarTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org = create_organization(None, "Acme", "admin@acme.example", "Admin")
        cls.cio = make_member(cls.org, "cio@acme.example", "Cio", is_cio=True)
        cls.member = make_member(cls.org, "member@acme.example", "Member", is_admin=True, is_manager=True)

    def as_(self, user, organization=None):
        client = APIClient()
        client.force_authenticate(user)
        client.credentials(HTTP_X_ORGANIZATION=str((organization or self.org).pk))
        return client

    def controls(self):
        return {c["short_name"]: c for c in self.as_(self.cio).get("/api/trust-bar/controls").data}

    def change(self, code, **data):
        url = f"/api/trust-bar/controls/{self.controls()[code]['id']}"
        return self.as_(self.cio).patch(url, data, format="json")

    def publish(self, base=0, note="First version"):
        return self.as_(self.cio).post("/api/trust-bar/publish", {"base": base, "note": note}, format="json")

    def set_data_tiers(self):
        for code in ["D1", "D2", "D3"]:
            self.assertEqual(self.change(code, lowest_tier="medium", critical_from="high").status_code, 200)

    def test_a_new_organization_starts_with_the_default_controls_unpublished(self):
        controls = self.controls()
        self.assertEqual(list(controls), ["G1", "D1", "D2", "D3"])
        self.assertEqual(controls["G1"]["lowest_tier"], "low")
        self.assertEqual(controls["D1"]["lowest_tier"], "")
        self.assertIsNone(self.as_(self.member).get("/api/trust-bar").data["published"])

    def test_publishing_needs_tiers_on_every_control(self):
        response = self.publish()
        self.assertEqual(response.status_code, 400)
        self.assertIn("D1, D2, D3", response.data["detail"])
        self.set_data_tiers()
        self.assertEqual(self.publish().status_code, 201)

    def test_a_control_is_only_critical_in_tiers_it_applies_to(self):
        self.assertEqual(self.change("D1", critical_from="high").status_code, 400)  # no tiers yet
        self.assertEqual(self.change("D1", lowest_tier="medium", critical_from="low").status_code, 400)
        self.assertEqual(self.change("D1", lowest_tier="medium", critical_from="medium").status_code, 200)
        self.assertEqual(self.change("D1", lowest_tier="high").status_code, 400)

    def test_published_versions_do_not_change_when_the_draft_does(self):
        self.set_data_tiers()
        self.publish()
        self.assertEqual(self.publish(1).status_code, 400)  # nothing new
        self.change("G1", statement="Changed.", critical_from="high")
        self.change("D3", is_active=False)
        added = self.as_(self.cio).post(
            "/api/trust-bar/controls", {"domain": "S", "statement": "Secrets are kept in a vault.", "lowest_tier": "low"},
            format="json",
        )
        self.assertEqual(added.data["short_name"], "S1")
        data = self.as_(self.cio).get("/api/trust-bar").data
        self.assertEqual(data["pending"], {"added": ["S1"], "changed": ["G1"], "removed": ["D3"]})
        self.assertEqual(self.publish(0).status_code, 409)  # looking at an old version
        self.assertEqual(self.publish(1, "Second").status_code, 201)

        seen = self.as_(self.member).get("/api/trust-bar").data
        self.assertNotIn("pending", seen)
        self.assertEqual(seen["published"]["number"], 2)
        self.assertEqual([c["short_name"] for c in seen["published"]["controls"]], ["G1", "D1", "D2", "S1"])
        first = self.as_(self.member).get("/api/trust-bar/versions/1").data
        self.assertEqual([c["short_name"] for c in first["controls"]], ["G1", "D1", "D2", "D3"])
        self.assertIn("in the register", first["controls"][0]["statement"])
        self.assertTrue(AuditEvent.objects.filter(organization=self.org, action="trust_bar.published").exists())

    def test_short_names_are_unique_and_fixed_once_published(self):
        def add(**data):
            body = {"domain": "D", "statement": "Another.", **data}
            return self.as_(self.cio).post("/api/trust-bar/controls", body, format="json")

        self.assertEqual(add(short_name="d1").status_code, 400)  # taken
        self.assertEqual(add(short_name="D 9").status_code, 400)
        self.assertEqual(add().data["short_name"], "D4")
        self.assertEqual(add(short_name="d10", lowest_tier="low").data["short_name"], "D10")
        self.assertEqual(self.change("D4", short_name="DX", lowest_tier="low").status_code, 200)
        self.set_data_tiers()
        self.publish()
        self.assertEqual([n for n in self.controls() if n.startswith("D")], ["D1", "D2", "D3", "D10", "DX"])
        self.assertEqual(self.change("D1", short_name="D9").status_code, 400)

    def test_only_the_cio_works_on_the_draft(self):
        pk = self.controls()["G1"]["id"]
        for user in [self.member]:  # an administrator and manager, but not CIO
            client = self.as_(user)
            self.assertEqual(client.get("/api/trust-bar/controls").status_code, 403)
            self.assertEqual(client.patch(f"/api/trust-bar/controls/{pk}", {}, format="json").status_code, 403)
            self.assertEqual(client.post("/api/trust-bar/publish", {}, format="json").status_code, 403)
            self.assertEqual(client.post("/api/trust-bar/defaults").status_code, 403)

    def test_missing_default_controls_can_be_added(self):
        TrustControl.objects.filter(organization=self.org, domain="D").delete()
        self.assertEqual(self.as_(self.cio).get("/api/trust-bar").data["missing_defaults"], ["D1", "D2", "D3"])
        self.assertEqual(self.as_(self.cio).post("/api/trust-bar/defaults").data["added"], ["D1", "D2", "D3"])
        self.assertEqual(self.as_(self.cio).post("/api/trust-bar/defaults").data["added"], [])

    def test_each_organization_has_its_own_bar(self):
        other = Organization.objects.create(name="Globex")
        stranger = make_member(other, "cio@globex.example", "Other", is_cio=True)
        pk = self.controls()["G1"]["id"]
        self.set_data_tiers()
        self.publish()
        there = self.as_(stranger, other)
        self.assertEqual(there.get("/api/trust-bar/controls").data, [])
        self.assertIsNone(there.get("/api/trust-bar").data["published"])
        self.assertEqual(there.get("/api/trust-bar/versions/1").status_code, 404)
        self.assertEqual(there.patch(f"/api/trust-bar/controls/{pk}", {}, format="json").status_code, 404)
        self.assertEqual(self.as_(stranger).get("/api/trust-bar").status_code, 403)

class ShortNameMigrationTests(TransactionTestCase):
    def test_numbers_become_short_names(self):
        def migrate(name):
            executor = MigrationExecutor(connection)
            executor.migrate([("trustbar", name)])
            return MigrationExecutor(connection).loader.project_state([("trustbar", name)]).apps

        latest = MigrationExecutor(connection).loader.graph.leaf_nodes("trustbar")[0][1]
        try:
            old = migrate("0002_default_controls")
            organization = Organization.objects.create(name="Older")
            old.get_model("trustbar", "TrustControl").objects.create(
                organization_id=organization.pk, domain="D", number=12, statement="Kept."
            )
            migrate("0003_short_name")
            self.assertEqual(TrustControl.objects.get().short_name, "D12")
        finally:
            migrate(latest)
