"""Production checklist: which environment variables are set. Prints present or missing, never a value."""
import os

from django.conf import settings
from django.core.management.base import BaseCommand

# (variable, what it is, required in production, group)
VARIABLES = [
    ("DATABASE_URL", "PostgreSQL connection", True, "Base"),
    ("DJANGO_SECRET_KEY", "Django signing key (50+ random characters)", True, "Base"),
    ("DJANGO_ALLOWED_HOSTS", "Public host names of the API", True, "Base"),
    ("DJANGO_CSRF_TRUSTED_ORIGINS", "https:// origins allowed to post to /admin", True, "Base"),
    ("CORS_ALLOWED_ORIGINS", "The three web apps' https addresses", True, "Base"),
    ("URL_APP_CLIENTE", "Cliente address used in email links", True, "Base"),
    ("URL_APP_DRIVE", "Drive address used in email links", True, "Base"),
    ("URL_APP_CENTRAL", "Central address used in email links", True, "Base"),
    ("DJANGO_ADMIN_URL", "Non-default address of Django admin", False, "Base"),
    ("SENTRY_DSN", "Error reporting", False, "Base"),
    ("CONEKTA_PRIVATE_KEY", "Conekta private key (use the LIVE key; the dashboard shows which mode a key is)", True, "Pagos con tarjeta"),
    ("CONEKTA_PUBLIC_KEY", "Conekta public key (live)", True, "Pagos con tarjeta"),
    ("CONEKTA_WEBHOOK_TOKEN", "Secret added to the webhook address (?t=)", True, "Pagos con tarjeta"),
    ("ARCHIVOS_BUCKET", "Private bucket for photos", True, "Archivos"),
    ("ARCHIVOS_ENDPOINT_URL", "Bucket endpoint", True, "Archivos"),
    ("ARCHIVOS_REGION", "Bucket region", True, "Archivos"),
    ("ARCHIVOS_ACCESS_KEY_ID", "Bucket access key", True, "Archivos"),
    ("ARCHIVOS_SECRET_ACCESS_KEY", "Bucket secret key", True, "Archivos"),
    ("EMAIL_HOST", "SMTP server", True, "Correo"),
    ("EMAIL_HOST_USER", "SMTP user", True, "Correo"),
    ("EMAIL_HOST_PASSWORD", "SMTP password or API key", True, "Correo"),
    ("DEFAULT_FROM_EMAIL", "Sender, for example TOWZ <confirma@towz.mx>", True, "Correo"),
    ("CFDI_PROVEEDOR", "facturapi", True, "Facturacion"),
    ("FACTURAPI_API_KEY", "Facturapi live key (sk_live_)", True, "Facturacion"),
    ("PUSH_PROVEEDOR", "fcm", False, "Notificaciones"),
    ("FCM_PROJECT_ID", "Firebase project", False, "Notificaciones"),
    ("FCM_CREDENCIALES_JSON", "Firebase service account (JSON)", False, "Notificaciones"),
    ("GOOGLE_CLIENT_IDS", "Google sign-in client ids", False, "Login social"),
    ("FACEBOOK_APP_ID", "Facebook app id", False, "Login social"),
    ("FACEBOOK_APP_SECRET", "Facebook app secret", False, "Login social"),
    ("BOOTSTRAP_SUPERUSER_EMAIL", "First superuser (only for the first deploy)", False, "Primer arranque"),
]

# Must be OFF (or unset) in production.
DEBE_ESTAR_APAGADO = [
    ("DJANGO_DEBUG", "Debug mode"),
    ("DEMO_SEED", "Demo accounts and data"),
    ("DEMO_RESET", "Demo reset"),
    ("CONEKTA_SMOKE_TEST", "Conekta smoke-test endpoint"),
    ("API_DOCS", "Public API reference (turn on only if wanted)"),
    ("DJANGO_SECURE_SSL_REDIRECT=false", "HTTPS redirect disabled"),
]


class Command(BaseCommand):
    help = "Prints a production checklist of environment variables (present or missing; values are never shown). Exit 1 with --estricto when a required one is missing."

    def add_arguments(self, parser):
        parser.add_argument("--estricto", action="store_true", help="Exit with status 1 if anything required is missing or anything unsafe is on")

    def handle(self, *args, estricto=False, **opts):
        faltan, riesgos = [], []
        grupo = None
        for nombre, que, requerida, g in VARIABLES:
            if g != grupo:
                self.stdout.write(f"\n{g}")
                grupo = g
            puesta = bool(os.environ.get(nombre, "").strip())
            marca = "ok      " if puesta else ("FALTA   " if requerida else "opcional")
            self.stdout.write(f"  [{marca}] {nombre} - {que}")
            if requerida and not puesta:
                faltan.append(nombre)

        self.stdout.write("\nQuality of the values (no values shown)")
        clave = os.environ.get("DJANGO_SECRET_KEY", "")
        for ok, texto in (
            (len(clave) >= 50 and len(set(clave)) >= 10, "DJANGO_SECRET_KEY has 50+ characters and variety"),
            (not os.environ.get("FACTURAPI_API_KEY", "").startswith("sk_test_"), "FACTURAPI_API_KEY is not a test key (sk_test_)"),
            (os.environ.get("CFDI_PROVEEDOR", "") != "falso", "CFDI_PROVEEDOR is not the test provider"),
            (os.environ.get("DJANGO_ALLOWED_HOSTS", "").find("*") < 0, "DJANGO_ALLOWED_HOSTS has no wildcard"),
        ):
            self.stdout.write(f"  [{'ok      ' if ok else 'REVISAR '}] {texto}")
            if not ok:
                riesgos.append(texto)

        self.stdout.write("\nMust be off in production")
        for nombre, que in DEBE_ESTAR_APAGADO:
            if "=" in nombre:
                var, val = nombre.split("=")
                activo = os.environ.get(var, "").strip().lower() == val
            else:
                activo = os.environ.get(nombre, "").strip().lower() in {"1", "true", "yes", "on"}
            self.stdout.write(f"  [{'APAGADO ' if not activo else 'ENCENDIDO'}] {nombre} - {que}")
            if activo and nombre != "API_DOCS":
                riesgos.append(f"{nombre} esta encendido")

        self.stdout.write(f"\nDEBUG efectivo: {'ENCENDIDO' if settings.DEBUG else 'apagado'}")
        self.stdout.write(f"Faltan {len(faltan)} variables requeridas; {len(riesgos)} puntos por revisar.")
        if faltan:
            self.stdout.write("Faltan: " + ", ".join(faltan))
        if estricto and (faltan or riesgos):
            raise SystemExit(1)
