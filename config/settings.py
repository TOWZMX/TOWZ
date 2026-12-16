"""TOWZ backend settings. All configuration comes from environment variables."""
import os
import sys
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


DEBUG = env_bool("DJANGO_DEBUG", False)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "insecure-local-development-key-do-not-use-in-production"
    else:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY is required when DJANGO_DEBUG is not true.")

# "healthcheck.railway.app" is the host Railway uses for its health checks.
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1") + ["healthcheck.railway.app"]
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")
# The three web apps live on their own addresses, so the browser needs the API to name them. Exact origins only, no wildcard.
# The API uses bearer tokens (no cookies), so credentials are not allowed across origins.
CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = False

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "rest_framework_simplejwt.token_blacklist",
    "apps.core",
    "apps.accounts",
    "apps.catalogs",
    "apps.fleet",
    "apps.orders",
    "apps.billing",
    "apps.audit",
    "apps.payments",
    "apps.archivos",
    "apps.notifications",
    "corsheaders",
]

AUTH_USER_MODEL = "accounts.Usuario"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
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
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# Database: PostgreSQL through DATABASE_URL. SQLite is allowed only for local
# development (DJANGO_DEBUG=true) when DATABASE_URL is not set.
DATABASE_URL = os.environ.get("DATABASE_URL", "")
if DATABASE_URL:
    DATABASES = {"default": dj_database_url.parse(DATABASE_URL, conn_max_age=60)}
elif DEBUG:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}
else:
    raise ImproperlyConfigured("DATABASE_URL is required when DJANGO_DEBUG is not true.")

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-mx"
TIME_ZONE = "America/Monterrey"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Request size limits. JSON bodies are small; photos are limited by the editable settings in Django admin, and the
# photo endpoint refuses anything over its own cap before processing. This cap is the backstop for everything else.
DATA_UPLOAD_MAX_MEMORY_SIZE = int(os.environ.get("DATA_UPLOAD_MAX_MEMORY_SIZE", str(6 * 1024 * 1024)))
DATA_UPLOAD_MAX_NUMBER_FIELDS = 1000
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024  # larger uploads spool to a temp file instead of RAM

# The address of Django admin. Changing it (DJANGO_ADMIN_URL=gestion-xyz/) keeps scanners off the default path.
ADMIN_URL = os.environ.get("DJANGO_ADMIN_URL", "admin/").strip().lstrip("/")
if ADMIN_URL and not ADMIN_URL.endswith("/"):
    ADMIN_URL += "/"

# Rate limits live in the cache. Per-instance memory is fine for one instance; with REDIS_URL set, every instance shares the same counters.
if os.environ.get("REDIS_URL"):
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": os.environ["REDIS_URL"]}}

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    # Baseline for everything that has no throttle of its own: per signed-in user, and per address for anonymous callers.
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle", "rest_framework.throttling.UserRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {
        "anon": os.environ.get("THROTTLE_ANON", "120/min"),
        "user": os.environ.get("THROTTLE_USER", "900/min"),
        "factura": os.environ.get("THROTTLE_FACTURA", "30/min"),
        "portal": os.environ.get("THROTTLE_PORTAL", "120/min"),
        "exportar": os.environ.get("THROTTLE_EXPORTAR", "10/min"),
        "webhook": os.environ.get("THROTTLE_WEBHOOK", "600/min"),
        "tarjetas": os.environ.get("THROTTLE_TARJETAS", "20/min"),
        "sugerencias": os.environ.get("THROTTLE_SUGERENCIAS", "5/hour"),
        "login": os.environ.get("THROTTLE_LOGIN", "10/min"),
        "registro": os.environ.get("THROTTLE_REGISTRO", "5/min"),
        "correo": os.environ.get("THROTTLE_CORREO", "3/min"),
        "archivos": os.environ.get("THROTTLE_ARCHIVOS", "60/min"),
        "archivos_ver": os.environ.get("THROTTLE_ARCHIVOS_VER", "600/min"),
    },
}

if len(sys.argv) > 1 and sys.argv[1] == "test":
    # The suite makes thousands of calls from one address; rate limits have their own focused tests (accounts/tests.py).
    for _k in ("anon", "user", "factura", "portal", "exportar", "webhook", "tarjetas", "sugerencias"):
        REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"][_k] = "1000000/min"

from datetime import timedelta  # noqa: E402

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=int(os.environ.get("JWT_ACCESS_MINUTES", "15"))),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=int(os.environ.get("JWT_REFRESH_DAYS", "30"))),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
}

