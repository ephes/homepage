import collections
import datetime
import gzip
import os
import platform
import re
import shlex
import subprocess
import sys
import tomllib
import zlib
from pathlib import Path


def get_project_root():
    return Path(__file__).parent.resolve()


def _toml_inline_table(value: dict) -> str:
    parts: list[str] = []
    for key, item in value.items():
        if isinstance(item, bool):
            rendered = "true" if item else "false"
        else:
            raw = str(item)
            escaped = raw.replace("\\", "\\\\").replace('"', '\\"')
            rendered = f'"{escaped}"'
        parts.append(f"{key} = {rendered}")
    return "{ " + ", ".join(parts) + " }"


def _replace_uv_sources(pyproject_path: Path, updates: dict[str, dict]) -> None:
    """
    Update (or create) entries in the [tool.uv.sources] section without needing external TOML libraries.

    This is intentionally minimal: it preserves the rest of the file as-is and only rewrites/creates the
    [tool.uv.sources] section and the keys we manage.
    """
    text = pyproject_path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)

    section_header = "[tool.uv.sources]"
    header_index = next((i for i, line in enumerate(lines) if line.strip() == section_header), None)

    # If the section doesn't exist, append it at the end.
    if header_index is None:
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        if lines and lines[-1].strip():
            lines.append("\n")
        lines.append(section_header + "\n")
        header_index = len(lines) - 1
        section_end = len(lines)
    else:
        # Find the end of the section (next TOML section header or EOF).
        section_end = next(
            (
                i
                for i in range(header_index + 1, len(lines))
                if lines[i].startswith("[") and lines[i].rstrip().endswith("]")
            ),
            len(lines),
        )

    # Parse existing entries (simple `name = { ... }` lines).
    existing: dict[str, int] = {}
    for i in range(header_index + 1, section_end):
        stripped = lines[i].strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, _rest = stripped.split("=", 1)
        existing[name.strip()] = i

    # Apply updates: replace existing lines or insert new ones before section end.
    insertion_point = section_end
    for name, mapping in updates.items():
        new_line = f"{name} = {_toml_inline_table(mapping)}\n"
        if name in existing:
            lines[existing[name]] = new_line
        else:
            lines.insert(insertion_point, new_line)
            insertion_point += 1
            section_end += 1

    pyproject_path.write_text("".join(lines), encoding="utf-8")


def bootstrap():
    """
    Called when first non-standard lib import fails.

    Given uv is installed, we need at least typer and rich to use this script.
    """
    if not (Path.cwd() / ".venv").exists():
        print("No .venv found, creating one using uv...")
        subprocess.run(["uv", "venv", ".venv"], check=True)
        print("Please activate the virtual environment and run the script again.")
        sys.exit(1)

    print("Sync requirements via uv...")
    subprocess.run(["uv", "sync"], check=True)


try:
    import typer
except ImportError:
    bootstrap()
    import typer

from rich import print  # noqa

cli = typer.Typer()


def get_pythonpath():
    """Add project root and model directory to string"""
    project_root = str(get_project_root())
    model_root = str(Path(__file__).parent / "model")
    return f"{project_root}:{model_root}"


def env_with_pythonpath():
    """Get en environment dict with includes PYTHONPATH"""
    env = os.environ.copy()
    env["PYTHONPATH"] = get_pythonpath()
    return env


def _run_quality_command(args: list[str], *, env: dict[str, str] | None = None) -> None:
    """Run a quality tool and stop the CLI on failure."""
    try:
        returncode = subprocess.call(args, **({"env": env} if env is not None else {}))
    except OSError as error:
        typer.echo(f"{args[0]} could not be started: {error}", err=True)
        raise typer.Exit(1) from error
    if returncode:
        raise typer.Exit(returncode if returncode > 0 else 128 - returncode)


@cli.command()
def mypy():
    """Run Mypy (configured in pyproject.toml)"""
    _run_quality_command(["mypy", "."])


@cli.command()
def test():
    _run_quality_command(["python", "-m", "pytest"], env=env_with_pythonpath())


