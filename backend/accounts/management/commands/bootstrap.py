import getpass
import os

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from accounts.services import create_organization


class Command(BaseCommand):
    help = "Create the first platform operator, and optionally a first organization."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--name", required=True)
        parser.add_argument("--organization", help="Also create this organization, with you as its administrator.")

    @transaction.atomic
    def handle(self, email, name, organization, **options):
        if User.objects.active().filter(is_platform_operator=True).exists():
            raise CommandError("A platform operator already exists. Add organizations in the app.")
        email = User.objects.normalize_email(email)
        if User.objects.filter(email=email).exists():
            raise CommandError("Someone already signs in with this email address.")
        password = os.getenv("BOOTSTRAP_PASSWORD") or getpass.getpass("Password (12+ characters): ")
        try:
            validate_password(password, User(email=email, full_name=name))
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages))
        user = User.objects.create_user(email, name, password, is_platform_operator=True)
        if organization:
            create_organization(None, organization, user.email, user.full_name)
        self.stdout.write(self.style.SUCCESS(f"Created platform operator {user.email}"))
