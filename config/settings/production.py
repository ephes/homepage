"""
Production Configurations

- Use WhiteNoise for serving static files
- Use Amazon's S3 for storing uploaded media
- Use mailgun to send emails
- Use file-based caches
"""

import os

import sentry_sdk
from guestcache.presets import DJANGO_CAST
from sentry_sdk.integrations.django import DjangoIntegration

from homepage.core.newsletter import drop_newsletter_transactions, scrub_newsletter_tokens

from .base import *  # noqa

# SECRET CONFIGURATION
# ------------------------------------------------------------------------------
# See: https://docs.djangoproject.com/en/dev/ref/settings/#secret-key
# Raises ImproperlyConfigured exception if DJANGO_SECRET_KEY not in os.environ
SECRET_KEY = env("DJANGO_SECRET_KEY")


# This ensures that Django will be able to detect a secure connection
# properly on Heroku.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# WhiteNoise serves the static files
# https://whitenoise.readthedocs.io/en/latest/django.html#enable-whitenoise
# Exactly once, directly after SecurityMiddleware: static responses get its
# headers (nosniff, Referrer-Policy, COOP) and the HTTPS redirect, and WhiteNoise
# answers before the CSP middleware (docs/documents.rst, docs/csp.rst).
MIDDLEWARE.insert(
    MIDDLEWARE.index("django.middleware.security.SecurityMiddleware") + 1,
    "whitenoise.middleware.WhiteNoiseMiddleware",
)

# SECURITY CONFIGURATION
# ------------------------------------------------------------------------------
# See https://docs.djangoproject.com/en/dev/ref/middleware/#module-django.middleware.security
# and https://docs.djangoproject.com/en/dev/howto/deployment/checklist/#run-manage-py-check-deploy