@cli.command()
def coverage():
    """
    Run and show coverage, stopping at the first failed step.
    """
    _run_quality_command(["coverage", "run", "-m", "pytest"], env=env_with_pythonpath())
    _run_quality_command(["coverage", "html"])
    if platform.system() == "Darwin":
        _run_quality_command(["open", "htmlcov/index.html"])
    elif platform.system() == "Linux" and "Microsoft" in platform.release():  # on WSL
        # Explorer can return 1 after opening successfully (microsoft/WSL#6565).
        try:
            subprocess.call(["explorer.exe", r"htmlcov\index.html"])
        except OSError as error:
            typer.echo(f"explorer.exe could not be started: {error}", err=True)
            raise typer.Exit(1) from error


@cli.command()
def jupyterlab():
    """
    Start a jupyterlab server.
    """
    project_root = get_project_root()
    notebook_dir = project_root / "notebooks"
    notebook_dir.mkdir(exist_ok=True)
    env = env_with_pythonpath()
    subprocess.call([sys.executable, "-m", "jupyterlab", "--notebook-dir", "notebooks/"], env=env)


@cli.command()
def docs():
    """Build the documentation and fail on Sphinx warnings."""
    commands = [
        ["make", "-C", "docs", "clean"],
        ["make", "-C", "docs", "html", "SPHINXOPTS=-W --keep-going"],
    ]
    for command in commands:
        result = subprocess.run(command)
        if result.returncode:
            raise typer.Exit(result.returncode)


@cli.command()
def update(upgrade: bool = typer.Option(True, "--upgrade/--no-upgrade")):
    """
    Update the requirements using uv.
    """
    print("Updating requirements via uv...")
    subprocess.call(["uv", "lock", "--upgrade"])


@cli.command()
def clean_build():
    commands = [
        ["rm", "-fr", "build/"],
        ["rm", "-fr", "dist/"],
        ["rm", "-fr", "*.egg-info"],
        ["rm", "-fr", "__pycache__"],
    ]
    for command in commands:
        subprocess.call(command)


@cli.command()
def clean_pyc():
    commands = [
        ["find", ".", "-name", "*.pyc", "-exec", "rm -f {} +"],
        ["find", ".", "-name", "*.pyo", "-exec", "rm -f {} +"],
        ["find", ".", "-name", "*~", "-exec", "rm -f {} +"],
    ]
    for command in commands:
        subprocess.call(command)


@cli.command()
def clean():
    clean_build()
    clean_pyc()


class LocalRestoreError(Exception):
    """The local restore was refused or failed; the message says what state was left behind."""


_LOCAL_DB_NAME_PATTERN = re.compile(r"[a-z_][a-z0-9_]*")
_RESTORE_STAGING_SUFFIX = "_restore_staging"
_RESTORE_PREVIOUS_SUFFIX = "_restore_previous"
# PostgreSQL truncates identifiers to 63 bytes; keep room for the longest suffix.
_LOCAL_DB_NAME_MAX_LENGTH = 63 - len(_RESTORE_PREVIOUS_SUFFIX)
_PSQL = ["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1"]


def _validate_local_db_name(local_db_name: str) -> None:
    if not _LOCAL_DB_NAME_PATTERN.fullmatch(local_db_name) or len(local_db_name) > _LOCAL_DB_NAME_MAX_LENGTH:
        raise LocalRestoreError(
            f"refusing to restore into {local_db_name!r}: use a lowercase name made of letters, digits and "
            f"underscores, at most {_LOCAL_DB_NAME_MAX_LENGTH} characters long"
        )


def _maintenance_sql(sql: str, *, capture: bool = False) -> str:
    """Run one statement against the local maintenance database and fail on any SQL error."""
    result = subprocess.run(
        [*_PSQL, "-A", "-t", "-d", "postgres", "-c", sql],
        check=True,
        stdout=subprocess.PIPE if capture else None,
        text=True,
    )
    return (result.stdout or "").strip() if capture else ""


def _local_database_exists(name: str) -> bool:
    # ``name`` passed _validate_local_db_name, so it cannot contain a quote.
    return _maintenance_sql(f"SELECT 1 FROM pg_database WHERE datname = '{name}'", capture=True) == "1"


