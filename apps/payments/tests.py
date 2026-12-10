from datetime import timedelta
from decimal import Decimal as D
from unittest import mock

from django.core import mail  # noqa: F401
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import RolUsuario
from apps.audit.models import AuditoriaLog
from apps.orders.models import Orden
from apps.orders.test_flow import Mundo, api, cliente_api, evidencia_ok, payload, pedir, usuario
from apps.payments import service
from apps.payments.errors import PagosNoDisponibles
from apps.payments.models import ConektaEvento
from apps.payments.testing import FakeGateway


class Base(TestCase):
    def setUp(self):
        FakeGateway.reset()
        self.u, self.c = cliente_api()
        self.m = Mundo()
        self.op = api(self.m.op)

    def ordenar(self, **kw):
        return pedir(self.c, metodo_pago="conekta_tarjeta", **kw)

    def aceptar(self, o):
        self.op.post(f"/api/ordenes/{o.pk}/aceptar/", {"unidad": str(self.m.unidad.pk)}, format="json")

    def llegar_hasta_descenso(self, o):
        for e in ("en_origen", "maniobra", "en_traslado", "descenso"):
            self.op.post(f"/api/ordenes/{o.pk}/avanzar/", {"estatus": e}, format="json")

    def completar(self, o):
        self.op.put(f"/api/ordenes/{o.pk}/evidencia/", evidencia_ok(self.op, o), format="json")
        with self.captureOnCommitCallbacks(execute=True):
            r = self.op.post(f"/api/ordenes/{o.pk}/avanzar/", {"estatus": "completada"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)

    def llamadas(self, nombre):
        return [x for x in FakeGateway.llamadas if x[0] == nombre]


class PreautorizacionTests(Base):
    def test_amount_is_held_in_cents_at_request(self):
        o = self.ordenar()
        self.assertEqual(o.estatus_pago, "preautorizado")
        self.assertTrue(o.conekta_order_id.startswith("ord_fake_"))
        (_, ref, centavos, token), = self.llamadas("preautorizar")
        self.assertEqual((ref, centavos, token), (str(o.pk), int(o.total_final * 100), "tok_ok"))

    def test_card_token_is_required_and_never_stored(self):
        r = self.c.post("/api/ordenes/", payload(metodo_pago="conekta_tarjeta"), format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (400, "token_tarjeta_requerido"))
        o = self.ordenar()
        self.assertNotIn("tok_ok", str(Orden.objects.filter(pk=o.pk).values().first()))

    def test_declined_card_creates_no_searching_order(self):
        r = self.c.post("/api/ordenes/", payload(metodo_pago="conekta_tarjeta", token_tarjeta="tok_declined"), format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (402, "pago_rechazado"))
        o = Orden.objects.get()
        self.assertEqual((o.estatus, o.estatus_pago), ("cancelada", "sin_pago"))
        self.assertEqual(self.c.get("/api/ordenes/ofertas/").status_code, 403)
        self.assertEqual(api(self.m.op).get("/api/ordenes/ofertas/").json(), [])

    def test_processor_down_blocks_card_orders_but_not_cash(self):
        FakeGateway.caido = True
        r = self.c.post("/api/ordenes/", payload(metodo_pago="conekta_tarjeta", token_tarjeta="tok_ok"), format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (503, "pagos_no_disponibles"))
        self.assertEqual(pedir(self.c, metodo_pago="efectivo").estatus, "buscando")

    @override_settings(PAYMENTS_GATEWAY="apps.payments.conekta.ConektaGateway", CONEKTA_PRIVATE_KEY="")
    def test_without_keys_card_orders_say_so_and_cash_still_works(self):
        r = self.c.post("/api/ordenes/", payload(metodo_pago="conekta_tarjeta", token_tarjeta="tok_ok"), format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (503, "pagos_no_configurados"))
        self.assertFalse(Orden.objects.exists())
        self.assertEqual(pedir(self.c, metodo_pago="efectivo").estatus, "buscando")

    def test_cash_orders_never_touch_the_processor(self):
        pedir(self.c, metodo_pago="efectivo")
        self.assertEqual(FakeGateway.llamadas, [])


class CobroTests(Base):
    def test_completion_captures_the_full_total(self):
        o = self.ordenar()
        self.aceptar(o)
        self.llegar_hasta_descenso(o)
        self.completar(o)
        o.refresh_from_db()
        self.assertEqual((o.estatus_pago, o.monto_capturado, o.pago_pendiente), ("capturado", o.total_final, None))
        self.assertEqual(self.llamadas("capturar"), [("capturar", o.conekta_order_id, int(o.total_final * 100))])

    def test_free_cancellation_releases_the_hold(self):
        o = self.ordenar()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.c.post(f"/api/ordenes/{o.pk}/cancelar/", {}, format="json").status_code, 200)
        o.refresh_from_db()
        self.assertEqual((o.estatus_pago, o.pago_pendiente), ("liberado", None))
        self.assertEqual(len(self.llamadas("liberar")), 1)
        self.assertEqual(self.llamadas("capturar"), [])

    def test_cancel_before_pickup_captures_only_the_fee(self):
        o = self.ordenar()
        self.aceptar(o)
        with self.captureOnCommitCallbacks(execute=True):
            self.c.post(f"/api/ordenes/{o.pk}/cancelar/", {}, format="json")
        o.refresh_from_db()
        self.assertEqual(o.estatus_pago, "capturado")
        self.assertEqual(o.monto_capturado, o.cancelacion_cargo)
        self.assertLess(o.monto_capturado, o.total_final)

    def test_cancel_after_loading_captures_everything(self):
        o = self.ordenar()
        self.aceptar(o)
        for e in ("en_origen", "maniobra", "en_traslado"):
            self.op.post(f"/api/ordenes/{o.pk}/avanzar/", {"estatus": e}, format="json")
        with self.captureOnCommitCallbacks(execute=True):
            self.op.post(f"/api/ordenes/{o.pk}/cancelar/", {}, format="json")
        o.refresh_from_db()
        self.assertEqual(o.monto_capturado, o.total_final)

    def test_failed_capture_is_kept_and_retried_not_lost(self):
        o = self.ordenar()
        self.aceptar(o)
        self.llegar_hasta_descenso(o)
        FakeGateway.caido = True
        self.completar(o)
        o.refresh_from_db()
        self.assertEqual(o.estatus, "completada")  # the trip is done even though the card was not charged yet
        self.assertEqual((o.estatus_pago, o.pago_pendiente["accion"], o.pago_error), ("preautorizado", "capturar", "pagos_no_disponibles"))
        self.assertTrue(AuditoriaLog.objects.filter(accion="pago_pendiente_fallo").exists())
        FakeGateway.caido = False
        self.assertEqual(service.procesar_todos_los_pendientes(), (1, 0))
        o.refresh_from_db()
        self.assertEqual((o.estatus_pago, o.pago_pendiente, o.pago_error), ("capturado", None, ""))

    def test_retry_after_a_lost_answer_does_not_charge_twice(self):
        o = self.ordenar()
        self.aceptar(o)
        self.llegar_hasta_descenso(o)
        FakeGateway.caido = True
        self.completar(o)
        FakeGateway.caido = False
        # Conekta had actually captured it; only our answer was lost.
        FakeGateway.ordenes[o.conekta_order_id]["payment_status"] = "paid"
        service.procesar_todos_los_pendientes()
        o.refresh_from_db()
        self.assertEqual(o.estatus_pago, "capturado")
        self.assertEqual(len(self.llamadas("capturar")), 1)  # the single attempt that failed; the retry only read the state

    def test_management_command_retries(self):
        o = self.ordenar()
        self.aceptar(o)
        self.llegar_hasta_descenso(o)
        FakeGateway.fallar_operaciones = 1
        self.completar(o)
        from django.core.management import call_command
        call_command("procesar_pagos_pendientes")
        o.refresh_from_db()
        self.assertEqual(o.estatus_pago, "capturado")

    def test_admin_action_retries(self):
        o = self.ordenar()
        self.aceptar(o)
        self.llegar_hasta_descenso(o)
        FakeGateway.fallar_operaciones = 1
        self.completar(o)
        self.assertTrue(service.procesar_pendiente(o.pk))
        o.refresh_from_db()
        self.assertEqual(o.estatus_pago, "capturado")


