"""Move an installation that predates organizations into one, keeping everyone's roles."""

from django.db import migrations

NAME = "Default organization"


def forwards(apps, schema_editor):
    model = apps.get_model
    database = schema_editor.connection.alias
    Organization = model("accounts", "Organization")
    Membership = model("accounts", "Membership")
    User = model("accounts", "User")
    owned = [
        model("accounts", "Department"), model("proposals", "Category"), model("proposals", "Application"),
        model("proposals", "AIVendor"), model("proposals", "Proposal"),
    ]
    AuditEvent = model("audit", "AuditEvent")

    users = list(User.objects.using(database).all())
    if not users and not any(table.objects.using(database).exists() for table in owned):
        return  # a new installation
    organization = Organization.objects.using(database).create(name=NAME)
    Membership.objects.using(database).bulk_create(
        Membership(
            organization=organization, user=user, department_id=user.department_id, job_title=user.job_title,
            is_admin=user.is_system_admin, is_manager=user.is_governance_admin, is_cio=user.is_cio_team,
        )
        for user in users
    )
    # Whoever managed sign-ins ran the installation, so they can now create organizations.
    User.objects.using(database).filter(is_system_admin=True).update(is_platform_operator=True)
    for table in owned:
        table.objects.using(database).update(organization=organization)
    # Sign-ins belong to the person. Everything else in the log happened in this organization.
    AuditEvent.objects.using(database).exclude(action__startswith="auth.").update(organization=organization)


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_organizations"),
        ("proposals", "0008_organization"),
        ("audit", "0002_organization"),
    ]

    operations = [migrations.RunPython(forwards)]
