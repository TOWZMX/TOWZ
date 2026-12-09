"""Order events reach the right person's phone (fake sender; nothing leaves the server)."""
from django.test import TestCase, override_settings

from apps.notifications import envio
from apps.notifications.models import DispositivoPush, EnvioPush

from .test_flow import Mundo, api, cliente_api, pedir


@override_settings(PUSH_PROVEEDOR="falso")
class PushDeOrdenesTests(TestCase):
    def setUp(self):
        envio._falso.enviados.clear()
        self.u, self.c = cliente_api()
        self.m = Mundo()
        DispositivoPush.objects.create(usuario=self.u, token="tok-cliente", plataforma="android", app="cliente")
        DispositivoPush.objects.create(usuario=self.m.op, token="tok-operador", plataforma="android", app="drive")
        self.o = pedir(self.c)
        self.op = api(self.m.op)

    def tokens(self):
        return [e["token"] for e in envio._falso.enviados]

    def aceptar(self):
        return self.op.post(f"/api/ordenes/{self.o.pk}/aceptar/", {"unidad": str(self.m.unidad.pk)}, format="json")

    def test_client_is_told_when_the_order_is_accepted(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.aceptar().status_code, 200)
        self.assertEqual(self.tokens(), ["tok-cliente"])
        self.assertEqual(EnvioPush.objects.get().evento, "orden_aceptada")

    def test_a_failed_accept_sends_nothing(self):
        with self.captureOnCommitCallbacks(execute=True):
            api(Mundo("2", 1).op).post(f"/api/ordenes/{self.o.pk}/aceptar/", {"unidad": "00000000-0000-0000-0000-000000000000"}, format="json")
        self.assertEqual(self.tokens(), [])

    def test_client_is_told_about_each_status_but_the_operator_is_not(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.aceptar()
        envio._falso.enviados.clear()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.op.post(f"/api/ordenes/{self.o.pk}/avanzar/", {"estatus": "en_origen"}, format="json").status_code, 200)
        self.assertEqual(self.tokens(), ["tok-cliente"])
        self.assertEqual(EnvioPush.objects.filter(evento="estatus_orden").count(), 1)

    def test_operator_is_told_when_the_client_cancels(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.aceptar()
        envio._falso.enviados.clear()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.c.post(f"/api/ordenes/{self.o.pk}/cancelar/", {}, format="json").status_code, 200)
        self.assertEqual(self.tokens(), ["tok-operador"])

    def test_client_is_told_when_central_cancels(self):
        from apps.accounts.models import RolUsuario
        from .test_flow import usuario
        admin = usuario("admin-push@x.com", RolUsuario.ADMIN)
        with self.captureOnCommitCallbacks(execute=True):
            self.aceptar()
        envio._falso.enviados.clear()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(api(admin).post(f"/api/ordenes/{self.o.pk}/cancelar/", {}, format="json").status_code, 200)
        self.assertEqual(self.tokens(), ["tok-cliente"])

    def test_a_broken_sender_never_breaks_the_order_flow(self):
        from unittest import mock
        with mock.patch("apps.notifications.servicio.envio.obtener_sender", side_effect=RuntimeError("fcm caído")):
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(self.aceptar().status_code, 200)
