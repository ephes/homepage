"""``users.0004`` leaves the index for Wagtail's search in a migrated database."""

import pytest
from django.db import connection


@pytest.mark.django_db
def test_migrated_database_has_the_search_index():
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT indisvalid FROM pg_index WHERE indexrelid = to_regclass('wagtailsearch_title_body_gin')"
        )
        assert cursor.fetchone() == (True,)
