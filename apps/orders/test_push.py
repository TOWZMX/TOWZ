"""Order events reach the right person's phone (fake sender; nothing leaves the server)."""
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.notifications import envio
from apps.catalogs.models import ConfiguracionGlobal
from apps.fleet.models import EstatusUnidad
from apps.notifications.models import AvisoUnico, DispositivoPush, EnvioPush
from apps.orders import services
from apps.orders.models import Orden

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


@override_settings(PUSH_PROVEEDOR="falso")
class PushDeOfertaTests(TestCase):
    """'oferta_nueva': operators the order's ring reaches are told once; a failure never breaks the order."""

    def setUp(self):
        envio._falso.enviados.clear()
        self.u, self.c = cliente_api()
        self.cerca = Mundo("1", distancia=1)
        self.lejos = Mundo("2", distancia=40)  # outside every ring at the start
        for m in (self.cerca, self.lejos):
            DispositivoPush.objects.create(usuario=m.op, token=f"tok-{m.op.pk}", plataforma="android", app="drive")

    def tokens(self):
        return sorted(e["token"] for e in envio._falso.enviados)

    def pedir_y_avisar(self):
        with self.captureOnCommitCallbacks(execute=True):
            return pedir(self.c)

    def test_only_the_operator_inside_the_ring_is_told_when_the_order_is_created(self):
        self.pedir_y_avisar()
        self.assertEqual(self.tokens(), [f"tok-{self.cerca.op.pk}"])
        self.assertEqual(AvisoUnico.objects.filter(evento="oferta_nueva").count(), 1)

    def test_calling_again_does_not_tell_the_same_operator_twice(self):
        o = self.pedir_y_avisar()
        self.assertEqual(services.avisar_oferta(o.pk), 0)
        self.assertEqual(services.avisar_ofertas_pendientes(), 0)
        self.assertEqual(len(envio._falso.enviados), 1)

    def test_a_wider_ring_tells_only_the_newly_reached_operator(self):
        o = self.pedir_y_avisar()
        cfg = ConfiguracionGlobal.actual()
        mucho_despues = timezone.now() + timedelta(seconds=cfg.segundos_por_anillo * (len(cfg.anillos_km) + 1))
        self.assertEqual(services.avisar_oferta(o.pk, ahora=mucho_despues), 0)  # the far unit is still out of the last ring
        self.lejos.unidad.lat = self.cerca.unidad.lat
        self.lejos.unidad.save()
        self.assertEqual(services.avisar_oferta(o.pk, ahora=mucho_despues), 1)
        self.assertEqual(len(envio._falso.enviados), 2)

    def test_an_unavailable_or_excluded_operator_is_not_told(self):
        self.cerca.unidad.estatus_operativo = EstatusUnidad.DESCONECTADO
        self.cerca.unidad.save()
        self.pedir_y_avisar()
        self.assertEqual(envio._falso.enviados, [])

    def test_an_order_that_is_no_longer_searching_tells_nobody(self):
        o = pedir(self.c)
        Orden.objects.filter(pk=o.pk).update(estatus="cancelada")
        self.assertEqual(services.avisar_oferta(o.pk), 0)

    def test_a_broken_sender_never_breaks_creating_the_order(self):
        with mock.patch("apps.notifications.servicio.envio.obtener_sender", side_effect=RuntimeError("fcm caido")):
            o = self.pedir_y_avisar()
        self.assertEqual(Orden.objects.get(pk=o.pk).estatus, "buscando")

    def test_the_command_tells_the_operators_of_orders_still_searching(self):
        pedir(self.c)  # created without running the on-commit callbacks, so nobody was told yet
        out = StringIO()
        call_command("avisar_ofertas", stdout=out)
        self.assertEqual(self.tokens(), [f"tok-{self.cerca.op.pk}"])