# Email. Provider is still open with the manager. Outside debug, mail is dropped unless a provider is configured
# (set EMAIL_HOST and friends) or EMAIL_BACKEND is chosen explicitly; confirmation links are never logged by default.
EMAIL_BACKEND = os.environ.get(
    "EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend" if DEBUG
    else ("django.core.mail.backends.smtp.EmailBackend" if os.environ.get("EMAIL_HOST") else "django.core.mail.backends.dummy.EmailBackend"),
)
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", False)  # port 465 providers; Django refuses TLS and SSL together
if EMAIL_USE_SSL:
    EMAIL_USE_TLS = False
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "10"))
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "TOWZ <confirma@towz.mx>")

# Where the links in emails point.
URL_APP_CLIENTE = os.environ.get("URL_APP_CLIENTE", "https://app.towz.mx").rstrip("/")
URL_APP_DRIVE = os.environ.get("URL_APP_DRIVE", "https://drive.towz.mx").rstrip("/")
URL_APP_CENTRAL = os.environ.get("URL_APP_CENTRAL", "https://central.towz.mx").rstrip("/")

# Social login. Keys come from the environment now; later from Central's Control Panel.
GOOGLE_CLIENT_IDS = [x.strip() for x in os.environ.get("GOOGLE_CLIENT_IDS", "").split(",") if x.strip()]
FACEBOOK_APP_ID = os.environ.get("FACEBOOK_APP_ID", "")
FACEBOOK_APP_SECRET = os.environ.get("FACEBOOK_APP_SECRET", "")

# CFDI 4.0 invoicing. CFDI_PROVEEDOR: "" = off (the endpoint answers 503), "falso" = built-in test provider (no fiscal value),
# "facturapi" = Facturapi. See docs/integrations.md for what each needs.
CFDI_PROVEEDOR = os.environ.get("CFDI_PROVEEDOR", "")
FACTURAPI_API_KEY = os.environ.get("FACTURAPI_API_KEY", "")
FACTURAPI_URL = os.environ.get("FACTURAPI_URL", "https://www.facturapi.io/v2")
CFDI_CLAVE_PROD_SERV = os.environ.get("CFDI_CLAVE_PROD_SERV", "78101803")  # SAT product/service key (accountant, 9 Dec); 78101800 is the documented fallback
CFDI_CLAVE_UNIDAD = os.environ.get("CFDI_CLAVE_UNIDAD", "E48")  # E48 = service unit
CFDI_PRECIO_INCLUYE_IVA = env_bool("CFDI_PRECIO_INCLUYE_IVA", True)  # confirmed 9 Dec: the price the client pays already includes 16% VAT
# Issuer of every CFDI (9 Dec): Grúas Zavala de Monterrey. The legal data and the CSD live in the Facturapi organization (entered in its
# dashboard, never here); these values are public fiscal data we need ourselves: the RFC is stored on each invoice, and the postal
# code of the place of issue is the receptor's postal code on the monthly global invoice (SAT rule).
CFDI_EMISOR_RFC = os.environ.get("CFDI_EMISOR_RFC", "GZM8909224P4")
CFDI_EMISOR_NOMBRE = os.environ.get("CFDI_EMISOR_NOMBRE", "Grúas Zavala de Monterrey")
CFDI_EMISOR_CP = os.environ.get("CFDI_EMISOR_CP", "")  # REQUIRED for the global invoice: the issuer's fiscal postal code (ask the accountant)

# Push notifications. PUSH_PROVEEDOR: "" = off, "falso" = in-memory (tests/demo), "fcm" = Firebase Cloud Messaging.
PUSH_PROVEEDOR = os.environ.get("PUSH_PROVEEDOR", "")
FCM_PROJECT_ID = os.environ.get("FCM_PROJECT_ID", "")
FCM_CREDENCIALES_JSON = os.environ.get("FCM_CREDENCIALES_JSON", "")  # the service-account JSON, as one environment variable

# Card payments (Conekta). Keys come from the environment now; later from Central's Control Panel.
CONEKTA_PRIVATE_KEY = os.environ.get("CONEKTA_PRIVATE_KEY", "")
CONEKTA_PUBLIC_KEY = os.environ.get("CONEKTA_PUBLIC_KEY", "")
CONEKTA_API_URL = os.environ.get("CONEKTA_API_URL", "https://api.conekta.io")
CONEKTA_API_VERSION = os.environ.get("CONEKTA_API_VERSION", "2.1.0")
# Optional shared secret added to the webhook address as ?t=... so strangers cannot even trigger a re-read.
CONEKTA_WEBHOOK_TOKEN = os.environ.get("CONEKTA_WEBHOOK_TOKEN", "")
# Enables the superuser-only staging smoke test of the Conekta integration. Keep false in production.
CONEKTA_SMOKE_TEST = env_bool("CONEKTA_SMOKE_TEST", False)
# Automatic SPEI payouts to fleet owners through Conekta. Off until Conekta enables payouts on the account and the request
# shape in ConektaGateway.dispersar has been run once with a test key. An owner is paid automatically only if this is on AND
# its organization has payout_dispersion_auto; otherwise the payout waits for the manual transfer.
PAYOUT_SPEI_AUTO = env_bool("PAYOUT_SPEI_AUTO", False)
PAYMENTS_GATEWAY = os.environ.get("PAYMENTS_GATEWAY", "apps.payments.conekta.ConektaGateway")
if len(sys.argv) > 1 and sys.argv[1] == "test":
    PAYMENTS_GATEWAY = "apps.payments.testing.FakeGateway"  # tests never call the real processor
    ALLOWED_HOSTS = ALLOWED_HOSTS + ["api.towz.test"]

