"""An application can have several repositories and deployment addresses."""

import django.db.models.deletion
from django.db import migrations, models

FIELDS = [("test_deployment_url", "test"), ("deployment_url", "production")]


def copy_addresses(apps, schema_editor):
    Application = apps.get_model("proposals", "Application")
    Repository = apps.get_model("proposals", "Repository")
    Deployment = apps.get_model("proposals", "Deployment")
    for application in Application.objects.all():
        if application.source_repo_url or application.local_repo_path:
            Repository.objects.create(
                application=application, url=application.source_repo_url,
                local_path=application.local_repo_path,
            )
        for field, environment in FIELDS:
            if getattr(application, field):
                Deployment.objects.create(
                    application=application, environment=environment, url=getattr(application, field)
                )


def parent():
    return models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")


class Migration(migrations.Migration):
    dependencies = [("proposals", "0010_application_local_repo_path")]

    operations = [
        migrations.CreateModel(
            name="Repository",
            fields=[
                ("id", parent()),
                ("url", models.CharField(blank=True, max_length=500)),
                ("local_path", models.CharField(blank=True, max_length=500)),
                ("application", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="repositories",
                    to="proposals.application",
                )),
            ],
            options={"ordering": ["id"]},
        ),
        migrations.CreateModel(
            name="Deployment",
            fields=[
                ("id", parent()),
                ("environment", models.CharField(
                    choices=[("development", "Development"), ("test", "Test"), ("production", "Production")],
                    max_length=12,
                )),
                ("url", models.URLField(max_length=500)),
                ("application", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="deployments",
                    to="proposals.application",
                )),
            ],
            options={"ordering": ["id"]},
        ),
        migrations.RunPython(copy_addresses, migrations.RunPython.noop),
        migrations.RemoveField(model_name="application", name="source_repo_url"),
        migrations.RemoveField(model_name="application", name="local_repo_path"),
        migrations.RemoveField(model_name="application", name="test_deployment_url"),
        migrations.RemoveField(model_name="application", name="deployment_url"),
    ]