def _check_local_restore_preconditions(local_db_name: str, replace_existing: bool) -> None:
    """Refuse a restore that is not explicitly confirmed or that would overwrite recovery data.

    Runs before the production dump is fetched and never changes anything.
    """
    _validate_local_db_name(local_db_name)
    staging = local_db_name + _RESTORE_STAGING_SUFFIX
    previous = local_db_name + _RESTORE_PREVIOUS_SUFFIX
    if _local_database_exists(previous):
        raise LocalRestoreError(
            f"recovery database {previous} exists, so an earlier restore was interrupted during the switch. "
            f"If {local_db_name} is missing, bring the old data back with "
            f'`psql -d postgres -c "ALTER DATABASE {previous} RENAME TO {local_db_name}"`; '
            f"if {local_db_name} is fine, remove the recovery copy with `dropdb {previous}`. Then rerun."
        )
    if _local_database_exists(staging):
        raise LocalRestoreError(
            f"staging database {staging} is left over from an interrupted restore. "
            f"It holds only restored dump data; remove it with `dropdb {staging}` and rerun."
        )
    if _local_database_exists(local_db_name) and not replace_existing:
        raise LocalRestoreError(
            f"local database {local_db_name} already exists and would be replaced. "
            "Rerun with --replace-existing to confirm, or pass another --local-db-name."
        )


def _verify_dump_file(backup_path: Path) -> None:
    """Check the dump is a complete gzip stream that looks like a finished pg_dump."""
    if not backup_path.is_file() or backup_path.stat().st_size == 0:
        raise LocalRestoreError(f"dump {backup_path} is missing or empty; the local database was not touched")
    tail: collections.deque[bytes] = collections.deque(maxlen=20)
    try:
        with gzip.open(backup_path, "rb") as dump:
            for line in dump:
                tail.append(line)
    except (OSError, EOFError, zlib.error) as error:
        raise LocalRestoreError(
            f"dump {backup_path} is not a complete gzip file ({error}); the local database was not touched"
        ) from error
    if not any(line.startswith(b"-- PostgreSQL database dump complete") for line in tail):
        raise LocalRestoreError(
            f"dump {backup_path} does not end with the pg_dump completion marker, so it is truncated; "
            "the local database was not touched"
        )


def _drop_staging_database(staging: str) -> None:
    result = subprocess.run(["dropdb", "--if-exists", staging], check=False)
    if result.returncode:
        print(f"could not remove staging database {staging}; remove it with `dropdb {staging}`")


def _restore_dump_into_local_database(backup_path: Path, local_db_name: str, replace_existing: bool) -> None:
    """Load the dump into a staging database and switch it in only after a complete load.

    The existing local database is never dropped before the replacement is loaded and
    checked. During the switch it is kept under the recovery name and removed last.
    """
    _check_local_restore_preconditions(local_db_name, replace_existing)
    _verify_dump_file(backup_path)
    staging = local_db_name + _RESTORE_STAGING_SUFFIX
    previous = local_db_name + _RESTORE_PREVIOUS_SUFFIX

    subprocess.run(["createdb", staging], check=True)
    try:
        load = f"gunzip -c {shlex.quote(str(backup_path))} | psql -X -q -v ON_ERROR_STOP=1 -d {shlex.quote(staging)}"
        print(load)
        subprocess.run(["bash", "-o", "pipefail", "-c", load], check=True, stdout=subprocess.DEVNULL)
        table_count = subprocess.run(
            [*_PSQL, "-A", "-t", "-d", staging, "-c", "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'"],
            check=True,
            stdout=subprocess.PIPE,
            text=True,
        ).stdout.strip()
        if not table_count.isdigit() or int(table_count) == 0:
            raise LocalRestoreError(f"dump {backup_path} restored no tables")
    except (subprocess.CalledProcessError, LocalRestoreError) as error:
        _drop_staging_database(staging)
        raise LocalRestoreError(
            f"loading {backup_path} failed ({error}); the local database {local_db_name} was not touched"
        ) from error
    except BaseException:
        _drop_staging_database(staging)
        raise

    # Re-check right before the switch: the confirmation must cover the database that is replaced.
    had_existing = _local_database_exists(local_db_name)
    if had_existing and not replace_existing:
        _drop_staging_database(staging)
        raise LocalRestoreError(
            f"local database {local_db_name} appeared during the restore and was not touched; "
            "rerun with --replace-existing to replace it"
        )
    if had_existing:
        try:
            _maintenance_sql(f'ALTER DATABASE "{local_db_name}" RENAME TO "{previous}"')
        except subprocess.CalledProcessError as error:
            _drop_staging_database(staging)
            raise LocalRestoreError(
                f"could not set aside {local_db_name} (close open connections to it and rerun); " "it was not changed"
            ) from error
    try:
        _maintenance_sql(f'ALTER DATABASE "{staging}" RENAME TO "{local_db_name}"')
    except subprocess.CalledProcessError as error:
        if not had_existing:
            raise LocalRestoreError(
                f"could not rename {staging} to {local_db_name}; the restored data is still in {staging}"
            ) from error
        try:
            _maintenance_sql(f'ALTER DATABASE "{previous}" RENAME TO "{local_db_name}"')
        except subprocess.CalledProcessError:
            raise LocalRestoreError(
                f"the switch failed half way: the previous data is in {previous} and the restored data in "
                f'{staging}. Recover the previous data with `psql -d postgres -c "ALTER DATABASE {previous} '
                f'RENAME TO {local_db_name}"`'
            ) from error
        _drop_staging_database(staging)
        raise LocalRestoreError(
            f"could not switch the restored data in; {local_db_name} was put back unchanged"
        ) from error
    if had_existing:
        result = subprocess.run(["dropdb", previous], check=False)
        if result.returncode:
            print(
                f"restore finished, but the previous data is still in {previous}; "
                f"remove it with `dropdb {previous}` before the next restore"
            )


