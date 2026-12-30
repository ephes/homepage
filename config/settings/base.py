"""
Django settings for Homepage project.

For more information on this file, see
https://docs.djangoproject.com/en/dev/topics/settings/

For the full list of settings and their values, see
https://docs.djangoproject.com/en/dev/ref/settings/
"""

from base64 import b64encode
from hashlib import sha256
from pathlib import Path

import environ
from cast_bootstrap5.csp import COLOR_MODE_SCRIPT_HASH
from cast_svelte.csp import COLOR_SCHEME_SCRIPT_HASH
from cast_vue.csp import COLOR_SCHEME_SCRIPT_HASH as VUE_COLOR_SCHEME_SCRIPT_HASH
from django.utils.csp import CSP

ROOT_DIR = environ.Path(__file__) - 3  # (homepage/config/settings/base.py - 3 = homepage/)
APPS_DIR = ROOT_DIR.path("homepage")

# Load operating system environment variables and then prepare to use them
env = environ.Env()

# .env file, should load only in development environment
READ_DOT_ENV_FILE = env.bool("DJANGO_READ_DOT_ENV_FILE", default=True)

if READ_DOT_ENV_FILE:
    # Operating System Environment variables have precedence over variables defined in the .env file,
    # that is to say variables from the .env files will only be used if not defined
    # as environment variables.
    env_file = str(ROOT_DIR.path(".env"))
    env.read_env(env_file)
    print("The .env file has been loaded. See base.py for more information")

# APP CONFIGURATION
# ------------------------------------------------------------------------------
DJANGO_APPS = [
    # Default Django apps:
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.postgres",
    "django.contrib.sessions",
    "django.contrib.sites",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Useful template tags:
    # 'django.contrib.humanize',
    # Admin
    "django.contrib.admin",
    "django.contrib.sitemaps",
]
THIRD_PARTY_APPS = [
    "crispy_forms",  # Form layouts
    "crispy_bootstrap5",
    "allauth",  # registration
    "allauth.account",  # registration
    "allauth.socialaccount",  # registration
    "rest_framework",
    "rest_framework.authtoken",
    "django_filters",  # filter posts
    "django_extensions",  # shell_plus etc
    "django_tasks",
    "django_tasks_db",
    "indieweb",  # indieauth etc
    "cast.comments.apps.CastCommentsConfig",  # must be before django_comments
    "threadedcomments",
    "django_comments",
    "storages",  # store media on s3
    "wagtail.contrib.forms",
    "wagtail.contrib.settings",
    "wagtail.contrib.redirects",
    "wagtail.contrib.sitemaps",
    "wagtail.embeds",
    "wagtail.sites",
    "wagtail.users",
    "wagtail.snippets",
    "wagtail.documents",
    "wagtail.images",
    "wagtail.search",
    "wagtail.admin",
    "wagtail",
    "modelcluster",
    "taggit",
    "cast_bootstrap5.apps.CastBootstrap5Config",  # cast_bootstrap5 theme
    "cast",  # blog/podcast package
    "cast_vue.apps.CastVueConfig",  # cast_vue theme
    "cast_react.apps.CastReactConfig",  # cast_react theme
    "cast_webcomponents.apps.CastWebcomponentsConfig",  # cast_webcomponents theme
    "cast_svelte.apps.CastSvelteConfig",  # cast_svelte theme
    "django_vite",  # cast_vue and cast_react themes
    "django_resume.apps.ResumeConfig",  # django-resume
]

# Apps specific for this project go here.
LOCAL_APPS = [
    # custom users app
    "homepage.users.apps.UsersConfig",
    "homepage.fedi.apps.FediConfig",
    "homepage.core.apps.CoreConfig",
    "homepage.portfolio.apps.PortfolioConfig",
    "homepage.micropub",
    # Your stuff: custom apps go here
]

