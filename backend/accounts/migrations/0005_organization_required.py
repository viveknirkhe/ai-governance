import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0004_default_organization")]

    operations = [
        migrations.AlterField(
            model_name="department", name="organization",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="accounts.organization"),
        ),
        migrations.AddConstraint(
            model_name="department",
            constraint=models.UniqueConstraint(fields=("organization", "name"), name="one_department_name_per_org"),
        ),
        migrations.RemoveField(model_name="user", name="department"),
        migrations.RemoveField(model_name="user", name="job_title"),
        migrations.RemoveField(model_name="user", name="is_system_admin"),
        migrations.RemoveField(model_name="user", name="is_governance_admin"),
        migrations.RemoveField(model_name="user", name="is_cio_team"),
    ]