class ReembolsoTests(Base):
    def pagada(self):
        o = self.ordenar()
        self.aceptar(o)
        self.llegar_hasta_descenso(o)
        self.completar(o)
        o.refresh_from_db()
        return o

    def test_admin_refunds_part_then_the_rest(self):
        o = self.pagada()
        adm = api(usuario("adm@x.com", RolUsuario.ADMIN))
        r = adm.post(f"/api/ordenes/{o.pk}/reembolsar/", {"monto": "100.00"}, format="json")
        self.assertEqual((r.status_code, D(r.json()["reembolsado"])), (200, D("100.00")))
        o.refresh_from_db()
        self.assertEqual((o.monto_reembolsado, o.estatus_pago), (D("100.00"), "capturado"))
        self.assertEqual(adm.post(f"/api/ordenes/{o.pk}/reembolsar/", {}, format="json").status_code, 200)  # the remainder
        o.refresh_from_db()
        self.assertEqual((o.monto_reembolsado, o.estatus_pago), (o.monto_capturado, "reembolsado"))
        self.assertEqual(AuditoriaLog.objects.filter(accion="orden_reembolsada").count(), 2)

    def test_cannot_refund_more_than_was_charged(self):
        o = self.pagada()
        adm = api(usuario("adm@x.com", RolUsuario.ADMIN))
        r = adm.post(f"/api/ordenes/{o.pk}/reembolsar/", {"monto": str(o.monto_capturado + 1)}, format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (400, "monto_invalido"))

    def test_only_admin_can_refund(self):
        o = self.pagada()
        for quien in (self.c, self.op, api(usuario("sc@x.com", RolUsuario.SERVICIO_CLIENTE))):
            self.assertEqual(quien.post(f"/api/ordenes/{o.pk}/reembolsar/", {}, format="json").status_code, 403)

    def test_cash_and_unpaid_orders_are_not_refundable(self):
        adm = api(usuario("adm@x.com", RolUsuario.ADMIN))
        efectivo = pedir(self.c, metodo_pago="efectivo")
        self.assertEqual(adm.post(f"/api/ordenes/{efectivo.pk}/reembolsar/", {}, format="json").json()["codigo"], "orden_no_reembolsable")
        sin_cobrar = self.ordenar()
        self.assertEqual(adm.post(f"/api/ordenes/{sin_cobrar.pk}/reembolsar/", {}, format="json").json()["codigo"], "orden_no_reembolsable")