# See: https://docs.djangoproject.com/en/dev/ref/settings/#installed-apps
INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# TASK CONFIGURATION
# ------------------------------------------------------------------------------
# Use the in-process ImmediateBackend for default tasks. Route long-running
# Voxhelm transcript completion to the database-backed worker alias.
TASKS = {
    "default": {
        "BACKEND": "django_tasks.backends.immediate.ImmediateBackend",
    },
    "cast_transcripts": {
        "BACKEND": "django_tasks_db.DatabaseBackend",
    },
}
# django-cast's newsletter confirmation mails and mailings run on the same
# database worker (``db_worker --backend cast_transcripts``), never inside the
# web request. The newsletter itself stays off until it is enabled in the
# Wagtail site settings (docs/newsletter.rst).
CAST_NEWSLETTER_TASK_BACKEND = "cast_transcripts"
# The same worker creates the image sizes of a published post and of a replaced
# image, so publishing and saving do not wait for them.
CAST_RENDITION_TASK_BACKEND = "cast_transcripts"
# With an address and a key, a separate service (Mediahelm) makes the image sizes and converts
# videos, and this worker only sends and fetches the files. Both empty: the site makes image
# sizes itself, and videos stay as they were uploaded (docs/deploy.rst, "Conversion Service").
CAST_MEDIAHELM_API_BASE = env("CAST_MEDIAHELM_API_BASE", default="")
CAST_MEDIAHELM_API_KEY = env("CAST_MEDIAHELM_API_KEY", default="")
# Newsletter mail leaves only with a sender of its own set in the Newsletter
# settings, never from DEFAULT_FROM_EMAIL (the fallback of a blank sender).
CAST_NEWSLETTER_MAILER = "homepage.core.newsletter.ConfiguredSenderEmailBackend"

# MIDDLEWARE CONFIGURATION
# ------------------------------------------------------------------------------
MIDDLEWARE = [
    # "django.middleware.cache.UpdateCacheMiddleware",  # caching
    "django.middleware.security.SecurityMiddleware",
    # Content-Security-Policy-Report-Only (SECURE_CSP_REPORT_ONLY below)
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "homepage.portfolio.hosts.PortfolioHostMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    # The language of the pages in PATH_LANGUAGES. Below the cache for guests, which production puts further up.
    "homepage.core.language.path_language",
    "django.middleware.common.CommonMiddleware",
    # No analytics and an origin-only referrer on newsletter links (docs/newsletter.rst).
    # Below CommonMiddleware, so a changed body gets its Content-Length there;
    # above CsrfViewMiddleware, so its error pages are covered too.
    "homepage.core.newsletter.newsletter_link_privacy",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "wagtail.contrib.redirects.middleware.RedirectMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    # "django.middleware.cache.FetchFromCacheMiddleware",  # caching
]

# Hosts that serve the portfolio as its own Wagtail site, with pages below / instead of /blogs/.
PORTFOLIO_HOSTS = env.list("DJANGO_PORTFOLIO_HOSTS", default=[])

# The main site's /impressum/ and /datenschutz/ and their footer links (docs/legal.rst).
# Off, these paths answer 404 there. The portfolio's own legal pages do not depend on it.
HOMEPAGE_LEGAL_PAGES = False

# MIGRATIONS CONFIGURATION
# ------------------------------------------------------------------------------
MIGRATION_MODULES = {"sites": "homepage.contrib.sites.migrations"}

# DEBUG
# ------------------------------------------------------------------------------
# See: https://docs.djangoproject.com/en/dev/ref/settings/#debug
DEBUG = env.bool("DJANGO_DEBUG", False)

# FIXTURE CONFIGURATION
# ------------------------------------------------------------------------------
# See: https://docs.djangoproject.com/en/dev/ref/settings/#std:setting-FIXTURE_DIRS
FIXTURE_DIRS = (str(APPS_DIR.path("fixtures")),)

# EMAIL CONFIGURATION
# ------------------------------------------------------------------------------
EMAIL_BACKEND = env("DJANGO_EMAIL_BACKEND", default="django.core.mail.backends.smtp.EmailBackend")

# MANAGER CONFIGURATION
# ------------------------------------------------------------------------------
# See: https://docs.djangoproject.com/en/dev/ref/settings/#admins
ADMINS = [
    ("""Jochen Wersdörfer""", "jochen-homepage@wersdoerfer.de"),
]

