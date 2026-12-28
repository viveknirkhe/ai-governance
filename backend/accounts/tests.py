import re

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from audit.models import AuditEvent
from notifications.models import OutgoingEmail
from notifications.services import send_next

from .models import User

PASSWORD = "correct horse battery"


class AccountTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_user("admin@example.com", "Admin", PASSWORD, is_system_admin=True)
        self.client = APIClient()

    def login(self, email, password=PASSWORD, client=None):
        return (client or self.client).post(
            "/api/auth/login", {"email": email, "password": password}, format="json"
        )

    def invite(self, email="New.Person@Example.com"):
        self.login("admin@example.com")
        response = self.client.post("/api/users", {"email": email, "full_name": "New Person"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        body = OutgoingEmail.objects.last().body
        uid, token = re.search(r"#uid=(\S+)&token=(\S+)", body).groups()
        return response.data["id"], {"uid": uid, "token": token}

    def test_invited_person_sets_password_and_signs_in(self):
        _, link = self.invite()
        person = APIClient()
        self.assertEqual(self.login("new.person@example.com", "", person).status_code, 400)
        weak = person.post("/api/auth/set-password", {**link, "password": "short"}, format="json")
        self.assertIn("password", weak.data["fields"])
        done = person.post("/api/auth/set-password", {**link, "password": PASSWORD}, format="json")
        self.assertEqual(done.data["user"]["email"], "new.person@example.com")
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

    def test_deactivating_someone_ends_their_session(self):
        user = User.objects.create_user("p@example.com", "Person", PASSWORD)
        person = APIClient()
        self.login("p@example.com", client=person)
        self.assertEqual(person.get("/api/people").status_code, 200)
        self.login("admin@example.com")
        self.client.patch(f"/api/users/{user.pk}", {"is_active": False}, format="json")
        self.assertEqual(person.get("/api/people").status_code, 401)
        self.assertEqual(self.login("p@example.com", client=APIClient()).status_code, 400)

    def test_only_system_admins_manage_people(self):
        user = User.objects.create_user("g@example.com", "Gov", PASSWORD, is_governance_admin=True)
        self.login("g@example.com")
        self.assertEqual(self.client.get("/api/users").status_code, 403)
        response = self.client.patch(f"/api/users/{user.pk}", {"is_system_admin": True}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_last_administrator_is_protected(self):
        self.login("admin@example.com")
        response = self.client.patch(f"/api/users/{self.admin.pk}", {"is_system_admin": False}, format="json")
        self.assertEqual(response.status_code, 409)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_system_admin)

    def test_sign_in_is_throttled_and_needs_csrf(self):
        codes = [self.login("admin@example.com", "wrong").status_code for _ in range(11)]
        self.assertEqual(codes[-1], 429)
        strict = APIClient(enforce_csrf_checks=True)
        self.assertEqual(self.login("someone@example.com", client=strict).status_code, 403)
