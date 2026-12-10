from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import RolUsuario
from apps.audit.models import AuditoriaLog
from apps.orders.models import Orden
from apps.orders.test_flow import HOST_PRUEBA, api, cliente_api, payload, usuario
from apps.payments import service
from apps.payments.models import ClienteConekta, TarjetaGuardada
from apps.payments.testing import FakeGateway


class Base(TestCase):
    def setUp(self):
        FakeGateway.reset()
        self.u, self.c = cliente_api()

    def guardar(self, token="tok_ok", cliente=None):
        return (cliente or self.c).post("/api/pagos/tarjetas/", {"token": token}, format="json")

    def llamadas(self, nombre):
        return [x for x in FakeGateway.llamadas if x[0] == nombre]


class GuardarTests(Base):
    def test_first_card_creates_the_customer_and_shows_only_brand_last4_and_expiry(self):
        r = self.guardar()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(set(r.json()), {"id", "marca", "ultimos4", "exp_mes", "exp_anio"})
        self.assertEqual((r.json()["marca"], r.json()["ultimos4"]), ("visa", "4242"))
        self.assertEqual(len(self.llamadas("crear_cliente")), 1)
        self.assertTrue(ClienteConekta.objects.get(usuario=self.u).conekta_customer_id.startswith("cus_fake_"))

    def test_second_card_reuses_the_customer(self):
        self.guardar()
        r = self.guardar("tok_mc")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(len(self.llamadas("crear_cliente")), 1)
        self.assertEqual(len(self.llamadas("agregar_fuente")), 1)
        self.assertEqual(TarjetaGuardada.objects.filter(usuario=self.u).count(), 2)

    def test_the_card_number_and_token_are_never_stored(self):
        self.guardar("tok_secreto_123")
        filas = str(list(TarjetaGuardada.objects.values())) + str(list(ClienteConekta.objects.values()))
        self.assertNotIn("tok_secreto_123", filas)
        self.assertNotIn("tok_secreto_123", str(list(AuditoriaLog.objects.values("detalle"))))

    def test_the_same_card_twice_keeps_one_copy_and_removes_the_extra_source(self):
        a = self.guardar().json()
        b = self.guardar().json()
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(TarjetaGuardada.objects.filter(usuario=self.u).count(), 1)
        self.assertEqual(len(self.llamadas("borrar_fuente")), 1)

    def test_limit_of_five_cards(self):
        # Different last digits would be needed to differ; the fake returns two cards, so set the rows directly.
        self.guardar()
        for i in range(4):
            TarjetaGuardada.objects.create(usuario=self.u, conekta_source_id=f"src_x{i}", marca="visa", ultimos4=f"000{i}")
        r = self.guardar("tok_mc")
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "limite_de_tarjetas"))

    def test_a_declined_card_is_not_saved_and_says_so(self):
        r = self.guardar("tok_declined")
        self.assertEqual((r.status_code, r.json()["codigo"]), (402, "pago_rechazado"))
        self.assertEqual(TarjetaGuardada.objects.count(), 0)

    def test_processor_down_gives_503_and_saves_nothing(self):
        FakeGateway.caido = True
        r = self.guardar()
        self.assertEqual((r.status_code, r.json()["codigo"]), (503, "pagos_no_disponibles"))
        self.assertEqual((TarjetaGuardada.objects.count(), ClienteConekta.objects.count()), (0, 0))

    def test_only_a_real_client_can_use_saved_cards(self):
        op = api(usuario("op@x.com", RolUsuario.OPERADOR))
        self.assertEqual(op.get("/api/pagos/tarjetas/").status_code, 403)
        self.assertEqual(APIClient(SERVER_NAME=HOST_PRUEBA).get("/api/pagos/tarjetas/").status_code, 401)
        tel = usuario("tel@x.com", RolUsuario.CLIENTE, sin_cuenta=True)
        c = APIClient(SERVER_NAME=HOST_PRUEBA)
        c.force_authenticate(tel)
        self.assertEqual(c.get("/api/pagos/tarjetas/").status_code, 403)

    def test_saving_is_audited_without_the_token(self):
        self.guardar()
        log = AuditoriaLog.objects.get(accion="tarjeta_guardada")
        self.assertEqual(log.detalle, {"marca": "visa", "ultimos4": "4242"})


