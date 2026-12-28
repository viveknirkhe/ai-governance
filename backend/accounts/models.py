from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models


class Department(models.Model):
    name = models.CharField(max_length=120, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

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

    def governance_admins(self):
        return self.active().filter(is_governance_admin=True)


class User(AbstractBaseUser):
    """Someone an administrator has allowed to use the system."""

    email = models.EmailField(max_length=191, unique=True)
    full_name = models.CharField(max_length=150)
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.PROTECT)
    job_title = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True)
    is_system_admin = models.BooleanField(default=False)  # manages who can sign in
    is_governance_admin = models.BooleanField(default=False)  # confirms RACI teams, manages lists
    is_cio_team = models.BooleanField(default=False)  # approves the AI vendors and models people can choose
    created_at = models.DateTimeField(auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return f"{self.full_name} <{self.email}>"

    @property
    def is_any_admin(self):
        return self.is_system_admin or self.is_governance_admin