# HSTS: 180 days with includeSubDomains, matching the Traefik headers middleware
# (ops-deploy django_site route). No preload by default: preloading is an owner
# decision that is slow to undo. See docs/deploy.rst for the upgrade path.
SECURE_HSTS_SECONDS = env.int("DJANGO_SECURE_HSTS_SECONDS", default=15552000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", default=True)
SECURE_HSTS_PRELOAD = env.bool("DJANGO_SECURE_HSTS_PRELOAD", default=False)
SECURE_CONTENT_TYPE_NOSNIFF = env.bool("DJANGO_SECURE_CONTENT_TYPE_NOSNIFF", default=True)
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"

# SITE CONFIGURATION
# ------------------------------------------------------------------------------
# Hosts/domain names that are valid for this site
# See https://docs.djangoproject.com/en/dev/ref/settings/#allowed-hosts
ALLOWED_HOSTS = env.list(
    "DJANGO_ALLOWED_HOSTS",
    default=[
        "wersdoerfer.de",
    ],
)
# Links in Wagtail's notification mails lead to the main site, the first host.
WAGTAILADMIN_BASE_URL = f"https://{ALLOWED_HOSTS[0]}"
# END SITE CONFIGURATION

INSTALLED_APPS += [
    "gunicorn",
]


# Static Assets
# ------------------------
# STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"

STORAGES["staticfiles"]["BACKEND"] = "whitenoise.storage.CompressedManifestStaticFilesStorage"
# Browsers keep files with a checksum in their name for good, all others for a minute. This
# replaces WhiteNoise's own test, which knows only the checksum of Django (12 hex digits). The
# scripts of the themes load each other under the name of the build, which has a checksum of
# 8 characters; one of them must be a digit or a capital, so that no ordinary word matches.
WHITENOISE_IMMUTABLE_FILE_TEST = (
    r"\.[0-9a-f]{12}(\.[^./]+)?$"
    r"|^/static/(cast/vite|cast_bootstrap5/vite|cast_vue|cast_react|cast_svelte)/"
    r"[^/]+-(?=[\w-]*[A-Z0-9])[\w-]{8}\.(css|js|woff2)$"
)


# EMAIL
# ------------------------------------------------------------------------------
DEFAULT_FROM_EMAIL = env("DJANGO_DEFAULT_FROM_EMAIL", default="Homepage <jochen-homepage@wersdoerfer.de>")
EMAIL_SUBJECT_PREFIX = env("DJANGO_EMAIL_SUBJECT_PREFIX", default="[Homepage]")
SERVER_EMAIL = env("DJANGO_SERVER_EMAIL", default=DEFAULT_FROM_EMAIL)

# Anymail with Mailgun
INSTALLED_APPS += [
    "anymail",
]
ANYMAIL = {
    "MAILGUN_API_KEY": env("DJANGO_MAILGUN_API_KEY"),
    "MAILGUN_SENDER_DOMAIN": env("MAILGUN_SENDER_DOMAIN"),
    # Optional override pointing at the self-hosted mailgun-relay
    # (https://mailgun.home.xn--wersdrfer-47a.de/v3). Empty / unset falls
    # back to Anymail's default https://api.mailgun.net/v3.
    "MAILGUN_API_URL": env("MAILGUN_API_URL", default="https://api.mailgun.net/v3"),
    # Seconds to connect and to wait for an answer (default: 30 each). Error mails
    # and password resets are sent while a visitor waits.
    "REQUESTS_TIMEOUT": (3, 10),
}
EMAIL_BACKEND = "anymail.backends.mailgun.EmailBackend"

# TEMPLATE CONFIGURATION
# ------------------------------------------------------------------------------
# See:
# https://docs.djangoproject.com/en/dev/ref/templates/api/#django.template.loaders.cached.Loader
TEMPLATES[0]["OPTIONS"]["loaders"] = [
    (
        "django.template.loaders.cached.Loader",
        [
            "django.template.loaders.filesystem.Loader",
            "django.template.loaders.app_directories.Loader",
        ],
    ),
]

# DATABASE CONFIGURATION
# ------------------------------------------------------------------------------

# Use the Heroku-style specification
# Raises ImproperlyConfigured exception if DATABASE_URL not in os.environ
DATABASES["default"] = env.db("DATABASE_URL")
# Keep a connection per gunicorn worker for up to a minute instead of opening one
# per request; 0 restores a new connection per request.
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DJANGO_CONN_MAX_AGE", default=60)
# Reconnect before reusing a connection closed by a PostgreSQL restart.
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
# Deliberately off, unlike base.py: requests are not wrapped in a transaction,
# so Webmentions registered with on_commit leave when the publishing code's own
# transaction commits, not when the admin request ends (docs/indieweb.rst).
# Turning it on changes that timing and is the owner's decision.
DATABASES["default"]["ATOMIC_REQUESTS"] = False
DATABASES["default"].setdefault("OPTIONS", {}).update(POSTGRES_OPTIONS)
# The hosts have no legacy database. A configured one that cannot be reached would
# keep django-resume from deleting replaced images: it looks for uses in all of them.
if not env("LEGACY_DATABASE_URL", default=""):
    del DATABASES["legacy"]

# CACHING
# ------------------------------------------------------------------------------

# REDIS_LOCATION = '{0}/{1}'.format(env('REDIS_URL', default='redis://127.0.0.1:6379'), 0)
## Heroku URL does not pass the DB number, so we parse it in
# CACHES = {
#    'default': {
#        'BACKEND': 'django_redis.cache.RedisCache',
#        'LOCATION': REDIS_LOCATION,
#        'OPTIONS': {
#            'CLIENT_CLASS': 'django_redis.client.DefaultClient',
#            'IGNORE_EXCEPTIONS': True,  # mimics memcache behavior.
#                                        # http://niwinz.github.io/django-redis/latest/#_memcached_exceptions_behavior
#        }
#    }
# }

# Caching
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": env("DJANGO_CACHE_LOCATION"),
        "TIMEOUT": 600,
        "OPTIONS": {"MAX_ENTRIES": 10000},
    },
    # Admin login counters (docs/admin_login_throttle.rst). Keep the legacy
    # alias and directory so active lockouts survive endpoint removal.
    # A separate directory keeps page-cache traffic from culling them,
    # and the high MAX_ENTRIES keeps
    # junk usernames from evicting live counters.
    "api_token_auth_throttle": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": os.path.join(env("DJANGO_CACHE_LOCATION"), "api-token-auth-throttle"),
        "OPTIONS": {"MAX_ENTRIES": 100000},
    },
}
# No cache middleware is installed, but django-cast's feed cache
# (cast.feeds.restriction_aware_cache_page) stores the RSS/Atom responses in
# CACHE_MIDDLEWARE_ALIAS under CACHE_MIDDLEWARE_KEY_PREFIX. Keep these settings.
CACHE_MIDDLEWARE_ALIAS = "default"
CACHE_MIDDLEWARE_SECONDS = 600
CACHE_MIDDLEWARE_KEY_PREFIX = "homepage"

