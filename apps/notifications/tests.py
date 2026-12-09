from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import RolUsuario
from apps.notifications import envio, servicio
from apps.notifications.models import DispositivoPush, EnvioPush
from apps.orders.test_flow import HOST_PRUEBA, api, usuario


def registrar(u, token="tok-1", app="cliente"):
    return api(u).post("/api/dispositivos/", {"token": token, "plataforma": "android", "app": app}, format="json")


class DispositivosTests(TestCase):
    def setUp(self):
        self.a = usuario("a@x.com", RolUsuario.CLIENTE)
        self.b = usuario("b@x.com", RolUsuario.OPERADOR)

    def test_register_requires_login_and_is_idempotent(self):
        self.assertEqual(APIClient(SERVER_NAME=HOST_PRUEBA).post("/api/dispositivos/", {"token": "t", "plataforma": "ios", "app": "cliente"}, format="json").status_code, 401)
        self.assertEqual(registrar(self.a).status_code, 204)
        self.assertEqual(registrar(self.a).status_code, 204)
        self.assertEqual(DispositivoPush.objects.count(), 1)

    def test_token_moves_to_whoever_signs_in_on_that_phone(self):
        registrar(self.a)
        registrar(self.b, app="drive")
        d = DispositivoPush.objects.get()
        self.assertEqual((d.usuario, d.app), (self.b, "drive"))

    def test_logout_only_turns_off_your_own_token(self):
        registrar(self.a)
        api(self.b).post("/api/dispositivos/baja/", {"token": "tok-1"}, format="json")
        self.assertTrue(DispositivoPush.objects.get().activo)
        api(self.a).post("/api/dispositivos/baja/", {"token": "tok-1"}, format="json")
        self.assertFalse(DispositivoPush.objects.get().activo)

    def test_bad_platform_or_app_is_refused(self):
        self.assertEqual(api(self.a).post("/api/dispositivos/", {"token": "t", "plataforma": "tv", "app": "cliente"}, format="json").status_code, 400)
        self.assertEqual(api(self.a).post("/api/dispositivos/", {"token": "t", "plataforma": "ios", "app": "otra"}, format="json").status_code, 400)


class NotificarTests(TestCase):
    def setUp(self):
        self.a = usuario("a@x.com", RolUsuario.CLIENTE)
        registrar(self.a, "tok-a")
        registrar(self.a, "tok-a2")
        envio._falso.enviados.clear()
        envio._falso.invalidos.clear()

    def test_off_by_default_sends_nothing_and_does_not_fail(self):
        self.assertEqual(servicio.notificar("orden_aceptada", [self.a]), 0)
        self.assertEqual(EnvioPush.objects.count(), 0)

    @override_settings(PUSH_PROVEEDOR="falso")
    def test_sends_to_every_active_device_and_logs_it(self):
        self.assertEqual(servicio.notificar("orden_aceptada", [self.a, self.a]), 2)  # the same person twice is one notification
        self.assertEqual({e["token"] for e in envio._falso.enviados}, {"tok-a", "tok-a2"})
        self.assertEqual(envio._falso.enviados[0]["titulo"], "Tu grúa va en camino")
        e = EnvioPush.objects.get()
        self.assertEqual((e.evento, e.dispositivos, e.enviados), ("orden_aceptada", 2, 2))

    @override_settings(PUSH_PROVEEDOR="falso")
    def test_status_texts_and_unknown_events(self):
        self.assertEqual(servicio.notificar("estatus_orden", [self.a], estatus="en_origen"), 2)
        self.assertEqual(envio._falso.enviados[0]["titulo"], "Tu grúa llegó")
        self.assertEqual(servicio.notificar("estatus_orden", [self.a], estatus="asignada"), 0)
        self.assertEqual(servicio.notificar("evento_que_no_existe", [self.a]), 0)

    @override_settings(PUSH_PROVEEDOR="falso")
    def test_invalid_tokens_are_switched_off(self):
        envio._falso.invalidos.add("tok-a")
        self.assertEqual(servicio.notificar("orden_aceptada", [self.a]), 1)
        self.assertFalse(DispositivoPush.objects.get(token="tok-a").activo)
        self.assertEqual(EnvioPush.objects.get().invalidos, 1)
        self.assertEqual(servicio.notificar("orden_aceptada", [self.a]), 1)  # only the good one is tried now

    @override_settings(PUSH_PROVEEDOR="falso")
    def test_a_provider_crash_never_reaches_the_caller(self):
        with mock.patch.object(envio._falso, "enviar", side_effect=RuntimeError("boom")):
            self.assertEqual(servicio.notificar("orden_aceptada", [self.a]), 0)

    @override_settings(PUSH_PROVEEDOR="fcm", FCM_PROJECT_ID="", FCM_CREDENCIALES_JSON="")
    def test_fcm_without_keys_counts_as_off(self):
        self.assertIsNone(envio.obtener_sender())

    @override_settings(PUSH_PROVEEDOR="fcm", FCM_PROJECT_ID="p", FCM_CREDENCIALES_JSON="{}")
    def test_fcm_request_shape_and_token_errors(self):
        sesion = mock.Mock()
        sesion.post.side_effect = [mock.Mock(status_code=200), mock.Mock(status_code=404)]
        s = envio.obtener_sender()
        s._sesion = sesion
        r = s.enviar(["ok", "muerto"], "T", "C", {"orden": 5})
        self.assertEqual([(x.ok, x.invalido) for x in r], [(True, False), (False, True)])
        args, kw = sesion.post.call_args_list[0]
        self.assertEqual(args[0], "https://fcm.googleapis.com/v1/projects/p/messages:send")
        self.assertEqual(kw["json"]["message"], {"token": "ok", "notification": {"title": "T", "body": "C"}, "data": {"orden": "5"}})


@override_settings(PUSH_PROVEEDOR="falso")
class PagosAvisanTests(TestCase):
    def test_owner_is_notified_when_a_payout_is_paid(self):
        from datetime import date

        from apps.billing import payouts
        from apps.billing.models import EstatusPagoSocio, PagoSocio
        from apps.orders.test_flow import Mundo

        m = Mundo()
        dueno = usuario("socio@x.com", RolUsuario.SOCIO_FLOTILLA, organizacion=m.org)
        registrar(dueno, "tok-socio", "drive")
        envio._falso.enviados.clear()
        admin = usuario("adm@x.com", RolUsuario.ADMIN)
        pago = PagoSocio.objects.create(organizacion=m.org, periodo_inicio=date(2026, 12, 7), periodo_fin=date(2026, 12, 13), monto_bruto=100, monto_neto=100, clabe_destino="002010077777777771", estatus=EstatusPagoSocio.PENDIENTE)
        with self.captureOnCommitCallbacks(execute=True):
            payouts.marcar_dispersado(pago.pk, admin, "SPEI123")
        self.assertEqual([e["titulo"] for e in envio._falso.enviados], ["Pago enviado"])
