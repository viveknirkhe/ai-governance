from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models


class Organization(models.Model):
    """A customer. Nothing belonging to one organization is ever shown to another."""

    name = models.CharField(max_length=120, unique=True)
    is_active = models.BooleanField(default=True)  # off: nobody can use it, and nothing is deleted
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Department(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "name"], name="one_department_name_per_org")
        ]

    def __str__(self):
        return self.name


class UserManager(BaseUserManager):
    @classmethod
    def normalize_email(cls, email):
        return (email or "").strip().lower()

    def create_user(self, email, full_name, password=None, **extra):
        user = self.model(email=self.normalize_email(email), full_name=full_name, **extra)
        user.set_password(password)  # None: unusable until the person accepts the invitation
        user.save(using=self._db)
        return user

    def active(self):
        return self.filter(is_active=True)

    def members(self, organization_id):
        """People who can currently use the organization."""
        return self.active().filter(
            memberships__organization_id=organization_id, memberships__is_active=True
        )

    def managers(self, organization_id):
        return self.active().filter(
            memberships__organization_id=organization_id,
            memberships__is_active=True,
            memberships__is_manager=True,
        )


class User(AbstractBaseUser):
    """One sign-in. What the person can do is set per organization, on their Membership."""

    email = models.EmailField(max_length=191, unique=True)
    full_name = models.CharField(max_length=150)
    is_active = models.BooleanField(default=True)  # off: cannot sign in to any organization
    is_platform_operator = models.BooleanField(default=False)  # creates and suspends organizations
    created_at = models.DateTimeField(auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    # The membership for the organization of the current request. Set by accounts.permissions.
    membership = None

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return f"{self.full_name} <{self.email}>"


class Membership(models.Model):
    """A person's place in one organization. No role ticked means an ordinary member."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="memberships")
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="memberships")
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.PROTECT)
    job_title = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True)
    is_admin = models.BooleanField(default=False)  # manages the organization's people
    is_manager = models.BooleanField(default=False)  # confirms RACI teams, manages lists
    is_cio = models.BooleanField(default=False)  # approves the AI vendors and models people can choose
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["user__full_name"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "user"], name="one_membership_per_org")
        ]

    def __str__(self):
        return f"{self.user} in {self.organization}"
