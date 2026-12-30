"""Give organizations that already exist the first controls of the default bar, as a draft."""

from django.db import migrations

# As the default bar stood when this was written. Later additions come from the button on the page.
CONTROLS = [
    ("G", 1, "The agent or AI usage is in the register with an owner, purpose, platform and tier.",
     {"lowest_tier": "low", "stage": "plan", "tested_by": "A1",
      "evidence": "Register entry with a named owner", "mapping": "Govern"}),
    ("D", 1, "AI answers only from approved, authoritative sources, each with an owner.", {}),
    ("D", 2, "Documents pass readiness rules before indexing (naming, dates, owner); failures are blocked.", {}),
    ("D", 3, "Superseded or deleted content is removed from the index within a set time.", {}),
]


def add_controls(apps, schema_editor):
    Organization = apps.get_model("accounts", "Organization")
    TrustControl = apps.get_model("trustbar", "TrustControl")
    TrustControl.objects.bulk_create(
        TrustControl(organization=organization, domain=domain, number=number, statement=statement, **rest)
        for organization in Organization.objects.all()
        for domain, number, statement, rest in CONTROLS
    )


class Migration(migrations.Migration):
    dependencies = [("trustbar", "0001_initial"), ("accounts", "0005_organization_required")]

    operations = [migrations.RunPython(add_controls, migrations.RunPython.noop)]
