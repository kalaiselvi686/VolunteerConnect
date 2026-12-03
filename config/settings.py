
"""
Django settings for config project.
Production deployment: Render
Framework: Django 5.2
"""

from pathlib import Path
import os
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


# --------------------------------
# ENVIRONMENT CONFIGURATION
# --------------------------------

IS_RENDER = (
    os.environ.get("RENDER", "").lower() == "true"
    or bool(os.environ.get("RENDER_EXTERNAL_HOSTNAME"))
    or bool(os.environ.get("RENDER_EXTERNAL_URL"))
)

DEBUG_REQUESTED = (
    os.environ.get("DJANGO_DEBUG", "true").strip().lower()
    in {"1", "true", "yes"}
)

DEBUG = DEBUG_REQUESTED and not IS_RENDER


# --------------------------------
# SECRET KEY
# --------------------------------

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip()

if not SECRET_KEY:
    if IS_RENDER:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY is missing from Render Environment Variables."
        )
    elif DEBUG:
        SECRET_KEY = (
            "django-insecure-volunteerconnect-local-development-only-key"
        )
    else:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY must be configured when DEBUG is False."
        )


# Safe diagnostic: never print the actual secret key
print("DJANGO_SECRET_KEY detected:", bool(SECRET_KEY))
print("Render environment:", IS_RENDER)
print("Django DEBUG:", DEBUG)


# --------------------------------
# ALLOWED HOSTS
# --------------------------------

def csv_environment_values(name):
    return [
        value.strip()
        for value in os.environ.get(name, "").split(",")
        if value.strip()
    ]


RENDER_HOST = os.environ.get(
    "RENDER_EXTERNAL_HOSTNAME", ""
).strip()

ALLOWED_HOSTS = list(dict.fromkeys(
    [
        "localhost",
        "127.0.0.1",
        "testserver",
        "volunteerconnect-eb5x.onrender.com",
    ]
    + csv_environment_values("DJANGO_ALLOWED_HOSTS")
    + ([RENDER_HOST] if RENDER_HOST else [])
))


# --------------------------------
# CSRF CONFIGURATION
# --------------------------------

CSRF_TRUSTED_ORIGINS = list(dict.fromkeys(
    [
        "https://volunteerconnect-eb5x.onrender.com",
    ]
    + [
        origin.rstrip("/")
        for origin in csv_environment_values(
            "DJANGO_CSRF_TRUSTED_ORIGINS"
        )
    ]
    + ([f"https://{RENDER_HOST}"] if RENDER_HOST else [])
))


SECURE_PROXY_SSL_HEADER = (
    "HTTP_X_FORWARDED_PROTO",
    "https",
)

SECURE_SSL_REDIRECT = IS_RENDER
SESSION_COOKIE_SECURE = IS_RENDER
CSRF_COOKIE_SECURE = IS_RENDER
SECURE_HSTS_SECONDS = 31536000 if IS_RENDER else 0


# --------------------------------
# APPLICATIONS
# --------------------------------

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "volunteering.apps.VolunteeringConfig",
]


# --------------------------------
# MIDDLEWARE
# --------------------------------

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


ROOT_URLCONF = "config.urls"


# --------------------------------
# TEMPLATES
# --------------------------------

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


WSGI_APPLICATION = "config.wsgi.application"


# --------------------------------
# DATABASE
# --------------------------------

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.environ.get(
            "DATABASE_NAME",
            str(BASE_DIR / "db.sqlite3"),
        ),
        "OPTIONS": {
            "timeout": 20,
        },
    }
}


# --------------------------------
# PASSWORD VALIDATION
# --------------------------------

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


# --------------------------------
# INTERNATIONALIZATION
# --------------------------------

LANGUAGE_CODE = "en-us"

TIME_ZONE = "Asia/Kolkata"

USE_I18N = True
USE_TZ = True


# --------------------------------
# STATIC FILES
# --------------------------------

STATIC_URL = "/static/"

STATIC_ROOT = BASE_DIR / "staticfiles"

STATICFILES_DIRS = [
    BASE_DIR / "static"
]

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}


# --------------------------------
# AUTHENTICATION
# --------------------------------

AUTH_USER_MODEL = "volunteering.User"

AUTHENTICATION_BACKENDS = [
    "volunteering.backends.UsernameOrEmailBackend",
]

LOGIN_URL = "login"

LOGIN_REDIRECT_URL = "dashboard"

LOGOUT_REDIRECT_URL = "login"


# --------------------------------
# DEFAULT PRIMARY KEY
# --------------------------------

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