# All web processes share one host. File locks hold a user's audio/video upload
# slot only while the upload is processed; without this directory django-cast
# falls back to a cache entry that blocks the next upload for up to two hours.
CAST_MEDIA_UPLOAD_LOCK_DIR = os.path.join(env("DJANGO_CACHE_LOCATION"), "upload-locks")

# django-indieweb rate-limit client keys. Traefik is the only reverse proxy and
# appends the client address, so the last X-Forwarded-For entry is the client;
# earlier entries are client-controlled. Same knob as REST_FRAMEWORK["NUM_PROXIES"].
# Local and test settings keep the library default 0 (REMOTE_ADDR).
INDIEWEB_RATE_LIMIT_TRUSTED_PROXY_HOPS = env.int("DJANGO_NUM_PROXIES", default=1)

# django-resume deletes the file of a replaced or removed resume image. Staging runs
# this module with a copy of the production database and the same media bucket, so
# only a site that is explicitly named production may delete (docs/deploy.rst).
DJANGO_RESUME_DELETE_REPLACED_IMAGES = env("DJANGO_SENTRY_ENVIRONMENT", default="") == "production"

# "Post photos" in the CMS is tried on staging first. Only a site that is explicitly
# named staging has it (docs/deploy.rst, "Post Photos on Staging").
CAST_POST_PHOTOS = env("DJANGO_SENTRY_ENVIRONMENT", default="") == "staging"

# Imprint and privacy policy of the main site, on staging and production (docs/legal.rst).
HOMEPAGE_LEGAL_PAGES = True

# Sentry Configuration
SENTRY_DSN = env("DJANGO_SENTRY_DSN")
# Staging runs this same settings module. Without an explicit environment the
# Sentry SDK defaults to "production", so staging incidents were indistinguishable
# from real production ones.
SENTRY_ENVIRONMENT = env("DJANGO_SENTRY_ENVIRONMENT", default="production")
sentry_sdk.init(
    dsn=SENTRY_DSN,
    environment=SENTRY_ENVIRONMENT,
    integrations=[DjangoIntegration()],
    # Set traces_sample_rate to 1.0 to capture 100%
    # of transactions for performance monitoring.
    # We recommend adjusting this value in production,
    traces_sample_rate=0.01,
    # Do not send visitor IPs, user identities, cookies or request bodies to
    # Sentry. Error reports keep stack traces and the request URL only.
    send_default_pii=False,
    max_request_body_size="never",
    # No stack locals either: they hold request data such as newsletter
    # subscriber addresses and keys (SQL parameters, view arguments). The keys
    # in confirmation and unsubscribe URLs are filtered by the hooks below.
    include_local_variables=False,
    before_send=scrub_newsletter_tokens,
    before_send_transaction=drop_newsletter_transactions,
    # By default the SDK will try to use the SENTRY_RELEASE
    # environment variable, or infer a git commit
    # SHA as release, however you may want to set
    # something more human-readable.
    # release="myapp@1.0.0",
    #
    # Profile 1 % of the sampled transactions.
    profiles_sample_rate=0.01,
)

# Logging
# Everything goes to stderr once, through the root logger's console handler
# (systemd's journal). The application loggers below have no handler of their
# own: they only lower the threshold for their records, which then propagate
# to root. DJANGO_APP_LOG_LEVEL (default INFO) sets that threshold, e.g. DEBUG
# to see django-cast's debug lines again.
APP_LOG_LEVEL = env("DJANGO_APP_LOG_LEVEL", default="INFO")
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "root": {
        "level": "WARNING",
        "handlers": [
            "console",
        ],
    },
    "formatters": {
        "verbose": {
            # Failed requests without their path, which can carry a secret.
            "class": "homepage.core.log_format.RequestFormatter",
            "format": "%(levelname)s %(asctime)s %(module)s %(process)d %(thread)d %(message)s",
        },
    },
    "handlers": {
        "console": {"level": "DEBUG", "class": "logging.StreamHandler", "formatter": "verbose"},
        # Replaces Django's handler, whose mails list the whole request.
        "mail_admins": {"level": "ERROR", "class": "homepage.core.error_mail.PrivateAdminEmailHandler"},
    },
    "loggers": {
        "django": {"level": "INFO", "handlers": ["mail_admins"]},
        "django.db.backends": {
            "level": "ERROR",
            "handlers": [
                "console",
            ],
            "propagate": False,
        },
        "django.security.DisallowedHost": {
            "level": "ERROR",
            "handlers": [
                "console",
            ],
            "propagate": False,
        },
        "cast": {"level": APP_LOG_LEVEL},
        "indieweb": {"level": APP_LOG_LEVEL},
        "homepage.micropub": {"level": APP_LOG_LEVEL},
    },
}

