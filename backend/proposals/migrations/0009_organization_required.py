import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0004_default_organization"), ("proposals", "0008_organization")]

    operations = [
        migrations.AlterField(
            model_name="category", name="organization",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="accounts.organization"),
        ),
        migrations.AlterField(
            model_name="application", name="organization",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="accounts.organization"),
        ),
        migrations.AlterField(
            model_name="aivendor", name="organization",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="accounts.organization"),
        ),
        migrations.AlterField(
            model_name="proposal", name="organization",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="accounts.organization"),
        ),
        migrations.AddConstraint(
            model_name="category",
            constraint=models.UniqueConstraint(fields=("organization", "name"), name="one_category_name_per_org"),
        ),
        migrations.AddConstraint(
            model_name="application",
            constraint=models.UniqueConstraint(fields=("organization", "name"), name="one_application_name_per_org"),
        ),
        migrations.AddConstraint(
            model_name="aivendor",
            constraint=models.UniqueConstraint(fields=("organization", "name"), name="one_vendor_name_per_org"),
        ),
    ]
