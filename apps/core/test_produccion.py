"""Production readiness: health detail, checklist command, data-safety rules and rate limits."""
import io
import os
from unittest import mock

from django.apps import apps
from django.core.management import call_command
from django.db import models
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import RolUsuario
from apps.audit.models import AuditoriaLog
from apps.audit.service import registrar
from apps.orders.test_flow import HOST_PRUEBA, api, usuario


class SaludParaStaffTests(TestCase):
    def test_anonymous_gets_only_the_plain_answer(self):
        self.assertEqual(self.client.get(reverse("health")).json(), {"status": "ok", "database": "ok"})

    def test_a_client_gets_the_plain_answer(self):
        from rest_framework_simplejwt.tokens import AccessToken

        c = APIClient(SERVER_NAME=HOST_PRUEBA)
        c.credentials(HTTP_AUTHORIZATION="Bearer " + str(AccessToken.for_user(usuario("c@x.com", RolUsuario.CLIENTE))))
        self.assertEqual(c.get("/api/health/").json(), {"status": "ok", "database": "ok"})

    def test_staff_sees_pending_migrations_and_version(self):
        from rest_framework_simplejwt.tokens import AccessToken

        c = APIClient(SERVER_NAME=HOST_PRUEBA)
        c.credentials(HTTP_AUTHORIZATION="Bearer " + str(AccessToken.for_user(usuario("a@x.com", RolUsuario.ADMIN))))
        with mock.patch.dict(os.environ, {"RAILWAY_GIT_COMMIT_SHA": "abcdef1234567"}):
            r = c.get("/api/health/")
        d = r.json()
        self.assertEqual((r.status_code, d["status"], d["migraciones_pendientes"], d["version"]), (200, "ok", 0, "abcdef1"))

    def test_a_bad_token_is_just_the_plain_answer(self):
        c = APIClient(SERVER_NAME=HOST_PRUEBA)
        c.credentials(HTTP_AUTHORIZATION="Bearer basura")
        self.assertEqual(c.get("/api/health/").json(), {"status": "ok", "database": "ok"})


