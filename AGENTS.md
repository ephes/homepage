# AGENTS.md - homepage

Django-based personal website/blog implementing IndieWeb standards with Wagtail CMS integration.

## Development Environment
- Python 3.12+ with uv; use `uv run` instead of activating the virtualenv
- PostgreSQL (local installation required; `just db-init` creates `databases/postgres`)
- Background tasks: django-tasks with the database backend (django-tasks-db); no Redis
- Settings in `config/settings/` (tests use `config.settings.test`); environment via django-environ

## Key Commands
- `just dev` - Start PostgreSQL and Django (most common workflow)
- `just dev-all` - Start all Procfile services (adds JupyterLab and Vite from `../django-cast/javascript`)
- `just cleanup` - Stop only this checkout's recorded development runner and its owned services
- `just test [ARGS]` - pytest via `commands.py test`
- `just coverage` - tests with coverage report
- `just db-migrate` - makemigrations + migrate
- `just shell` - `shell_plus`
- `just manage ARGS` - `manage.py`
- `just docs` - build the Sphinx docs
- `just production-db-to-local [db] [--replace-existing]` - restore a production dump locally
- `npm test` - Node tests in `tests/frontend/`

## Development Logs
- `just dev` writes the output of all services (ANSI colors stripped) to `logs/dev.log`
- Read it directly (`tail -n 100 logs/dev.log`) or use:
  - `just logs` - last 50 lines; `just logs -n 100` - last 100 lines
  - `just logs-follow` - watch the active log through rotation
  - `just logs-grep ERROR` - filter the last 50 lines for literal text, ignoring case
- Browser console messages can be read via Playwright MCP's `browser_console_messages()`

## Code Style
- prek runs the hooks from `.pre-commit-config.yaml` (CI: `uv run --locked prek run --all-files`):
  Black (line length 119), isort (Black profile), flake8 (`.flake8`), pyupgrade (`--py312-plus`),
  django-upgrade, djhtml, and the `check-uv-sources` guard
- Follow existing patterns and Django best practices; use type hints where appropriate

## Testing
- Use pytest for all tests (not Django's unittest); factory-boy for test data
- `testpaths = ["homepage"]`: tests live in `homepage/tests/` or app `tests/` directories;
  pytest runs with `--reuse-db --no-migrations`
- Outside `testpaths`: `tests/migrations` (needs `pytest --migrations --create-db tests/migrations`),
  `tests/browser` (Playwright/Chromium), `tests/frontend` (`npm test`)
- Run tests before committing changes; aim for high test coverage on new code

## Code Map
- Apps: `homepage.core` (includes webmention integration), `homepage.users`, `homepage.fedi`,
  `homepage.micropub`, `homepage.portfolio`
- Third-party: django-cast (blog/podcast), django-indieweb, Wagtail, django-allauth, django-resume
- Frontend themes: cast-bootstrap5, cast-vue, cast-react, cast-svelte, cast-webcomponents (the last
  four pinned to Git commits in `[tool.uv.sources]`)
- Static files in `homepage/static/`, templates in `homepage/templates/`

## Database
- Always create migrations for model changes
- Be careful with data migrations in production

## Deployment
- Staging: `just deploy-staging`; production: `just deploy-production`. Both run ops-control's
  `just deploy-one homepage <host>`, which deploys with pyinfra (no Ansible). Don't bypass
  ops-control by running pyinfra directly.
- The recipes deploy the local source `$PROJECTS_ROOT/homepage`, including uncommitted changes;
  `OPS_CONTROL`, `PROJECTS_ROOT` and `SOPS_AGE_KEY_FILE` can be overridden (see `docs/deploy.rst`).
- Check a deploy with `just smoke staging|production`. Staging's site is
  `homepage.staging.django-cast.com`; `staging.wersdoerfer.de` is only its SSH host and is not in
  `ALLOWED_HOSTS` (see `docs/deploy.rst`, "Hosts and Site Names")
- Use environment variables for sensitive configuration; never commit secrets
- Static files served via WhiteNoise

## Katharina's Portfolio, CV and Cover Letter: Where Content, Images and Code Live
Scope: this applies **only** to Katharina's design portfolio (`homepage.portfolio`) and to her
CV and cover letter built with the django-resume `editorial` theme. It does not apply to the
blog, podcast, IndieWeb, fediverse, other resume themes or any other part of this repository
or of django-resume.

Portfolio:

| Where | What |
|---|---|
| Database (Wagtail) | All portfolio texts; every text must be editable in Wagtail |
| Object store (Wagtail images) | All portfolio images; every image must be replaceable in Wagtail |
| This repository | All portfolio code and fixed design elements: the animated handwriting (e.g. "Let's talk about", "that's me", "together"), "Moin", fonts, linen texture, line icons |

- Field defaults in models stay neutral or empty: no personal data or editorial copy (e-mail,
  social links, profile text). Plain interface labels ("Zur Startseite") may keep a default.
- Moving content between databases (e.g. staging → production) must not require retyping it;
  it is transferred from the database, not kept as text in code.

CV and cover letter (`editorial` theme):

| Where | What |
|---|---|
| Database | All personal text: cover-letter text, address, positions, skills and every other CV content |
| Object store | Katharina's portrait photo |
| django-resume repository | Theme code and its public design elements: rotated section headings, handwritten headlines, drawn background illustrations |

- Both repositories are public on purpose; anyone may use the theme's background illustrations.

## Git Workflow
- Create feature branches for new work
- Write clear, descriptive commit messages
- Test thoroughly before pushing
- Use conventional commits format when appropriate

## Local Development with Editable Dependencies
When updating django-cast or Wagtail, check the release notes for `update_index`: a deploy does
not rebuild the search index, so start `homepage-search-index.service` once per host after it
(`docs/deploy.rst`, "Search Index").

When working on dependencies like django-cast or cast-vue:

1. Switch to local editable sources: `uv run commands.py switch-to-dev-environment`
   (rewrites `[tool.uv.sources]` in `pyproject.toml` to local paths)
2. Switch back: `uv run commands.py switch-to-git-sources`
3. The `check-uv-sources` hook blocks commits with local editable paths: it switches back to git
   sources automatically and fails, so you stage the corrected `pyproject.toml`.
