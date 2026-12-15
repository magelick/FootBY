import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("FOOTBY_SECRET_KEY")
if not SECRET_KEY:
    raise ImproperlyConfigured("FOOTBY_SECRET_KEY must be configured")
DEBUG = os.environ.get("FOOTBY_DEBUG", "0") == "1"
ALLOWED_HOSTS = os.environ.get("FOOTBY_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "allauth",
    "allauth.account",
    "rest_framework",
    "drf_spectacular",
    "accounts",
    "teams",
    "players",
    "assessments",
    "parent_access",
    "privacy",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
WSGI_APPLICATION = "config.wsgi.application"

if os.environ.get("FOOTBY_DB_PASSWORD"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("FOOTBY_DB_NAME", "footby"),
            "USER": os.environ.get("FOOTBY_DB_USER", "footby"),
            "PASSWORD": os.environ["FOOTBY_DB_PASSWORD"],
            "HOST": os.environ.get("FOOTBY_DB_HOST", "127.0.0.1"),
            "PORT": os.environ.get("FOOTBY_DB_PORT", "55432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:" if os.environ.get("CI") else BASE_DIR / "db.sqlite3",
        }
    }

AUTH_USER_MODEL = "accounts.CustomUser"
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "ru"
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
EMAIL_BACKEND = os.environ.get("FOOTBY_EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = os.environ.get("FOOTBY_EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("FOOTBY_EMAIL_PORT", "25"))
EMAIL_HOST_USER = os.environ.get("FOOTBY_EMAIL_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("FOOTBY_EMAIL_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("FOOTBY_EMAIL_TLS", "0") == "1"
DEFAULT_FROM_EMAIL = os.environ.get("FOOTBY_FROM_EMAIL", "noreply@footby.local")
FRONTEND_BASE_URL = os.environ.get("FOOTBY_FRONTEND_BASE_URL", "http://localhost:5173")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["accounts.authentication.ActiveSessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "accounts.api_exception_handler.exception_handler",
    "DEFAULT_THROTTLE_CLASSES": ["accounts.throttles.BurstAnonThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon_burst": "30/min", "auth_sensitive": "5/min"},
}
SPECTACULAR_SETTINGS = {"TITLE": "FootBY Core API", "VERSION": "1.0.0", "COMPONENT_SPLIT_REQUEST": True}

PRIVATE_MEDIA_ROOT = os.environ.get("FOOTBY_PRIVATE_MEDIA_ROOT", BASE_DIR / "private_media")

FOOTBY_PARENT_ACCESS_POLICY = "core.access.parent_policy"
FOOTBY_ASSESSMENT_CONTEXT = "core.access.assessment_context"
FOOTBY_PRIVACY_DOMAIN = "core.access.AccessDomain"
CSRF_FAILURE_VIEW = "core.middleware.csrf_failure"
MIDDLEWARE.insert(0, "core.middleware.ApiResponseMiddleware")
# Explicit deployment inputs; an approved policy is never fabricated by the app.
if os.environ.get("FOOTBY_PRIVACY_DOMAIN"):
    FOOTBY_PRIVACY_DOMAIN = os.environ["FOOTBY_PRIVACY_DOMAIN"]
if os.environ.get("FOOTBY_PRIVACY_POLICY"):
    import json

    FOOTBY_PRIVACY_POLICY = json.loads(os.environ["FOOTBY_PRIVACY_POLICY"])
if os.environ.get("FOOTBY_EMAIL_FILE_PATH"):
    EMAIL_FILE_PATH = os.environ["FOOTBY_EMAIL_FILE_PATH"]

MIDDLEWARE.insert(0, "accounts.middleware.PrivateApiCache")
