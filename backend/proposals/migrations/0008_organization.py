import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0003_organizations"), ("proposals", "0007_delivery_stages")]

    operations = [
        migrations.AddField(
            model_name="category", name="organization",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="accounts.organization"),
        ),
        migrations.AddField(
            model_name="application", name="organization",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="accounts.organization"),
        ),
        migrations.AddField(
            model_name="aivendor", name="organization",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="accounts.organization"),
        ),
        migrations.AddField(
            model_name="proposal", name="organization",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="accounts.organization"),
        ),
        migrations.AlterField(model_name="category", name="name", field=models.CharField(max_length=120)),
        migrations.AlterField(model_name="application", name="name", field=models.CharField(max_length=180)),
        migrations.AlterField(model_name="aivendor", name="name", field=models.CharField(max_length=120)),
    ]