# Custom Admin URL, use {% url 'admin:index' %}
ADMIN_URL = env("DJANGO_ADMIN_URL")

# Your production stuff: Below this line define 3rd party library settings

# Vite
DJANGO_VITE = {
    "cast_vue": {
        "dev_mode": False,
        "static_url_prefix": "cast_vue/",
        "manifest_path": ROOT_DIR.path("staticfiles").path("cast_vue").path("manifest.json"),
    },
    "cast_react": {
        "dev_mode": False,
        "static_url_prefix": "cast_react/",
        "manifest_path": ROOT_DIR.path("staticfiles").path("cast_react").path("manifest.json"),
    },
    "cast_svelte": {
        "dev_mode": False,
        "static_url_prefix": "cast_svelte/",
        "manifest_path": ROOT_DIR.path("staticfiles").path("cast_svelte").path("manifest.json"),
    },
    "cast-bootstrap5": {
        "dev_mode": False,
        "static_url_prefix": "cast_bootstrap5/vite/",
        "manifest_path": ROOT_DIR.path("staticfiles").path("cast_bootstrap5").path("vite").path("manifest.json"),
    },
    "cast": {
        "dev_mode": False,
        "static_url_prefix": "cast/vite/",
        "manifest_path": ROOT_DIR.path("staticfiles").path("cast").path("vite").path("manifest.json"),
    },
}

# Pages for guests from memory (docs/guest_pages.rst)
# ------------------------------------------------------------------------------
# DJANGO_GUESTCACHE=False and a restart is the way back: every page is then
# rendered for its visitor. The database triggers of the cache stay unused.
#
# The rules for forms hold with and without the cache, because visitors still have
# pages from it open when it is switched off: these carry no CSRF token, and a
# comment form holds the time when it was rendered. It has to live longer than a
# page is kept (four hours) plus the time somebody reads it. Django's default is two hours.
MIDDLEWARE[MIDDLEWARE.index("django.middleware.csrf.CsrfViewMiddleware")] = "guestcache.csrf.GuestCsrf"
COMMENTS_TIMEOUT = 24 * 60 * 60
if env.bool("DJANGO_GUESTCACHE", default=True):
    INSTALLED_APPS += ["guestcache"]
    # Before everything that looks at the visitor, but after the host decides about the URLs.
    MIDDLEWARE.remove("homepage.portfolio.hosts.PortfolioHostMiddleware")
    csp = MIDDLEWARE.index("django.middleware.csp.ContentSecurityPolicyMiddleware")
    MIDDLEWARE[csp:csp] = ["homepage.portfolio.hosts.PortfolioHostMiddleware", "guestcache.middleware.GuestCache"]
    TEMPLATES[0]["OPTIONS"]["context_processors"].append("guestcache.csrf.no_token")
    GUESTCACHE = {
        **DJANGO_CAST,
        "VIEWS": DJANGO_CAST["VIEWS"] | {"home", "jochen", "katharina"},
        # No page shows these. Posts show webmentions and the start page the profiles.
        "IGNORED_TABLES": DJANGO_CAST["IGNORED_TABLES"]
        | {
            "indieweb_auth",
            "indieweb_token",
            "indieweb_webmentionoutboundtarget",
            "indieweb_webmentionsourcesnapshot",
            "indieweb_websub*",
        },
    }
    # django-cast's own feed cache of five minutes would hand on outdated feeds.
    CACHES["feeds"] = {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}
    CACHE_MIDDLEWARE_ALIAS = "feeds"
    # Hits and misses, every quarter of an hour from each process.
    LOGGING["loggers"]["guestcache"] = {"level": "INFO"}
