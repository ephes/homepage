"""The index Wagtail's search on PostgreSQL needs, but does not create itself.

Wagtail searches in ``title || body``. ``modelsearch/abstract_models.py`` promises an
index on it "in a SQL migration", which does not exist, so every search reads the
whole index table. Drop this migration's index once Wagtail ships its own.

The table belongs to Wagtail; the migration only lives in this app because it is the
site's own.
"""

from django.db import migrations

INDEX = "wagtailsearch_title_body_gin"


def create_index(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    # An interrupted concurrent build leaves an invalid index under this name.
    schema_editor.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {INDEX}")
    schema_editor.execute(f"CREATE INDEX CONCURRENTLY {INDEX} ON wagtailsearch_indexentry USING gin ((title || body))")


def drop_index(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {INDEX}")


class Migration(migrations.Migration):
    # CONCURRENTLY lets the site read and write meanwhile and only works outside a transaction.
    atomic = False

    dependencies = [
        ("users", "0003_alter_user_first_name_alter_user_id"),
        ("wagtailsearch", "0010_add_text_fields"),
    ]

    operations = [migrations.RunPython(create_index, drop_index)]
