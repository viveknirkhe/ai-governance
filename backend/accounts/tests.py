import re

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from audit.models import AuditEvent
from notifications.models import OutgoingEmail
from notifications.services import send_next
from proposals.models import Category

from .models import Department, Membership, Organization, User

PASSWORD = "correct horse battery"


def make_member(organization, email, name, password=PASSWORD, **roles):
    user = User.objects.create_user(email, name, password)
    Membership.objects.create(organization=organization, user=user, **roles)
    return user


def acting_in(client, organization):
    client.credentials(HTTP_X_ORGANIZATION=str(organization.pk))
    return client


class AccountTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.org = Organization.objects.create(name="Acme")
        self.other = Organization.objects.create(name="Globex")
        self.admin = make_member(self.org, "admin@example.com", "Admin", is_admin=True)
        self.client = acting_in(APIClient(), self.org)

    def login(self, email, password=PASSWORD, client=None):
        return (client or self.client).post(
            "/api/auth/login", {"email": email, "password": password}, format="json"
        )

    def sign_in_link(self):
        body = OutgoingEmail.objects.last().body
        uid, token = re.search(r"#uid=(\S+)&token=(\S+)", body).groups()
        return {"uid": uid, "token": token}


class AccountTests(AccountTestCase):
    def invite(self, email="New.Person@Example.com", **roles):
        self.login("admin@example.com")
        data = {"email": email, "full_name": "New Person", **roles}
        response = self.client.post("/api/users", data, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data["id"], self.sign_in_link()

    def test_invited_person_sets_password_and_signs_in(self):
        _, link = self.invite(is_manager=True)
        person = APIClient()
        self.assertEqual(self.login("new.person@example.com", "", person).status_code, 400)
        weak = person.post("/api/auth/set-password", {**link, "password": "short"}, format="json")
        self.assertIn("password", weak.data["fields"])
        done = person.post("/api/auth/set-password", {**link, "password": PASSWORD}, format="json")
        self.assertEqual(done.data["user"]["email"], "new.person@example.com")
        [joined] = done.data["user"]["organizations"]
        self.assertEqual((joined["name"], joined["is_manager"], joined["is_admin"]), ("Acme", True, False))
        again = person.post("/api/auth/set-password", {**link, "password": PASSWORD}, format="json")
        self.assertEqual(again.status_code, 400)
        self.assertEqual(self.login("NEW.person@example.com", client=APIClient()).status_code, 200)

    def test_sign_in_link_is_removed_once_sent(self):
        self.invite()
        send_next()
        self.assertEqual(OutgoingEmail.objects.last().body, "(removed)")

    def test_people_not_on_the_list_cannot_sign_in(self):
        self.assertEqual(self.login("stranger@example.com").status_code, 400)
        self.assertTrue(AuditEvent.objects.filter(action="auth.login_failed").exists())
        self.client.post("/api/auth/forgot-password", {"email": "stranger@example.com"}, format="json")
        self.assertFalse(OutgoingEmail.objects.exists())

    def test_deactivating_someone_ends_their_access_to_this_organization_only(self):
        user = make_member(self.org, "p@example.com", "Person")
        Membership.objects.create(organization=self.other, user=user)
        person = APIClient()
        self.login("p@example.com", client=person)
        self.assertEqual(acting_in(person, self.org).get("/api/people").status_code, 200)
        self.login("admin@example.com")
        self.client.patch(f"/api/users/{user.pk}", {"is_active": False}, format="json")
        self.assertEqual(person.get("/api/people").status_code, 403)
        self.assertEqual([o["name"] for o in person.get("/api/auth/me").data["user"]["organizations"]], ["Globex"])
        self.assertEqual(acting_in(person, self.other).get("/api/people").status_code, 200)

    def test_only_administrators_manage_people(self):
        user = make_member(self.org, "g@example.com", "Gov", is_manager=True)
        self.login("g@example.com")
        self.assertEqual(self.client.get("/api/users").status_code, 403)
        response = self.client.patch(f"/api/users/{user.pk}", {"is_admin": True}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_last_administrator_is_protected(self):
        self.login("admin@example.com")
        response = self.client.patch(f"/api/users/{self.admin.pk}", {"is_admin": False}, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertTrue(Membership.objects.get(user=self.admin).is_admin)

    def test_sign_in_is_throttled_and_needs_csrf(self):
        codes = [self.login("admin@example.com", "wrong").status_code for _ in range(11)]
        self.assertEqual(codes[-1], 429)
        strict = APIClient(enforce_csrf_checks=True)
        self.assertEqual(self.login("someone@example.com", client=strict).status_code, 403)


@override_settings(ALLOW_PASSWORD_USERS=True)
class PasswordUserTests(AccountTestCase):
    def add(self, email="test1@example.com", password=PASSWORD, **extra):
        self.login("admin@example.com")
        data = {"email": email, "full_name": "Test One", "password": password, **extra}
        return self.client.post("/api/users", data, format="json")

    def test_person_created_with_a_password_signs_in_at_once(self):
        response = self.add(is_cio=True)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertNotIn("password", response.data)
        self.assertFalse(OutgoingEmail.objects.exists())
        signed_in = self.login("test1@example.com", client=APIClient())
        self.assertTrue(signed_in.data["user"]["organizations"][0]["is_cio"])
        self.assertNotIn(PASSWORD, str(list(AuditEvent.objects.values_list("summary", "changes"))))

    def test_password_must_be_strong_and_only_for_new_sign_ins(self):
        self.assertIn("password", self.add(password="short").data["fields"])
        self.assertFalse(User.objects.filter(email="test1@example.com").exists())
        existing = make_member(self.other, "shared@example.com", "Shared", password="their own long password")
        self.assertIn("password", self.add("shared@example.com").data["fields"])
        existing.refresh_from_db()
        self.assertTrue(existing.check_password("their own long password"))
        self.assertFalse(Membership.objects.filter(organization=self.org, user=existing).exists())
        response = self.client.patch(f"/api/users/{self.admin.pk}", {"password": PASSWORD}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_operator_can_give_the_first_administrator_a_password(self):
        User.objects.create_user("ops@example.com", "Operator", PASSWORD, is_platform_operator=True)
        self.login("ops@example.com")
        data = {"name": "Initech", "admin_email": "boss@example.com", "admin_name": "Boss"}
        weak = self.client.post("/api/platform/organizations", {**data, "admin_password": "x"}, format="json")
        self.assertIn("admin_password", weak.data["fields"])
        self.assertFalse(Organization.objects.filter(name="Initech").exists())
        done = self.client.post("/api/platform/organizations", {**data, "admin_password": PASSWORD}, format="json")
        self.assertEqual(done.status_code, 201, done.data)
        self.assertEqual(self.login("boss@example.com", client=APIClient()).status_code, 200)

    @override_settings(ALLOW_PASSWORD_USERS=False)
    def test_turned_off_outside_testing(self):
        self.assertIn("password", self.add().data["fields"])
        self.assertFalse(User.objects.filter(email="test1@example.com").exists())


class OrganizationTests(AccountTestCase):
    def operator(self):
        User.objects.create_user("ops@example.com", "Operator", PASSWORD, is_platform_operator=True)
        client = APIClient()
        self.login("ops@example.com", client=client)
        return client

    def test_operator_creates_an_organization_and_its_first_administrator(self):
        operator = self.operator()
        data = {"name": "Initech", "admin_email": "boss@initech.example", "admin_name": "Boss"}
        response = operator.post("/api/platform/organizations", data, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        organization = Organization.objects.get(name="Initech")
        boss = Membership.objects.get(organization=organization)
        self.assertEqual((boss.is_admin, boss.is_manager, boss.is_cio), (True, True, True))
        self.assertTrue(Department.objects.filter(organization=organization).exists())
        self.assertTrue(Category.objects.filter(organization=organization).exists())
        self.assertIn("Initech", OutgoingEmail.objects.get().subject)
        self.assertEqual(operator.post("/api/platform/organizations", data, format="json").status_code, 400)

    def test_operator_manages_an_organizations_people_and_nothing_else(self):
        operator = acting_in(self.operator(), self.other)
        data = {"email": "g@example.com", "full_name": "Gina", "is_admin": True}
        response = operator.post("/api/users", data, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual([p["email"] for p in operator.get("/api/users").data], ["g@example.com"])
        url = f"/api/users/{response.data['id']}"
        self.assertEqual(operator.patch(url, {"is_cio": True}, format="json").status_code, 200)
        self.assertEqual(operator.get("/api/departments").status_code, 200)
        # The organization's own log shows what the operator did.
        event = AuditEvent.objects.get(action="user.added")
        self.assertEqual((event.organization, event.actor.email), (self.other, "ops@example.com"))
        for url in ["people", "proposals", "my-actions", "applications", "categories", "ai-models", "audit"]:
            self.assertEqual(operator.get(f"/api/{url}").status_code, 403, url)
        created = operator.post("/api/departments", {"name": "X"}, format="json")
        self.assertEqual(created.status_code, 403)

    def test_only_operators_create_organizations(self):
        self.login("admin@example.com")
        self.assertEqual(self.client.get("/api/platform/organizations").status_code, 403)

    def test_suspended_organization_cannot_be_used(self):
        self.login("admin@example.com")
        operator = self.operator()
        url = f"/api/platform/organizations/{self.org.pk}"
        self.assertEqual(operator.patch(url, {"is_active": False}, format="json").status_code, 200)
        self.assertEqual(self.client.get("/api/people").status_code, 403)

    def test_a_request_must_name_an_organization_the_person_belongs_to(self):
        self.login("admin@example.com")
        for header in ["", "abc", "²", str(self.other.pk), "9" * 30]:
            self.client.credentials(HTTP_X_ORGANIZATION=header.encode().decode("latin-1"))
            self.assertEqual(self.client.get("/api/people").status_code, 403, header)

    def test_adding_someone_who_already_has_a_sign_in_keeps_their_name_and_password(self):
        person = make_member(self.other, "shared@example.com", "Real Name")
        self.login("admin@example.com")
        data = {"email": "Shared@example.com", "full_name": "Another Name"}
        response = self.client.post("/api/users", data, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["full_name"], "Real Name")
        self.assertNotIn("set-password", OutgoingEmail.objects.get().body)
        self.assertIn(f"/o/{self.org.pk}/", OutgoingEmail.objects.get().body)
        self.assertEqual(self.client.post("/api/users", data, format="json").status_code, 409)
        # An administrator of one organization must not be able to take over the sign-in.
        url = f"/api/users/{person.pk}"
        for change in [{"email": "mine@example.com"}, {"full_name": "Changed"}]:
            self.assertEqual(self.client.patch(url, change, format="json").status_code, 400)
        person.refresh_from_db()
        self.assertEqual((person.email, person.full_name), ("shared@example.com", "Real Name"))

    def test_people_of_another_organization_are_not_listed_or_editable(self):
        stranger = make_member(self.other, "s@example.com", "Stranger")
        self.login("admin@example.com")
        for url in ["/api/users", "/api/people"]:
            self.assertEqual([p["email"] for p in self.client.get(url).data], ["admin@example.com"], url)
        response = self.client.patch(f"/api/users/{stranger.pk}", {"is_active": False}, format="json")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.post(f"/api/users/{stranger.pk}/invite").status_code, 404)
