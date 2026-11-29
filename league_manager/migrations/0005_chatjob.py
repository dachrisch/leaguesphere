# Generated for the in-app chat agent job queue.
import django.conf
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(django.conf.settings.AUTH_USER_MODEL),
        ("league_manager", "0004_alter_siteconfiguration_maintenance_pages"),
    ]

    operations = [
        migrations.CreateModel(
            name="ChatJob",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("anonymous_owner", models.CharField(blank=True, max_length=64)),
                ("message", models.CharField(max_length=4000)),
                (
                    "stage",
                    models.CharField(
                        choices=[
                            ("classify", "Classify"),
                            ("handle", "Handle"),
                            ("word", "Word"),
                            ("done", "Done"),
                            ("failed", "Failed"),
                        ],
                        default="classify",
                        max_length=12,
                    ),
                ),
                ("intent", models.CharField(blank=True, max_length=32)),
                ("model_used", models.CharField(blank=True, max_length=255)),
                ("tool_calls", models.JSONField(default=list)),
                ("confirmation_state", models.CharField(default="none", max_length=16)),
                ("response", models.JSONField(default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("expires_at", models.DateTimeField()),
                (
                    "owner",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="chat_agent_jobs",
                        to=django.conf.settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
    ]
