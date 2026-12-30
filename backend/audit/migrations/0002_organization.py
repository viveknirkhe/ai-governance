import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0003_organizations"), ("audit", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="auditevent", name="organization",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="accounts.organization"),
        ),
    ]
