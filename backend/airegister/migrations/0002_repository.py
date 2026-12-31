"""Scans and findings belong to one repository of an application."""

import django.db.models.deletion
from django.db import migrations, models
from django.utils import timezone


def link(apps, schema_editor):
    Repository = apps.get_model("proposals", "Repository")
    RepoScan = apps.get_model("airegister", "RepoScan")
    AIUse = apps.get_model("airegister", "AIUse")
    # Until now an application had at most one repository.
    of = {r.application_id: r for r in Repository.objects.order_by("-pk")}
    for scan in RepoScan.objects.all():
        if scan.application_id in of:
            scan.repository = of[scan.application_id]
            scan.save(update_fields=["repository"])
        else:
            scan.delete()
    for use in AIUse.objects.all():
        use.repository = of.get(use.application_id)
        if use.repository is None and use.removed_at is None:
            use.removed_at = timezone.now()
        use.save(update_fields=["repository", "removed_at"])


def repository(model, **options):
    return model(
        "proposals.repository", on_delete=django.db.models.deletion.CASCADE, related_name="scan", **options
    )


class Migration(migrations.Migration):
    dependencies = [("airegister", "0001_initial"), ("proposals", "0011_many_repositories")]

    operations = [
        migrations.AddField(
            model_name="reposcan", name="repository", field=repository(models.OneToOneField, null=True)
        ),
        migrations.AddField(
            model_name="aiuse", name="repository",
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="ai_uses",
                to="proposals.repository",
            ),
        ),
        migrations.RunPython(link, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="reposcan", name="application",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE, related_name="scans", to="proposals.application"
            ),
        ),
        migrations.AlterField(
            model_name="reposcan", name="repository", field=repository(models.OneToOneField)
        ),
    ]