# See: https://docs.djangoproject.com/en/dev/ref/settings/#managers
MANAGERS = ADMINS

# DATABASE CONFIGURATION
# ------------------------------------------------------------------------------
# See: https://docs.djangoproject.com/en/dev/ref/settings/#databases
DATABASES = {
    "default": env.db("DATABASE_URL", default="postgres:///homepage"),
    "legacy": env.db("LEGACY_DATABASE_URL", default="postgres:///homepage_legacy"),
}
DATABASES["default"]["ATOMIC_REQUESTS"] = True
# PostgreSQL plans a query on every run unless its statement is prepared, and for these
# short queries planning often takes longer than running them. Prepare what a connection
# runs for the third time, so that PostgreSQL can keep the plan (docs/deploy.rst, "Database connections").
POSTGRES_OPTIONS = {"server_side_binding": True, "prepare_threshold": 2}
if DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql":
    DATABASES["default"].setdefault("OPTIONS", {}).update(POSTGRES_OPTIONS)


# GENERAL CONFIGURATION
# ------------------------------------------------------------------------------
# Local time zone for this installation. Choices can be found here:
# http://en.wikipedia.org/wiki/List_of_tz_zones_by_name
# although not all choices may be available on all operating systems.
# In a Windows environment this must be set to your system time zone.
TIME_ZONE = "UTC"

# See: https://docs.djangoproject.com/en/dev/ref/settings/#language-code
LANGUAGE_CODE = "en-us"

# Pages and feeds below these paths are in another language (docs/deploy.rst, "Page Language").
PATH_LANGUAGES = {"/blogs/das_claas_und_nora_blog/": "de"}

# See: https://docs.djangoproject.com/en/dev/ref/settings/#site-id
SITE_ID = 1

# See: https://docs.djangoproject.com/en/dev/ref/settings/#use-i18n
USE_I18N = True

# See: https://docs.djangoproject.com/en/dev/ref/settings/#use-tz
USE_TZ = True

# TEMPLATE CONFIGURATION
# ------------------------------------------------------------------------------
# See: https://docs.djangoproject.com/en/dev/ref/settings/#templates
TEMPLATES = [
    {
        # See: https://docs.djangoproject.com/en/dev/ref/settings/#std:setting-TEMPLATES-BACKEND
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # See: https://docs.djangoproject.com/en/dev/ref/settings/#template-dirs
        "DIRS": [
            str(APPS_DIR.path("templates")),
        ],
        "OPTIONS": {
            # See: https://docs.djangoproject.com/en/dev/ref/settings/#template-debug
            "debug": DEBUG,
            # See: https://docs.djangoproject.com/en/dev/ref/settings/#template-loaders
            # https://docs.djangoproject.com/en/dev/ref/templates/api/#loader-types
            "loaders": [
                "django.template.loaders.filesystem.Loader",
                "django.template.loaders.app_directories.Loader",
            ],
            # See: https://docs.djangoproject.com/en/dev/ref/settings/#template-context-processors
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.template.context_processors.i18n",
                "django.template.context_processors.media",
                "django.template.context_processors.static",
                "django.template.context_processors.tz",
                "django.contrib.messages.context_processors.messages",
                # Your stuff: custom template context processors go here
                "cast.context_processors.site_template_base_dir",
                "homepage.core.context_processors.default_follow_links",
                "homepage.core.context_processors.legal_links",
                "homepage.core.context_processors.weeknotes_newsletter",
            ],
        },
    },
]

# STATIC FILE CONFIGURATION
# ------------------------------------------------------------------------------
# See: https://docs.djangoproject.com/en/dev/ref/settings/#static-root
STATIC_ROOT = str(ROOT_DIR("staticfiles"))

# See: https://docs.djangoproject.com/en/dev/ref/settings/#static-url
STATIC_URL = "/static/"

# See: https://docs.djangoproject.com/en/dev/ref/contrib/staticfiles/#std:setting-STATICFILES_DIRS
STATICFILES_DIRS = [
    str(APPS_DIR.path("static")),
]

