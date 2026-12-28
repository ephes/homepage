"""Audit the frozen registry graph, explicitly inventorying first-party Git sources."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Package name -> (repository under github.com/ephes, subdirectory in it)
GIT_SOURCES = {
    "cast-bootstrap5": ("cast-bootstrap5", None),
    "cast-webcomponents": ("cast-webcomponents", None),
    "cast-react": ("cast-react", None),
    "cast-svelte": ("cast-svelte", None),
    "cast-vue": ("cast-vue", None),
    "django-cast": ("django-cast", None),
    "django-indieweb": ("django-indieweb", None),
    "django-resume": ("django-resume", None),
    "wagtail-guestcache": ("cast_hosting", "packages/wagtail-guestcache"),
}


def registry_requirements(export):
    registry = []
    skipped = {}
    for line in export.splitlines():
        if not line.strip():
            continue
        source = re.fullmatch(
            r"([a-z0-9-]+) @ git\+https://github\.com/ephes/([a-z0-9_-]+)@([0-9a-f]{40})"
            r"(?:#subdirectory=([a-z0-9/_-]+))?",
            line,
        )
        if source and GIT_SOURCES.get(source[1]) == (source[2], source[4]) and source[1] not in skipped:
            skipped[source[1]] = source[3]
        elif re.fullmatch(r"[a-z0-9][a-z0-9.-]*==[A-Za-z0-9_.+!-]+(?: ; .+)?", line):
            registry.append(line)
        else:
            raise ValueError("Unexpected requirement in frozen export; refusing an incomplete audit")
    if set(skipped) != set(GIT_SOURCES) or not registry:
        raise ValueError("Frozen export must contain registry dependencies and all expected Git sources")
    for name, commit in sorted(skipped.items()):
        print(f"Not registry-audited: {name} @ {commit}", flush=True)
    return "\n".join(registry) + "\n"


def audit():
    exported = subprocess.run(
        ["uv", "export", "--frozen", "--no-hashes", "--no-emit-project", "--no-header", "--no-annotate"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    requirements = registry_requirements(exported.stdout)
    with tempfile.TemporaryDirectory(prefix="homepage-audit-") as directory:
        path = Path(directory) / "requirements.txt"
        path.write_text(requirements)
        return subprocess.run(
            [
                "uvx",
                "--from",
                "pip-audit==2.10.1",
                "pip-audit",
                "--strict",
                "--disable-pip",
                "--no-deps",
                "--cache-dir",
                os.environ.get("PIP_AUDIT_CACHE_DIR", str(ROOT / ".cache" / "pip-audit")),
                "-r",
                str(path),
            ],
            cwd=ROOT,
        ).returncode


def main():
    try:
        return audit()
    except subprocess.CalledProcessError as exc:
        print(exc.stderr or str(exc), file=sys.stderr)
        return exc.returncode
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
