import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = os.environ.get("DEBUG", "1").strip().lower() in {"1", "true", "yes", "on"}

SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-secret-key")
if not DEBUG and SECRET_KEY in {"dev-only-insecure-secret-key", "cambia-esto-en-produccion", ""}:
    raise ImproperlyConfigured(
        "Define la variable de entorno SECRET_KEY en producción. "
        "Puedes generarla con: python -c \"from django.core.management.utils import get_random_secret_key as g; print(g())\""
    )

RENDER_EXTERNAL_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]
for host_local in ("localhost", "127.0.0.1"):
    if host_local not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(host_local)
if RENDER_EXTERNAL_HOSTNAME and RENDER_EXTERNAL_HOSTNAME not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
if RENDER_EXTERNAL_HOSTNAME:
    render_origin = f"https://{RENDER_EXTERNAL_HOSTNAME}"
    if render_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(render_origin)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "catalogo",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "catalogo.middleware.AdminSoloSuperusuarioMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "tienda.urls"

TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "catalogo.context_processors.tienda",
    ]},
}]

WSGI_APPLICATION = "tienda.wsgi.application"

# Base de datos.
# En Render se usa DATABASE_URL (la entrega el servicio de PostgreSQL).
# En desarrollo local, sin variables, se usa SQLite.
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

if DATABASE_URL:
    parsed = urlparse(DATABASE_URL)
    if parsed.scheme not in {"postgres", "postgresql"}:
        raise ImproperlyConfigured(
            "DATABASE_URL debe ser una URL de PostgreSQL (postgres:// o postgresql://)."
        )
    opciones = {}
    parametros = parse_qs(parsed.query)
    if parametros.get("sslmode"):
        opciones["sslmode"] = parametros["sslmode"][0]
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": unquote((parsed.path or "").lstrip("/")),
        "USER": unquote(parsed.username or ""),
        "PASSWORD": unquote(parsed.password or ""),
        "HOST": parsed.hostname or "",
        "PORT": str(parsed.port or 5432),
        "CONN_MAX_AGE": 600,
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": opciones,
    }}
elif os.environ.get("DB_NAME"):
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["DB_NAME"],
        "USER": os.environ.get("DB_USER", ""),
        "PASSWORD": os.environ.get("DB_PASSWORD", ""),
        "HOST": os.environ.get("DB_HOST", "localhost"),
        "PORT": os.environ.get("DB_PORT", "5432"),
        "CONN_MAX_AGE": 600,
        "CONN_HEALTH_CHECKS": True,
    }}
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

LANGUAGE_CODE = "es-cl"
TIME_ZONE = "America/Santiago"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# Imágenes en Cloudflare R2 (compatible con S3). Se activa si defines R2_BUCKET.
# En Render el disco local es efímero: configura R2 para conservar las imágenes.
if os.environ.get("R2_BUCKET"):
    STORAGES["default"] = {"BACKEND": "storages.backends.s3.S3Storage"}
    AWS_STORAGE_BUCKET_NAME = os.environ["R2_BUCKET"]
    AWS_S3_ENDPOINT_URL = os.environ["R2_ENDPOINT"]
    AWS_ACCESS_KEY_ID = os.environ["R2_ACCESS_KEY"]
    AWS_SECRET_ACCESS_KEY = os.environ["R2_SECRET_KEY"]
    AWS_S3_REGION_NAME = os.environ.get("R2_REGION", "auto")
    AWS_S3_SIGNATURE_VERSION = "s3v4"
    AWS_S3_ADDRESSING_STYLE = "virtual"
    AWS_S3_CUSTOM_DOMAIN = (
        os.environ.get("R2_PUBLIC_DOMAIN", "")
        .replace("https://", "")
        .replace("http://", "")
        .strip("/")
    )
    AWS_QUERYSTRING_AUTH = False
    AWS_S3_FILE_OVERWRITE = False
    AWS_DEFAULT_ACL = None
    if not AWS_S3_CUSTOM_DOMAIN:
        raise ImproperlyConfigured(
            "Define R2_PUBLIC_DOMAIN (dominio público del bucket) cuando uses R2_BUCKET."
        )
    MEDIA_URL = f"https://{AWS_S3_CUSTOM_DOMAIN}/"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "lista"
LOGOUT_REDIRECT_URL = "lista"

if not DEBUG:
    SECURE_SSL_REDIRECT = os.environ.get("SECURE_SSL_REDIRECT", "1") == "1"
    SECURE_REDIRECT_EXEMPT = [r"^healthz/$"]  # Render comprueba el health check por HTTP interno
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "3600"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {"format": "{levelname} {asctime} {name} {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "verbose"},
    },
    "root": {
        "handlers": ["console"],
        "level": os.environ.get("LOG_LEVEL", "INFO"),
    },
}


# ------------------------- Datos de la tienda -------------------------
# Cambia estos valores por los de tu negocio (o defínelos por variables de entorno).
SITE_NAME = os.environ.get("SITE_NAME", "Mi Tienda")
SITE_TAGLINE = os.environ.get("SITE_TAGLINE", "Repuestos y accesorios para tu auto")
SITE_EMAIL = os.environ.get("SITE_EMAIL", "ventas@mitienda.cl")
SITE_PHONE = os.environ.get("SITE_PHONE", "+56 9 1234 5678")
SITE_WHATSAPP = os.environ.get("SITE_WHATSAPP", "56912345678")  # solo dígitos
SITE_ADDRESS = os.environ.get("SITE_ADDRESS", "Av. Siempre Viva 1234, Santiago")
SITE_HOURS = os.environ.get("SITE_HOURS", "Lun a Vie 9:00–18:00 · Sáb 10:00–14:00")

# ------------------------- Envíos -------------------------
ENVIO_COSTO = int(os.environ.get("ENVIO_COSTO", "3990"))
ENVIO_GRATIS_DESDE = int(os.environ.get("ENVIO_GRATIS_DESDE", "50000"))

# ------------------------- Correo -------------------------
# En desarrollo los correos se imprimen en la consola del runserver.
# En producción configura EMAIL_BACKEND=smtp y las variables SMTP.
EMAIL_BACKEND = os.environ.get(
    "EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend"
    if DEBUG else "django.core.mail.backends.smtp.EmailBackend",
)
EMAIL_HOST = os.environ.get("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "1") == "1"
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", SITE_EMAIL)

# Webpay Plus. "integration" usa las credenciales públicas de pruebas de Transbank.
TBK_ENV = os.environ.get("TBK_ENV", "integration")  # "integration" | "production"
TBK_COMMERCE_CODE = os.environ.get("TBK_COMMERCE_CODE", "")
TBK_API_KEY = os.environ.get("TBK_API_KEY", "")