class WebhookTests(Base):
    def evento(self, tipo, conekta_id, extra=None, token=None):
        url = "/api/pagos/conekta/webhook/" + (f"?t={token}" if token else "")
        cuerpo = {"type": tipo, "data": {"object": {"id": conekta_id, **(extra or {})}}}
        return APIClient().post(url, cuerpo, format="json")

    def test_confirmation_comes_from_conekta_not_from_the_notification(self):
        o = self.ordenar()
        FakeGateway.ordenes[o.conekta_order_id]["payment_status"] = "paid"
        FakeGateway.ordenes[o.conekta_order_id]["amount"] = 123456
        r = self.evento("order.paid", o.conekta_order_id)
        self.assertEqual(r.status_code, 200)
        o.refresh_from_db()
        self.assertEqual(o.estatus_pago, "capturado")
        self.assertEqual(ConektaEvento.objects.get().resultado, "capturada")

    def test_forged_notification_cannot_change_anything(self):
        o = self.ordenar()  # Conekta still says pre_authorized
        self.evento("order.paid", o.conekta_order_id)
        o.refresh_from_db()
        self.assertEqual(o.estatus_pago, "preautorizado")

    def test_unknown_order_and_junk_are_accepted_quietly(self):
        FakeGateway.ordenes["ord_x"] = {"id": "ord_x", "payment_status": "paid", "metadata": {}, "amount": 1, "amount_refunded": 0}
        self.assertEqual(self.evento("order.paid", "ord_x").status_code, 200)
        self.assertEqual(APIClient().post("/api/pagos/conekta/webhook/", {"hola": 1}, format="json").status_code, 200)
        self.assertEqual(APIClient().post("/api/pagos/conekta/webhook/", ["x"], format="json").status_code, 200)

    def test_charge_events_use_the_order_id_field(self):
        o = self.ordenar()
        FakeGateway.ordenes[o.conekta_order_id]["payment_status"] = "voided"
        APIClient().post("/api/pagos/conekta/webhook/", {"type": "charge.refunded", "data": {"object": {"id": "ch_1", "order_id": o.conekta_order_id}}}, format="json")
        o.refresh_from_db()
        self.assertEqual(o.estatus_pago, "liberado")

    def test_refund_events_update_the_order(self):
        o = self.ordenar()
        self.aceptar(o)
        self.llegar_hasta_descenso(o)
        self.completar(o)
        FakeGateway.ordenes[o.conekta_order_id].update(payment_status="partially_refunded", amount_refunded=10000)
        self.evento("order.partially_refunded", o.conekta_order_id)
        o.refresh_from_db()
        self.assertEqual(o.monto_reembolsado, D("100.00"))
        FakeGateway.ordenes[o.conekta_order_id]["payment_status"] = "refunded"
        self.evento("order.refunded", o.conekta_order_id)
        o.refresh_from_db()
        self.assertEqual(o.estatus_pago, "reembolsado")

    def test_chargeback_is_flagged(self):
        o = self.ordenar()
        FakeGateway.ordenes[o.conekta_order_id]["payment_status"] = "charged_back"
        self.evento("order.charged_back", o.conekta_order_id)
        self.assertTrue(AuditoriaLog.objects.filter(accion="contracargo").exists())
        o.refresh_from_db()
        self.assertTrue(o.en_disputa)  # kept out of the weekly payout until Central reviews it

    def test_lost_authorization_for_a_cancelled_order_is_released(self):
        # The request timed out on our side but Conekta did authorize the card.
        o = self.ordenar()
        Orden.objects.filter(pk=o.pk).update(estatus="cancelada", estatus_pago="sin_pago", conekta_order_id="")
        with self.captureOnCommitCallbacks(execute=True):
            self.evento("order.pre_authorized", next(iter(FakeGateway.ordenes)))
        o.refresh_from_db()
        self.assertEqual(o.estatus_pago, "liberado")
        self.assertEqual(len(self.llamadas("liberar")), 1)

    def test_conekta_unreachable_makes_it_retry(self):
        o = self.ordenar()
        FakeGateway.caido = True
        self.assertEqual(self.evento("order.paid", o.conekta_order_id).status_code, 503)

    def test_optional_secret_in_the_address(self):
        o = self.ordenar()
        with override_settings(CONEKTA_WEBHOOK_TOKEN="s3cret"):
            self.assertEqual(self.evento("order.paid", o.conekta_order_id).status_code, 403)
            self.assertEqual(self.evento("order.paid", o.conekta_order_id, token="mal").status_code, 403)
            self.assertEqual(self.evento("order.paid", o.conekta_order_id, token="s3cret").status_code, 200)


