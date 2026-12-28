import getpass
import os

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import Department, User
from audit.services import record
from proposals.models import Category

DEPARTMENTS = [
    "Customer Support", "Engineering", "Finance", "Human Resources", "IT", "Legal",
    "Marketing", "Operations", "Sales",
]
CATEGORIES = [
    "Content generation", "Customer service", "Data analysis and forecasting", "Decision support",
    "Document processing", "Search and knowledge", "Software development", "Workflow automation",
]


class Command(BaseCommand):
    help = "Create the first administrator and the starter departments and categories."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--name", required=True)

    @transaction.atomic
    def handle(self, email, name, **options):
        if User.objects.active().filter(is_system_admin=True).exists():
            raise CommandError("A system administrator already exists. Add other people in the app.")
        password = os.getenv("BOOTSTRAP_PASSWORD") or getpass.getpass("Password (12+ characters): ")
        try:
            validate_password(password, User(email=email, full_name=name))
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages))
        user = User.objects.create_user(
            email, name, password, is_system_admin=True, is_governance_admin=True, is_cio_team=True
        )
        if not Department.objects.exists():
            Department.objects.bulk_create(Department(name=n) for n in DEPARTMENTS)
        if not Category.objects.exists():
            Category.objects.bulk_create(Category(name=n) for n in CATEGORIES)
        record(None, "user.added", f"Created the first administrator, {user}", actor=None, target=user)
        self.stdout.write(self.style.SUCCESS(f"Created administrator {user.email}"))
