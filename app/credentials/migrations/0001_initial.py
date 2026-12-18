# APIKey moved here from the users app (created there by users/0008 +
# users/0009).  The CreateModel is state-only, declaring db_table
# "users_apikey" so it points at the existing table; the AlterModelTable
# that follows then really renames the table to this app's default name
# ("credentials_apikey") and drops the db_table override from state.
# No data is copied and no rows change.  The model's ContentType row is
# relabelled from users to credentials, so its permissions, admin history
# and object permissions follow the model.

import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def _relabel_content_type(apps, old_label: str, new_label: str) -> None:
    """Move the apikey ContentType row from one app label to another.

    A fresh database has no row yet (post_migrate creates it), and a row
    already under the new label is left alone.
    """
    content_type = apps.get_model("contenttypes", "ContentType")
    if content_type.objects.filter(
        app_label=new_label, model="apikey"
    ).exists():
        return
    content_type.objects.filter(app_label=old_label, model="apikey").update(
        app_label=new_label
    )


def relabel_forward(apps, schema_editor):
    """Relabel the apikey ContentType from users to credentials."""
    _relabel_content_type(apps, "users", "credentials")


def relabel_backward(apps, schema_editor):
    """Relabel the apikey ContentType from credentials back to users."""
    _relabel_content_type(apps, "credentials", "users")


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("users", "0010_move_apikey_to_credentials"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.CreateModel(
                    name="APIKey",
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
                        (
                            "uuid",
                            models.UUIDField(
                                default=uuid.uuid4,
                                editable=False,
                                unique=True,
                            ),
                        ),
                        (
                            "name",
                            models.CharField(
                                help_text=(
                                    "User-supplied label identifying what "
                                    "this key is for."
                                ),
                                max_length=100,
                            ),
                        ),
                        (
                            "prefix",
                            models.CharField(editable=False, max_length=12),
                        ),
                        (
                            "hashed_key",
                            models.CharField(
                                editable=False, max_length=64, unique=True
                            ),
                        ),
                        (
                            "expires_at",
                            models.DateTimeField(blank=True, null=True),
                        ),
                        (
                            "last_used_at",
                            models.DateTimeField(blank=True, null=True),
                        ),
                        (
                            "expiry_notified_at",
                            models.DateTimeField(blank=True, null=True),
                        ),
                        (
                            "revoked_at",
                            models.DateTimeField(blank=True, null=True),
                        ),
                        ("created_at", models.DateTimeField(auto_now_add=True)),
                        ("modified_at", models.DateTimeField(auto_now=True)),
                        (
                            "user",
                            models.ForeignKey(
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="api_keys",
                                to=settings.AUTH_USER_MODEL,
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "API key",
                        "ordering": ["-created_at"],
                        "db_table": "users_apikey",
                    },
                ),
            ],
            database_operations=[],
        ),
        # Real DB operation: rename users_apikey to the app-default
        # credentials_apikey (table=None resets to the default name and
        # clears the db_table option from state).
        migrations.AlterModelTable(name="apikey", table=None),
        migrations.RunPython(relabel_forward, relabel_backward),
    ]
