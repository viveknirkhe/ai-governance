"""A short name such as G1 replaces the control's number."""

from django.db import migrations, models


def name_controls(apps, schema_editor):
    TrustControl = apps.get_model("trustbar", "TrustControl")
    for control in TrustControl.objects.all():
        control.short_name = f"{control.domain}{control.number}"
        control.save(update_fields=["short_name"])


class Migration(migrations.Migration):
    dependencies = [("trustbar", "0002_default_controls")]

    operations = [
        migrations.AddField(
            model_name="trustcontrol", name="short_name",
            field=models.CharField(default="", max_length=10), preserve_default=False,
        ),
        migrations.RunPython(name_controls, migrations.RunPython.noop),
        migrations.RemoveConstraint(model_name="trustcontrol", name="one_control_per_code"),
        migrations.RemoveField(model_name="trustcontrol", name="number"),
        migrations.AddConstraint(
            model_name="trustcontrol",
            constraint=models.UniqueConstraint(
                fields=("organization", "short_name"), name="one_control_per_short_name"
            ),
        ),
    ]