def _fetch_production_dump(
    ssh_target: str, production_db_user: str, production_db_name: str, backup_path: Path
) -> None:
    remote_dump_pipeline = (
        "set -o pipefail; "
        f"sudo -u {shlex.quote(production_db_user)} "
        f"pg_dump --no-owner --no-privileges {shlex.quote(production_db_name)} | gzip -c"
    )
    remote_dump_command = f"bash -lc {shlex.quote(remote_dump_pipeline)}"
    print(f"Creating production backup via SSH: {ssh_target}:{production_db_name}")
    try:
        with backup_path.open("wb") as backup_file:
            subprocess.run(["ssh", ssh_target, remote_dump_command], stdout=backup_file, check=True)
    except BaseException:
        backup_path.unlink(missing_ok=True)
        raise


def _honcho_is_running() -> bool:
    import psutil

    for proc in psutil.process_iter(["pid", "name", "username"]):
        try:
            if "honcho" in " ".join(proc.cmdline()):
                return True
        except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
            # ignore processes that we cannot observe
            pass
    return False


@cli.command()
def production_db_to_local(
    production_host: str = typer.Option("wersdoerfer.de", help="SSH host for the production server."),
    production_ssh_user: str = typer.Option("root", help="SSH user for the production server."),
    production_db_name: str = typer.Option("homepage", help="Production PostgreSQL database name."),
    production_db_user: str = typer.Option("postgres", help="Remote system user allowed to dump PostgreSQL."),
    local_db_name: str = typer.Option("homepage", help="Local PostgreSQL database name to restore into."),
    replace_existing: bool = typer.Option(
        False,
        "--replace-existing",
        help="Confirm that an existing local database with this name may be replaced.",
    ),
):
    """
    Fetch a production PostgreSQL dump over SSH and restore it locally.

    The dump is loaded into a staging database first. An existing local database
    is only replaced with --replace-existing, and only after the complete dump
    loaded without an SQL error.

    Make sure only the database is running using:
      just postgres
    """
    if _honcho_is_running():
        print("please stop honcho first and start a single postgres db with just postgres")
        sys.exit(1)

    try:
        _check_local_restore_preconditions(local_db_name, replace_existing)
    except LocalRestoreError as error:
        print(f"restore refused: {error}")
        raise typer.Exit(1) from error

    backups_dir = get_project_root() / "backups"
    backups_dir.mkdir(exist_ok=True)
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d-%H%M%S")
    backup_path = backups_dir / f"{timestamp}_{production_db_name}.sql.gz"
    ssh_target = f"{production_ssh_user}@{production_host}"
    _fetch_production_dump(ssh_target, production_db_user, production_db_name, backup_path)

    try:
        _restore_dump_into_local_database(backup_path, local_db_name, replace_existing)
    except LocalRestoreError as error:
        print(f"local restore failed: {error}")
        print(f"production backup was saved at {backup_path}")
        raise typer.Exit(1) from error
    print(backup_path)