class VerificarProduccionTests(TestCase):
    def correr(self, env, **kw):
        salida = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=False):
            call_command("verificar_produccion", stdout=salida, **kw)
        return salida.getvalue()

    def test_never_prints_a_value(self):
        secreto = "sk_live_SUPER-SECRETO-1234567890"
        texto = self.correr({"FACTURAPI_API_KEY": secreto, "DJANGO_SECRET_KEY": "x" * 60, "EMAIL_HOST_PASSWORD": "clave-del-correo-9876"})
        self.assertNotIn("SUPER-SECRETO", texto)
        self.assertNotIn("clave-del-correo", texto)
        self.assertIn("[ok      ] FACTURAPI_API_KEY", texto)
        self.assertIn("[ok      ] EMAIL_HOST_PASSWORD", texto)

    def test_missing_required_variables_are_listed_and_strict_mode_fails(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            salida = io.StringIO()
            with self.assertRaises(SystemExit) as cm:
                call_command("verificar_produccion", "--estricto", stdout=salida)
        self.assertEqual(cm.exception.code, 1)
        self.assertIn("[FALTA   ] CONEKTA_WEBHOOK_TOKEN", salida.getvalue())

    def test_flags_the_unsafe_switches(self):
        texto = self.correr({"DEMO_SEED": "true", "CONEKTA_SMOKE_TEST": "true", "FACTURAPI_API_KEY": "sk_test_abc"})
        self.assertIn("[ENCENDIDO] DEMO_SEED", texto)
        self.assertIn("[ENCENDIDO] CONEKTA_SMOKE_TEST", texto)
        self.assertIn("[REVISAR ] FACTURAPI_API_KEY is not a test key", texto)


class AuditoriaAppendOnlyTests(TestCase):
    def test_entries_cannot_be_changed_or_removed_one_by_one_or_in_bulk(self):
        e = registrar(None, "sistema", "prueba")
        e.accion = "otra"
        with self.assertRaises(ValueError):
            e.save()
        with self.assertRaises(ValueError):
            e.delete()
        with self.assertRaises(ValueError):
            AuditoriaLog.objects.filter(pk=e.pk).update(accion="otra")
        with self.assertRaises(ValueError):
            AuditoriaLog.objects.filter(pk=e.pk).delete()
        self.assertEqual(AuditoriaLog.objects.get(pk=e.pk).accion, "prueba")


# Relations that may cascade or null out, on purpose. Everything else must be PROTECT, so that no deletion can quietly
# remove orders, money, payouts, invoices or people. A new foreign key that is not PROTECT fails this test: decide, then list it.
PERMITIDAS_NO_PROTECT = {
    ("accounts.SocialIdentity", "usuario"), ("fleet.UnidadFlotilla", "operador_actual"), ("fleet.UbicacionPing", "unidad"),
    ("fleet.UbicacionPing", "orden"), ("orders.Orden", "cancelacion_motivo"), ("orders.Orden", "cancelado_por"),
    ("orders.OrdenEstatusHistorial", "orden"), ("orders.OrdenEstatusHistorial", "usuario"), ("orders.ManiobraEvidencia", "orden"),
    ("orders.ChatMensaje", "orden"), ("orders.ChatMensaje", "emisor"), ("audit.AuditoriaLog", "usuario"),
    ("archivos.Archivo", "subida_por"), ("archivos.Archivo", "orden"), ("notifications.DispositivoPush", "usuario"),
    ("notifications.EnvioPush", "usuario"), ("notifications.AvisoUnico", "usuario"),
}


class RelacionesProtegidasTests(TestCase):
    def test_every_foreign_key_is_protect_unless_listed(self):
        encontradas = set()
        for m in apps.get_models():
            if not m._meta.app_label.startswith(("accounts", "orders", "billing", "payments", "audit", "fleet", "archivos", "catalogs", "notifications")):
                continue
            for f in m._meta.get_fields():
                if isinstance(f, models.ForeignKey) and f.remote_field.on_delete is not models.PROTECT:
                    encontradas.add((m._meta.label, f.name))
        self.assertEqual(encontradas, PERMITIDAS_NO_PROTECT)


class LimitesTests(TestCase):
    def test_the_risky_endpoints_have_their_own_limits(self):
        from apps.accounts import views as v
        from apps.billing import views_cfdi as c
        from apps.core.throttles import ThrottleExportar, ThrottleFactura, ThrottlePortal, ThrottleWebhook
        from apps.orders import portal as p
        from apps.payments.views import WebhookView

        self.assertEqual(v.RefrescarView.throttle_classes, [v.ThrottleLogin])
        self.assertEqual(v.ConfirmarCorreoView.throttle_classes, [v.ThrottleLogin])
        self.assertEqual(c.FacturarOrdenView.throttle_classes, [ThrottleFactura])
        self.assertEqual(p.PortalOrdenesView.throttle_classes, [ThrottlePortal])
        self.assertEqual(p.PortalExportarView.throttle_classes, [ThrottlePortal, ThrottleExportar])
        self.assertEqual(WebhookView.throttle_classes, [ThrottleWebhook])

    @override_settings(REST_FRAMEWORK={
        **__import__("django.conf", fromlist=["settings"]).settings.REST_FRAMEWORK,
        "DEFAULT_THROTTLE_RATES": {**__import__("django.conf", fromlist=["settings"]).settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "exportar": "2/min"},
    })
    def test_export_is_rate_limited(self):
        from django.core.cache import cache
        from rest_framework.throttling import SimpleRateThrottle
        cache.clear()
        SimpleRateThrottle.THROTTLE_RATES = __import__("django.conf", fromlist=["settings"]).settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
        try:
            from apps.accounts.models import Organizacion

            org = Organizacion.objects.create(tipo_entidad="empresa", nombre_comercial="Emp", razon_social="E", rfc="ABC010101AB1")
            c = api(usuario("v@x.com", RolUsuario.VIEWER_EMPRESA, organizacion=org, acceso_portal_viewer=True))
            codigos = [c.get("/api/portal/ordenes/exportar/").status_code for _ in range(4)]
        finally:
            from rest_framework.settings import api_settings
            SimpleRateThrottle.THROTTLE_RATES = api_settings.DEFAULT_THROTTLE_RATES
            cache.clear()
        self.assertEqual(codigos[-1], 429, codigos)


class AdminYSeguridadTests(TestCase):
    def test_admin_lives_at_the_configured_address(self):
        from django.conf import settings
        self.assertTrue(settings.ADMIN_URL.endswith("/"))
        self.assertEqual(self.client.get("/" + settings.ADMIN_URL, follow=False).status_code, 302)

    def test_sentry_is_off_without_a_dsn(self):
        from django.conf import settings
        self.assertEqual(settings.SENTRY_DSN, "")