# Uploaded photos live in a private S3-compatible bucket (Railway bucket, Cloudflare R2, AWS S3...). Without a bucket,
# local disk is used in debug and tests only; outside debug uploads answer 503 because Railway's disk is ephemeral.
ARCHIVOS_BUCKET = os.environ.get("ARCHIVOS_BUCKET", "")
if ARCHIVOS_BUCKET:
    STORAGES["archivos"] = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": ARCHIVOS_BUCKET,
            "endpoint_url": os.environ.get("ARCHIVOS_ENDPOINT_URL") or None,
            "region_name": os.environ.get("ARCHIVOS_REGION") or None,
            "access_key": os.environ.get("ARCHIVOS_ACCESS_KEY_ID", ""),
            "secret_key": os.environ.get("ARCHIVOS_SECRET_ACCESS_KEY", ""),
            "addressing_style": os.environ.get("ARCHIVOS_ADDRESSING_STYLE", "virtual"),
            "signature_version": "s3v4",
            "default_acl": None,
            "querystring_auth": True,
            "querystring_expire": 300,
            "file_overwrite": False,
        },
    }
else:
    _ruta = BASE_DIR / "media"
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        import tempfile

        _ruta = Path(tempfile.mkdtemp(prefix="towz-archivos-"))
    STORAGES["archivos"] = {"BACKEND": "django.core.files.storage.FileSystemStorage", "OPTIONS": {"location": str(_ruta)}}
ARCHIVOS_DISPONIBLES = bool(ARCHIVOS_BUCKET) or DEBUG or (len(sys.argv) > 1 and sys.argv[1] == "test")

API_DOCS = env_bool("API_DOCS", False)

SPECTACULAR_SETTINGS = {
    "TITLE": "TOWZ API",
    "DESCRIPTION": "Backend API for the TOWZ Cliente, Drive and Central apps.",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "ENUM_NAME_OVERRIDES": {
        "SegmentoEnum": "apps.catalogs.models.Segmento",
        "MetodoPagoEnum": "apps.orders.models.MetodoPago",
        "MetodoPagoCentralEnum": [("efectivo", "efectivo"), ("credito_ppd", "credito_ppd")],
    },
}

# Behind Railway's proxy, trust the forwarded protocol and harden cookies outside debug.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
    SECURE_REDIRECT_EXEMPT = [r"^api/health/$"]
    # HSTS: 30 days by default. Raise it (DJANGO_HSTS_SECONDS=31536000) once production has run cleanly for a while.
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", str(30 * 24 * 3600)))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("DJANGO_HSTS_SUBDOMAINS", False)
    SECURE_HSTS_PRELOAD = False
    # Two deploy-check warnings are deliberate: subdomains stay off until every towz.mx subdomain is known to be HTTPS-only,
    # and preload is a one-way door that is not wanted yet.
    SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]

# Logs go to the console (Railway collects them). Never put tokens, passwords, card data or personal data in a log line:
# log ids and codes. Request bodies are never logged. Set LOG_LEVEL=DEBUG only while investigating something.
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"linea": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"consola": {"class": "logging.StreamHandler", "formatter": "linea"}},
    "root": {"handlers": ["consola"], "level": LOG_LEVEL},
    "loggers": {
        "django.request": {"handlers": ["consola"], "level": "WARNING", "propagate": False},
        "django.db.backends": {"handlers": ["consola"], "level": "WARNING", "propagate": False},  # never log SQL (it carries data)
        "django.security.DisallowedHost": {"handlers": [], "propagate": False},  # scanners hitting the raw address are noise
    },
}

# Error reporting. Off unless SENTRY_DSN is set. No personal data is sent, and no traces.
SENTRY_DSN = os.environ.get("SENTRY_DSN", "")
if SENTRY_DSN:
    try:
        import sentry_sdk

        sentry_sdk.init(
            dsn=SENTRY_DSN,
            environment=os.environ.get("SENTRY_ENVIRONMENT", "production"),
            release=os.environ.get("RAILWAY_GIT_COMMIT_SHA", "") or None,
            send_default_pii=False,
            traces_sample_rate=0.0,
        )
    except ImportError:  # the package is in requirements.txt; if it is missing, the server must still start
        pass
