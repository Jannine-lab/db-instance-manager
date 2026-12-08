import base64
import hashlib
import os
import warnings
from datetime import timedelta
from pathlib import Path

from celery.schedules import crontab
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(env_path: Path) -> None:
    """Load simple KEY=VALUE entries from a local .env file without overwriting OS env."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: list[str]) -> list[str]:
    raw = os.environ.get(name)
    if not raw:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "django-insecure-dev-only-key-change-me-in-production",
)
DEBUG = _env_bool("DJANGO_DEBUG", default=True)
ALLOWED_HOSTS = _env_list("DJANGO_ALLOWED_HOSTS", ["localhost", "127.0.0.1", "0.0.0.0", "testserver"])

# Symmetric encryption keys for EncryptedTextField (Fernet / MultiFernet).
_PLACEHOLDER_KEYS = {"", "change-me-generate-a-valid-fernet-key-before-running"}
_raw_encryption_keys = [
    k for k in _env_list("FIELD_ENCRYPTION_KEYS", []) if k not in _PLACEHOLDER_KEYS
]
if _raw_encryption_keys:
    FIELD_ENCRYPTION_KEYS = _raw_encryption_keys
elif DEBUG:
    # Deterministic dev-only Fernet key derived from SECRET_KEY so local/test runs work out-of-the-box.
    _derived = base64.urlsafe_b64encode(hashlib.sha256(SECRET_KEY.encode("utf-8")).digest()).decode("ascii")
    FIELD_ENCRYPTION_KEYS = [_derived]
    warnings.warn(
        "FIELD_ENCRYPTION_KEYS is not set; using a development key derived from SECRET_KEY. "
        "Set FIELD_ENCRYPTION_KEYS explicitly in production.",
        RuntimeWarning,
        stacklevel=1,
    )
else:
    raise ImproperlyConfigured(
        "FIELD_ENCRYPTION_KEYS must be explicitly configured when DJANGO_DEBUG is False."
    )

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    # Project apps
    "core.apps.CoreConfig",
    "instances.apps.InstancesConfig",
]

MIDDLEWARE = [
    # Placed first to measure full end-to-end request duration across all downstream middlewares and views.
    "core.middleware.RequestTimingMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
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
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# Database (SQLite by default; WAL mode & busy_timeout enabled via core.signals)
_sqlite_path = Path(os.environ.get("SQLITE_DB_PATH", str(BASE_DIR / "data" / "db.sqlite3")))
if not _sqlite_path.is_absolute():
    _sqlite_path = BASE_DIR / _sqlite_path
_sqlite_path.parent.mkdir(parents=True, exist_ok=True)

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": _sqlite_path,
        "OPTIONS": {
            "timeout": 20,
        },
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Django REST Framework
REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "core.exceptions.custom_exception_handler",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "数据库实例管理系统 API",
    "DESCRIPTION": (
        "企业内部数据库实例管理系统，提供部门/集群/实例 CRUD、"
        "TCP 端口可达性探测、12 小时自动加密密码轮换及每日 00:00 多维度统计报表。"
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

# Celery Configuration
CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0")
CELERY_RESULT_BACKEND = os.environ.get("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")
CELERY_TIMEZONE = TIME_ZONE
CELERY_ENABLE_UTC = True
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 300
CELERY_TASK_ALWAYS_EAGER = _env_bool("CELERY_TASK_ALWAYS_EAGER", default=False)
CELERY_TASK_EAGER_PROPAGATES = True

CELERY_BEAT_SCHEDULE = {
    "rotate-instance-passwords-every-12h": {
        "task": "instances.tasks.rotate_all_instance_passwords",
        "schedule": timedelta(hours=12),
    },
    "collect-daily-instance-stats-midnight": {
        "task": "instances.tasks.collect_daily_instance_stats",
        "schedule": crontab(hour=0, minute=0),
    },
}

# Domain-specific settings
TCP_PROBE_DEFAULT_TIMEOUT = float(os.environ.get("TCP_PROBE_DEFAULT_TIMEOUT", "3.0"))
TCP_PROBE_MAX_TIMEOUT = float(os.environ.get("TCP_PROBE_MAX_TIMEOUT", "10.0"))
PASSWORD_ROTATION_LENGTH = int(os.environ.get("PASSWORD_ROTATION_LENGTH", "24"))
SLOW_REQUEST_THRESHOLD_MS = float(os.environ.get("SLOW_REQUEST_THRESHOLD_MS", "500.0"))

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "[%(asctime)s] %(levelname)s %(name)s: %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
        },
    },
    "loggers": {
        "request.timing": {
            "level": "INFO",
            "propagate": True,
        },
        "instances": {
            "level": "INFO",
            "propagate": True,
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
}