def _committed_git_sources(project_root: Path, packages: tuple[str, ...]) -> dict[str, dict]:
    """The Git sources of the packages in the committed ``pyproject.toml``: their pins stand only there."""
    args = ["git", "show", "HEAD:./pyproject.toml"]
    try:
        shown = subprocess.run(args, cwd=project_root, capture_output=True, text=True, check=True).stdout
        sources = tomllib.loads(shown)["tool"]["uv"]["sources"]
        missing = [name for name in packages if "git" not in sources.get(name, {})]
    except (OSError, subprocess.CalledProcessError, tomllib.TOMLDecodeError, KeyError) as error:
        print(f"source switch failed: no sources in the committed pyproject.toml ({error}); nothing was changed.")
        raise typer.Exit(1) from error
    if missing:
        print(f"source switch failed: no committed Git source for {', '.join(missing)}; nothing was changed.")
        raise typer.Exit(1)
    return {name: sources[name] for name in packages}


def _sync_environment(args: list[str], pyproject_path: Path) -> None:
    """Run ``uv sync`` and exit with status 1 when it fails; ``pyproject.toml`` is not rolled back."""
    try:
        returncode = subprocess.run(args).returncode
    except OSError as error:
        returncode = 1
        detail = f"could not be started ({error})"
    else:
        detail = f"exited with status {returncode}"
    if returncode != 0:
        print(
            f"source switch failed: `{' '.join(args)}` {detail}, so the installed environment was NOT updated. "
            f"{pyproject_path} keeps the new source entries; fix the problem and rerun this command, "
            "or run the opposite switch command to go back. Start it with `uv run --no-sync commands.py ...`: "
            "a plain `uv run` syncs first and fails the same way."
        )
        raise typer.Exit(1)


@cli.command()
def switch_to_dev_environment():
    """
    Switch to development mode using local editable packages.

    Modifies pyproject.toml to use local paths in tool.uv.sources.
    """
    project_root = get_project_root()
    projects_dir = project_root.parent
    pyproject_path = project_root / "pyproject.toml"

    # Define local package mappings
    packages = [
        ("cast-vue", projects_dir / "cast-vue"),
        ("cast-react", projects_dir / "cast-react"),
        ("cast-webcomponents", projects_dir / "cast-webcomponents"),
        ("cast-svelte", projects_dir / "cast-svelte"),
        ("cast-bootstrap5", projects_dir / "cast-bootstrap5"),
        ("django-cast", projects_dir / "django-cast"),
        ("django-indieweb", projects_dir / "django-indieweb"),
        ("django-resume", projects_dir / "django-resume"),
    ]

    print("Switching to local development sources in pyproject.toml...")

    updates: dict[str, dict] = {}
    for package_name, package_path in packages:
        if package_path.exists():
            print(f"✓ {package_name} -> {package_path}")
            updates[package_name] = {"path": f"../{package_path.name}", "editable": True}
        else:
            print(f"Warning: {package_path} does not exist, skipping")

    if updates:
        _replace_uv_sources(pyproject_path, updates)

        print("\nRunning uv sync to apply changes...")
        _sync_environment(["uv", "sync"], pyproject_path)

        print("\nDevelopment environment activated!")
        print("Local packages are now installed in editable mode.")
        print("Changes to the source code will be reflected immediately.")
        print("\nIMPORTANT: Remember to run prek hooks before committing!")
        print("To switch back to git sources, run: uv run commands.py switch-to-git-sources")


@cli.command()
def switch_to_git_sources():
    """
    Switch back to git sources from local development mode.

    Restores the git sources of the committed pyproject.toml, with their pins.
    """
    project_root = get_project_root()
    pyproject_path = project_root / "pyproject.toml"

    packages = (
        "cast-vue",
        "cast-react",
        "cast-webcomponents",
        "cast-svelte",
        "cast-bootstrap5",
        "django-cast",
        "django-indieweb",
        "django-resume",
    )

    print("Restoring git sources in pyproject.toml...")
    sources = _committed_git_sources(project_root, packages)
    _replace_uv_sources(pyproject_path, sources)
    for package_name, git_source in sources.items():
        print(f"✓ {package_name} -> {git_source}")

    print("\nRunning uv sync to apply changes...")
    _sync_environment(["uv", "sync", "--reinstall"], pyproject_path)

    print("\nSwitched back to git sources!")
    print("All packages are now installed from their git repositories.")


@cli.command()
def recreate_resume_tables():
    """
    Drop and recreate the tables of the resume app.
    """
    subprocess.call(["python", "manage.py", "migrate", "resume", "zero"])
    subprocess.call(["rm", "-r", "homepage/resume/migrations/"])
    subprocess.call(["python", "manage.py", "makemigrations", "resume"])
    subprocess.call(["python", "manage.py", "migrate", "resume"])


if __name__ == "__main__":
    cli()