# See: https://docs.djangoproject.com/en/dev/ref/contrib/staticfiles/#staticfiles-finders
STATICFILES_FINDERS = [
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
]

# MEDIA CONFIGURATION
# ------------------------------------------------------------------------------
# See: https://docs.djangoproject.com/en/dev/ref/settings/#media-root
MEDIA_ROOT = str(APPS_DIR("media"))

# URL Configuration
# ------------------------------------------------------------------------------
ROOT_URLCONF = "config.urls"

# See: https://docs.djangoproject.com/en/dev/ref/settings/#wsgi-application
WSGI_APPLICATION = "config.wsgi.application"

# PASSWORD STORAGE SETTINGS
# ------------------------------------------------------------------------------
# See https://docs.djangoproject.com/en/dev/topics/auth/passwords/#using-argon2-with-django
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
    "django.contrib.auth.hashers.BCryptPasswordHasher",
]

# PASSWORD VALIDATION
# https://docs.djangoproject.com/en/dev/ref/settings/#auth-password-validators
# ------------------------------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# AUTHENTICATION CONFIGURATION
# ------------------------------------------------------------------------------
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
    # "indieweb.auth.backends.IndieAuthBackend",  # TODO: Enable when available in django-indieweb
]

# Some really nice defaults
# Updated to use new non-deprecated settings
ACCOUNT_LOGIN_METHODS = {"username"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "username*", "password1*", "password2*"]
ACCOUNT_EMAIL_VERIFICATION = "mandatory"

# ACCOUNT_ALLOW_REGISTRATION = env.bool('DJANGO_ACCOUNT_ALLOW_REGISTRATION', True)
ACCOUNT_ALLOW_REGISTRATION = False
ACCOUNT_ADAPTER = "homepage.users.adapters.AccountAdapter"
SOCIALACCOUNT_ADAPTER = "homepage.users.adapters.SocialAccountAdapter"
# allauth's per-IP rate limits (login, failed login, password reset) must key on
# the visitor, not on Traefik's local address: otherwise one client exhausts
# them for everybody. Same knob as REST_FRAMEWORK["NUM_PROXIES"]: Traefik is the
# only reverse proxy and appends the client address; requests without
# X-Forwarded-For fall back to REMOTE_ADDR. See docs/admin_login_throttle.rst.
ALLAUTH_TRUSTED_PROXY_COUNT = env.int("DJANGO_NUM_PROXIES", default=1)

# Custom user app defaults
# Select the correct user model
AUTH_USER_MODEL = "users.User"
LOGIN_REDIRECT_URL = "users:redirect"
LOGIN_URL = "account_login"

# SLUGLIFIER
AUTOSLUG_SLUGIFY_FUNCTION = "slugify.slugify"


# Location of root django.contrib.admin URL, use {% url 'admin:index' %}
ADMIN_URL = "admin/"

# Your common stuff: Below this line define 3rd party library settings
# ------------------------------------------------------------------------------

# REST
REST_FRAMEWORK = {
    # Use Django's standard `django.contrib.auth` permissions,
    # or allow read-only access for unauthenticated users.
    #    'DEFAULT_PERMISSION_CLASSES': [
    #        'rest_framework.permissions.DjangoModelPermissionsOrAnonReadOnly'
    #    ]
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.TokenAuthentication",
    ),
    # Rates for the admin login throttle only. No DEFAULT_THROTTLE_CLASSES
    # is set, so other API views stay unthrottled.
    # Traefik is the only reverse proxy, so the client address is the last
    # X-Forwarded-For entry. Earlier entries are client-controlled.
    "NUM_PROXIES": env.int("DJANGO_NUM_PROXIES", default=1),
    "DEFAULT_THROTTLE_RATES": {
        # Failed attempts at the Django admin, Wagtail admin and DRF
        # browsable-API logins. See docs/admin_login_throttle.rst.
        "admin_login_client": env("DJANGO_ADMIN_LOGIN_CLIENT_RATE", default="20/hour"),
        "admin_login_username": env("DJANGO_ADMIN_LOGIN_USERNAME_RATE", default="10/hour"),
    },
}

# STORAGE CONFIGURATION
# ------------------------------------------------------------------------------