class ListarYBorrarTests(Base):
    def test_each_client_sees_only_their_own_cards(self):
        self.guardar()
        _, otro = cliente_api("otro@x.com")
        self.guardar("tok_mc", cliente=otro)
        mias = self.c.get("/api/pagos/tarjetas/").json()
        self.assertEqual([t["ultimos4"] for t in mias], ["4242"])

    def test_delete_removes_it_here_and_at_the_processor(self):
        t = self.guardar().json()
        r = self.c.delete(f"/api/pagos/tarjetas/{t['id']}/")
        self.assertEqual(r.status_code, 204)
        self.assertEqual(self.c.get("/api/pagos/tarjetas/").json(), [])
        self.assertEqual(len(self.llamadas("borrar_fuente")), 1)

    def test_cannot_delete_someone_elses_card(self):
        t = self.guardar().json()
        _, otro = cliente_api("otro@x.com")
        self.guardar("tok_mc", cliente=otro)
        r = otro.delete(f"/api/pagos/tarjetas/{t['id']}/")
        self.assertEqual((r.status_code, r.json()["codigo"]), (404, "tarjeta_no_existe"))
        self.assertTrue(TarjetaGuardada.objects.filter(pk=t["id"]).exists())

    def test_if_the_processor_is_down_the_card_stays(self):
        t = self.guardar().json()
        FakeGateway.caido = True
        r = self.c.delete(f"/api/pagos/tarjetas/{t['id']}/")
        self.assertEqual(r.status_code, 503)
        self.assertTrue(TarjetaGuardada.objects.filter(pk=t["id"]).exists())


class PagarConTarjetaGuardadaTests(Base):
    def pedir(self, **kw):
        return self.c.post("/api/ordenes/", payload(metodo_pago="conekta_tarjeta", **kw), format="json")

    def test_order_paid_with_a_saved_card_holds_the_amount_on_that_source(self):
        t = self.guardar().json()
        r = self.pedir(tarjeta_id=t["id"])
        self.assertEqual(r.status_code, 201, r.content)
        o = Orden.objects.get(pk=r.json()["id"])
        self.assertEqual(o.estatus_pago, "preautorizado")
        (_, ref, centavos, token), = self.llamadas("preautorizar")
        self.assertTrue(token.startswith("fuente:src_fake_"))
        self.assertEqual(centavos, int(o.total_final * 100))

    def test_capture_and_release_still_work_for_a_saved_card_order(self):
        t = self.guardar().json()
        o = Orden.objects.get(pk=self.pedir(tarjeta_id=t["id"]).json()["id"])
        with self.captureOnCommitCallbacks(execute=True):
            service.programar(o, "capturar", o.total_final)
        o.refresh_from_db()
        self.assertEqual(o.estatus_pago, "capturado")
        o2 = Orden.objects.get(pk=self.pedir(tarjeta_id=t["id"]).json()["id"])
        with self.captureOnCommitCallbacks(execute=True):
            service.programar(o2, "liberar")
        o2.refresh_from_db()
        self.assertEqual(o2.estatus_pago, "liberado")

    def test_a_card_that_is_not_yours_cannot_pay(self):
        t = self.guardar().json()
        _, otro = cliente_api("otro@x.com")
        r = otro.post("/api/ordenes/", payload(metodo_pago="conekta_tarjeta", tarjeta_id=t["id"]), format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (404, "tarjeta_no_existe"))
        self.assertEqual(Orden.objects.count(), 0)

    def test_declined_saved_card_gives_402_and_no_searching_order(self):
        t = self.guardar("tok_fuente_rechazada").json()
        r = self.pedir(tarjeta_id=t["id"])
        self.assertEqual((r.status_code, r.json()["codigo"]), (402, "pago_rechazado"))
        self.assertEqual(Orden.objects.get().estatus, "cancelada")

    def test_token_plus_save_saves_first_then_charges_the_saved_card(self):
        r = self.pedir(token_tarjeta="tok_ok", guardar_tarjeta=True)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(TarjetaGuardada.objects.filter(usuario=self.u).count(), 1)
        (_, _, _, token), = self.llamadas("preautorizar")
        self.assertTrue(token.startswith("fuente:"))

    def test_token_without_save_keeps_the_old_one_time_flow(self):
        r = self.pedir(token_tarjeta="tok_ok")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(TarjetaGuardada.objects.count(), 0)
        (_, _, _, token), = self.llamadas("preautorizar")
        self.assertEqual(token, "tok_ok")

    def test_declined_token_with_save_is_not_saved(self):
        r = self.pedir(token_tarjeta="tok_declined", guardar_tarjeta=True)
        self.assertEqual((r.status_code, r.json()["codigo"]), (402, "pago_rechazado"))
        self.assertEqual((TarjetaGuardada.objects.count(), Orden.objects.count()), (0, 0))

    def test_card_payment_still_needs_a_token_or_a_saved_card(self):
        r = self.c.post("/api/ordenes/", payload(metodo_pago="conekta_tarjeta"), format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (400, "token_tarjeta_requerido"))