class ConfigYPruebaTests(Base):
    def test_public_key_is_served_only_to_signed_in_users(self):
        with override_settings(CONEKTA_PUBLIC_KEY="key_public_x"):
            self.assertEqual(APIClient().get("/api/pagos/config/").status_code, 401)
            self.assertEqual(self.c.get("/api/pagos/config/").json(), {"proveedor": "conekta", "configurado": True, "public_key": "key_public_x"})

    def test_private_key_never_appears_in_any_response(self):
        with override_settings(CONEKTA_PRIVATE_KEY="key_PRIVATE_SECRET", CONEKTA_PUBLIC_KEY="key_pub"):
            texto = self.c.get("/api/pagos/config/").content.decode()
        self.assertNotIn("PRIVATE_SECRET", texto)

    def test_smoke_test_is_off_by_default_and_superuser_only(self):
        su = api(usuario("su@x.com", RolUsuario.SUPERUSUARIO))
        self.assertEqual(su.post("/api/pagos/prueba/", {}, format="json").status_code, 404)
        with override_settings(CONEKTA_SMOKE_TEST=True):
            self.assertEqual(api(usuario("adm@x.com", RolUsuario.ADMIN)).post("/api/pagos/prueba/", {}, format="json").status_code, 403)
            self.assertEqual(self.c.post("/api/pagos/prueba/", {}, format="json").status_code, 403)
            r = su.post("/api/pagos/prueba/", {}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["todo_ok"], r.json())
        pasos = [p["paso"] for p in r.json()["pasos"]]
        self.assertEqual(pasos[:4], ["preautorizar_1000_centavos", "capturar_500_centavos", "leer_estado_tras_captura", "reembolsar_100_centavos"])
        self.assertIn("liberar", pasos)