AWS_ACCESS_KEY_ID = env("DJANGO_AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = env("DJANGO_AWS_SECRET_ACCESS_KEY")
AWS_STORAGE_BUCKET_NAME = env("DJANGO_AWS_STORAGE_BUCKET_NAME")
AWS_AUTO_CREATE_BUCKET = True
AWS_QUERYSTRING_AUTH = False
AWS_S3_REGION_NAME = "eu-central-1"
AWS_S3_SIGNATURE_VERSION = "s3v4"
AWS_S3_FILE_OVERWRITE = True
AWS_S3_CUSTOM_DOMAIN = env("CLOUDFRONT_DOMAIN")

from botocore.config import Config as BotocoreConfig

# Requests wait for S3, so give up soon instead of after five times 60 seconds. The read
# timeout counts while nothing arrives, not for a whole transfer. django-storages
# ignores its own signature setting next to this one.
AWS_S3_CLIENT_CONFIG = BotocoreConfig(
    connect_timeout=2,
    read_timeout=10,
    retries={"total_max_attempts": 2, "mode": "standard"},
    signature_version=AWS_S3_SIGNATURE_VERSION,
)

# Cache public media for one week. django-storages 1.14 reads object metadata
# from AWS_S3_OBJECT_PARAMETERS; the old AWS_HEADERS setting is no longer used.
# Objects uploaded before this setting keep their metadata (docs/documents.rst).
AWS_EXPIRY = 60 * 60 * 24 * 7
control = "max-age=%d, s-maxage=%d, must-revalidate" % (AWS_EXPIRY, AWS_EXPIRY)
AWS_S3_OBJECT_PARAMETERS = {"CacheControl": control}

# Backends must live outside config.settings: Django imports them by dotted
# path at runtime, and importing a settings module there re-runs its
# assignments (local.py, for example, turns on template debug).
STORAGES = {
    "default": {"BACKEND": "homepage.core.storage.CustomS3Boto3Storage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    "production": {"BACKEND": "homepage.core.storage.CustomS3Boto3Storage"},
}
MEDIA_URL = "https://s3.amazonaws.com/%s/" % AWS_STORAGE_BUCKET_NAME

# Comments
COMMENTS_APP = "cast.comments"
FLUENT_COMMENTS_EXCLUDE_FIELDS = ("email", "url", "title")
CAST_COMMENTS_ENABLED = True

# Default auto primary key field (Django 3.2)
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Cast default api page size
CAST_API_PAGE_SIZE = 100

# The blog feed carried all posts in full (5 MB raw, 744 KB gzip for 275
# posts). Feed readers keep entries they already fetched, so the newest 50 are
# enough.
CAST_BLOG_FEED_ITEM_LIMIT = 50

# "Post photos" of django-cast, a page of the CMS that makes a post of many photos,
# and its button in galleries. Off until it has been tried on a phone; production.py
# turns it on for staging.
CAST_POST_PHOTOS = False

CAST_FOLLOW_LINKS = {
    "rss": "/blogs/ephes_blog/feed/rss.xml",
    "mastodon": "https://wersdoerfer.de/@jochen",
    "github": "https://github.com/ephes",
    "linkedin": "https://www.linkedin.com/in/jochen-wersdoerfer/",
    "email": "mailto:jochen-www@wersdoerfer.de",
}

# Wagtail settings

WAGTAIL_SITE_NAME = "homepage"
WAGTAILIMAGES_MAX_UPLOAD_SIZE = 60 * 1024 * 1024
# URL path of the Wagtail admin (config/urls.py, config/urls_portfolio.py).
WAGTAILADMIN_PATH = "cms/"
# Scheme and host in front of the links in Wagtail's notification mails;
# production.py sets the public address.
WAGTAILADMIN_BASE_URL = "http://localhost:8000"
# Documents are served from the media origin, so only formats a browser does
# not run as a page there: no .html, .svg, .xml or .js (docs/documents.rst).
WAGTAILDOCS_EXTENSIONS = [
    "csv",
    "docx",
    "epub",
    "key",
    "odp",
    "ods",
    "odt",
    "pdf",
    "pptx",
    "rtf",
    "txt",
    "xlsx",
    "zip",
]
# Keeps the bulk upload forms working with the allowlist (docs/documents.rst).
WAGTAILDOCS_DOCUMENT_FORM_BASE = "homepage.core.document_forms.DocumentForm"

WAGTAILADMIN_RICH_TEXT_EDITORS = {
    "default": {
        "WIDGET": "homepage.micropub.rich_text.PhotoRichTextArea",
        "OPTIONS": {
            "features": [
                "bold",
                "italic",
                "h2",
                "h3",
                "h4",
                "ol",
                "ul",
                "hr",
                "blockquote",
                "link",
                "document-link",
                "code",
                # Keeps photos that are already in a text; adds no button.
                "photo",
            ]
        },
    },
}

# Disable wagtail post_delete_file_cleanup signal to avoid deleting files from S3
DELETE_WAGTAIL_IMAGES = False

# image compression settings
WAGTAILIMAGES_JPEG_QUALITY = 70
WAGTAILIMAGES_AVIF_QUALITY = 60

# crispy forms
CRISPY_TEMPLATE_PACK = "bootstrap5"
CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap5"

# view handling csrf failures
CSRF_FAILURE_VIEW = "cast.views.defaults.csrf_failure"

# Themes
CAST_CUSTOM_THEMES = [
    ("vue", "Vue.js"),
    ("bootstrap5", "Bootstrap 5"),
    ("react", "React"),
    ("webcomponents", "Web Components"),
    ("svelte", "Svelte"),
]

CAST_PODLOVE_PLAYER_THEMES = {
    "bootstrap5": {
        "light": {
            "tokens": {
                "brand": "#0066cc",
                "brandDark": "#004c99",
                "brandDarkest": "#212529",
                "brandLightest": "#e6f0ff",
                "shadeDark": "#6c757d",
                "shadeBase": "#6c757d",
                "contrast": "#212529",
                "alt": "#ffffff",
            }
        },
        "dark": {
            "tokens": {
                "brand": "#38bdf8",
                "brandDark": "#0ea5e9",
                "brandDarkest": "#0b1f34",
                "brandLightest": "#0b1f34",
                "shadeDark": "#94a3b8",
                "shadeBase": "#94a3b8",
                "contrast": "#f8fafc",
                "alt": "#1e293b",
            }
        },
    }
}

CAST_POST_BODY_BLOCKS = {
    "overview": [
        "homepage.core.weeknotes.blocks.weeknote_links_block",
    ],
}

# IndieAuth and Micropub Configuration
# ------------------------------------------------------------------------------
INDIEWEB_ME_URL = env("INDIEWEB_ME_URL", default="http://localhost:8000")  # Your domain
# An IndieAuth sign-in may only claim the logged-in account's own profile URL
# (django-indieweb Profile.url), so no other account can sign in elsewhere as
# INDIEWEB_ME_URL. Accounts without a profile URL get "invalid me" (docs/indieweb.rst).
INDIEWEB_BIND_ME_TO_USER = env.bool("INDIEWEB_BIND_ME_TO_USER", default=True)
INDIEWEB_MICROPUB_HANDLER = "homepage.micropub.handler.CastPostMicropubHandler"
# Blog (slug) that Micropub posts go to when the client does not select one via mp-channel.
# The posting user still needs Wagtail add + publish permission on that blog.
MICROPUB_DEFAULT_BLOG_SLUG = env("MICROPUB_DEFAULT_BLOG_SLUG", default="ephes_blog")
# Uploaded photos are public: remove their GPS position or refuse them (docs/indieweb.rst).
INDIEWEB_MEDIA_SANITIZER = "homepage.micropub.media.remove_gps"

# Webmention Configuration
# ------------------------------------------------------------------------------
INDIEWEB_SPAM_CHECKER = "indieweb.interfaces.NoOpSpamChecker"  # Or implement your own spam checker
# Optional: Comment adapter to convert webmentions to comments
# INDIEWEB_COMMENT_ADAPTER = "path.to.WebmentionToCommentAdapter"
# Received Webmentions are stored and answered with 202; the source page is
# fetched and parsed by the cast_transcripts worker (docs/indieweb.rst).
INDIEWEB_WEBMENTION_ENQUEUE = "homepage.core.webmention_tasks.enqueue_webmention"
# Links of one post that are told about it. django-indieweb stops at 5 per host and 50 in
# total; pictures on CloudFront count as well. What is left out is logged.
INDIEWEB_WEBMENTION_MAX_TARGETS_PER_HOST = 20
INDIEWEB_WEBMENTION_MAX_TARGETS_PER_SOURCE = 100
# Requests per client address and method for receiving and status polling,
# counted in the default cache.
INDIEWEB_RATE_LIMITS = {
    "webmention": {"limit": 60, "window": 300},
    "webmention_status": {"limit": 120, "window": 300},
}

# Wagtail admin
# ------------------------------------------------------------------------------
# Wagtail's own password reset (/cms/password_reset/) has no rate limit, so it
# could be used to flood an address with mail. allauth's rate-limited reset at
# /accounts/password/reset/ stays available (docs/admin_login_throttle.rst).
WAGTAIL_PASSWORD_RESET_ENABLED = False

# Content-Security-Policy (report-only)
# ------------------------------------------------------------------------------
# A first, measured policy: browsers report violations to /csp-report/
# (homepage.core.csp) and block nothing. Tighten it from the logged reports
# before switching any directive to SECURE_CSP (docs/csp.rst).
# Four inline scripts set the color mode before the first paint: in cast-bootstrap5,
# cast-svelte, cast-vue and in the portfolio. Their hashes are computed from the scripts.
PORTFOLIO_HEAD_SCRIPT = Path(str(APPS_DIR)) / "portfolio" / "templates" / "portfolio" / "_head.js"
PORTFOLIO_HEAD_SCRIPT_HASH = f"'sha256-{b64encode(sha256(PORTFOLIO_HEAD_SCRIPT.read_bytes()).digest()).decode()}'"
SECURE_CSP_REPORT_ONLY = {
    "default-src": [CSP.SELF],
    "script-src": [
        CSP.SELF,
        COLOR_MODE_SCRIPT_HASH,
        COLOR_SCHEME_SCRIPT_HASH,
        VUE_COLOR_SCHEME_SCRIPT_HASH,
        PORTFOLIO_HEAD_SCRIPT_HASH,
        "https://plausible.io",
        "https://cdn.jsdelivr.net",
    ],
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE, "https://cdn.jsdelivr.net"],
    "img-src": [CSP.SELF, "data:", "https:"],
    "media-src": [CSP.SELF, f"https://{AWS_S3_CUSTOM_DOMAIN}", "https://s3.amazonaws.com"],
    "font-src": [CSP.SELF, "data:", "https://cdn.jsdelivr.net"],
    "connect-src": [CSP.SELF, "https://plausible.io"],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.SELF],
    # Wagtail's page preview frames the site from its own origin.
    "frame-ancestors": [CSP.SELF],
    "form-action": [CSP.SELF],
    "report-uri": ["/csp-report/"],
}
# Violation log lines per minute and worker process (counted in memory);
# further reports in that minute are dropped after one notice.
CSP_REPORT_LOG_LIMIT_PER_MINUTE = env.int("CSP_REPORT_LOG_LIMIT_PER_MINUTE", default=30)

# django-resume JSON Resume render themes
# ------------------------------------------------------------------------------
# Theme cache: the pinned catalog themes and the ``resumed`` renderer as npm
# packages. The deploy fills it with ``manage.py
# install_json_resume_catalog_themes`` and keeps it across rsync deploys
# (docs/deploy.rst). Resume owners cannot make the server run ``npm install``:
# DJANGO_RESUME_JSON_RESUME_ALLOW_CATALOG_THEME_INSTALL stays at its default.
DJANGO_RESUME_JSON_RESUME_THEME_DIR = env(
    "DJANGO_RESUME_JSON_RESUME_THEME_DIR", default=str(ROOT_DIR.path(".django-resume-jsonresume-themes"))
)
