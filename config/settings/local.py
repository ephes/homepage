"""
Local settings

- Run in Debug mode

- Use console backend for emails

- Add Django Debug Toolbar
- Add django-extensions as app
"""

from pathlib import Path

import cast_react
import cast_svelte

from .base import *  # noqa

# DEBUG
# ------------------------------------------------------------------------------
DEBUG = env.bool("DJANGO_DEBUG", default=True)
TEMPLATES[0]["OPTIONS"]["debug"] = DEBUG

# SECRET CONFIGURATION
# ------------------------------------------------------------------------------
# See: https://docs.djangoproject.com/en/dev/ref/settings/#secret-key
# Note: This key only used for development and testing.
SECRET_KEY = env("DJANGO_SECRET_KEY", default="4O#eX5fk:<k{G6R~<[g9WblV4*<HjVHFyHm.$HQkq~/#x8`CW+")

# Mail settings
# ------------------------------------------------------------------------------

EMAIL_PORT = 1025

EMAIL_HOST = "localhost"
EMAIL_BACKEND = env("DJANGO_EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")


# Preview of the imprint and the privacy policy (docs/legal.rst)
HOMEPAGE_LEGAL_PAGES = env.bool("DJANGO_HOMEPAGE_LEGAL_PAGES", default=False)

# No task worker runs here, so publishing creates the image sizes itself.
CAST_RENDITION_TASK_BACKEND = "default"

# CACHING
# ------------------------------------------------------------------------------
# CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": ""}}
# CACHES = {
#     "default": {
#         "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
#         "LOCATION": "/var/tmp/django_cache",
#         "TIMEOUT": 600,
#         "OPTIONS": {"MAX_ENTRIES": 10000},
#     }
# }
# CACHE_MIDDLEWARE_ALIAS = "default"
# CACHE_MIDDLEWARE_SECONDS = 600
# CACHE_MIDDLEWARE_KEY_PREFIX = "homepage"


# django-debug-toolbar
# ------------------------------------------------------------------------------
# MIDDLEWARE += [
#     "debug_toolbar.middleware.DebugToolbarMiddleware",
# ]
# INSTALLED_APPS += [
#     "debug_toolbar",
# ]
INTERNAL_IPS = [
    "127.0.0.1",
    "10.0.2.2",
]


import os
import socket

DEBUG_TOOLBAR_CONFIG = {
    "DISABLE_PANELS": [
        "debug_toolbar.panels.redirects.RedirectsPanel",
    ],
    "SHOW_TEMPLATE_CONTEXT": True,
}

# TESTING
# ------------------------------------------------------------------------------
TEST_RUNNER = "django.test.runner.DiscoverRunner"

# Your local stuff: Below this line define 3rd party library settings
# ------------------------------------------------------------------------------

# logging
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
        },
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": os.getenv("DJANGO_LOG_LEVEL", "INFO"),
        },
        "homepage": {
            "handlers": [
                "console",
            ],
            "propagate": True,
            "level": "DEBUG",
        },
        "cast": {
            "handlers": [
                "console",
            ],
            "propagate": True,
            "level": "DEBUG",
        },
        "indieweb": {
            "handlers": [
                "console",
            ],
            "propagate": True,
            "level": "DEBUG",
        },
    },
}

# SITE CONFIGURATION
# ------------------------------------------------------------------------------
# Hosts/domain names that are valid for this site
# See https://docs.djangoproject.com/en/dev/ref/settings/#allowed-hosts
# Local names only (".localhost" covers design.localhost for the portfolio host).
# Set DJANGO_ALLOWED_HOSTS (and DJANGO_RUNSERVER_ADDR=0.0.0.0) to test from another device.
ALLOWED_HOSTS = env.list(
    "DJANGO_ALLOWED_HOSTS",
    default=["localhost", "127.0.0.1", "[::1]", ".localhost"],
)
# END SITE CONFIGURATION

# Django Vite
DJANGO_VITE_ASSETS_PATH = "need to be set but doesn't matter"

DJANGO_VITE = {
    "cast_vue": {
        "dev_mode": True,
    },
    # The React theme ships its built bundle; no Vite dev server needed.
    "cast_react": {
        "dev_mode": False,
        "static_url_prefix": "cast_react/",
        "manifest_path": Path(cast_react.__file__).parent / "static" / "cast_react" / "manifest.json",
    },
    "cast_svelte": {
        "dev_mode": False,
        "static_url_prefix": "cast_svelte/",
        "manifest_path": Path(cast_svelte.__file__).parent / "static" / "cast_svelte" / "manifest.json",
    },
    "cast-bootstrap5": {
        "dev_mode": True,
        "dev_server_port": 5174,
    },
    "cast": {
        "dev_mode": True,
    },
}

# Override INDIEWEB_ME_URL for local development
INDIEWEB_ME_URL = env("INDIEWEB_ME_URL", default="http://localhost:8000")
