"""The migration adds the search index that Wagtail announces but does not create."""

from importlib import import_module

import pytest
from django.apps import apps
from django.db import connection

migration = import_module("homepage.users.migrations.0004_wagtail_search_index")


def index_state():
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_get_indexdef(indexrelid), indisvalid FROM pg_index WHERE indexrelid = to_regclass(%s)",
            [migration.INDEX],
        )
        return cursor.fetchone()


@pytest.mark.django_db(transaction=True)
def test_search_index_can_be_created_again_and_removed():
    if connection.vendor != "postgresql":
        pytest.skip("only the PostgreSQL search needs the index")
    with connection.schema_editor(atomic=False) as editor:
        migration.create_index(apps, editor)
        migration.create_index(apps, editor)  # as after an interrupted build
        definition, valid = index_state()
        migration.drop_index(apps, editor)

    assert valid
    # The expression Wagtail searches in; any other one would never be used.
    assert definition.endswith("ON public.wagtailsearch_indexentry USING gin (((title || body)))")
    assert index_state() is None
