"""
Audio and video upload locks of ``config.settings.production``.

The production settings need deploy-only environment variables, so they are
loaded in a subprocess with dummy values instead of being imported here.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

from .test_production_database import DUMMY_PRODUCTION_ENV, REPO_ROOT

# Takes the locks as django-cast's upload views do: a second upload while one
# is running is refused, one after a finished or failed upload is not.
PROBE = """
import json
from types import SimpleNamespace

import django
from django.conf import settings

django.setup()

from cast.media_ingest import MediaUploadInProgress, upload_lock


def refused(user):
    try:
        with upload_lock(user):
            return False
    except MediaUploadInProgress:
        return True


user = SimpleNamespace(pk=42)
with upload_lock(user):
    parallel = refused(user)
    other_user = refused(SimpleNamespace(pk=43))
after_success = refused(user)
try:
    with upload_lock(user):
        raise ConnectionAbortedError
except ConnectionAbortedError:
    pass
print(json.dumps({
    "lock_dir": settings.CAST_MEDIA_UPLOAD_LOCK_DIR,
    "parallel": parallel,
    "other_user": other_user,
    "after_success": after_success,
    "after_failure": refused(user),
}))
"""


def test_media_uploads_are_locked_only_while_one_is_running(tmp_path):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env.update(DUMMY_PRODUCTION_ENV)
    env["DJANGO_CACHE_LOCATION"] = str(tmp_path / "cache")
    result = subprocess.run(
        [sys.executable, "-c", PROBE],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    assert json.loads(result.stdout.strip().splitlines()[-1]) == {
        "lock_dir": str(Path(env["DJANGO_CACHE_LOCATION"]) / "upload-locks"),
        "parallel": True,
        "other_user": False,
        "after_success": False,
        "after_failure": False,
    }
