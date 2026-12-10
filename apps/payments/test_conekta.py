"""The real Conekta client, with the HTTP layer mocked: checks what we send and how we read the answers."""
from types import SimpleNamespace
from unittest import mock

import requests
from django.test import SimpleTestCase, override_settings

from apps.payments.conekta import ConektaGateway
from apps.payments.errors import PagoError, PagoRechazado, PagosNoDisponibles

CLIENTE = SimpleNamespace(nombre_pila="Ana", apellidos="Pérez", correo="ana@x.com", telefono="+528112345678")


def resp(status=200, cuerpo=None):
    r = mock.Mock(status_code=status)
    r.json.return_value = cuerpo if cuerpo is not None else {}
    return r


@override_settings(CONEKTA_PRIVATE_KEY="key_SECRET", CONEKTA_API_URL="https://api.conekta.io", CONEKTA_API_VERSION="2.1.0")
class ConektaClientTests(SimpleTestCase):
    def test_preauthorize_request_shape(self):
        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(200, {"id": "ord_1", "payment_status": "pre_authorized"})) as m:
            r = ConektaGateway().preautorizar("orden-1", 159000, "tok_abc", CLIENTE)
        self.assertEqual(r, {"id": "ord_1", "estatus": "pre_authorized"})
        (metodo, url), kw = m.call_args
        self.assertEqual((metodo, url), ("POST", "https://api.conekta.io/orders"))
        self.assertEqual(kw["auth"], ("key_SECRET", ""))
        self.assertEqual(kw["headers"]["Accept"], "application/vnd.conekta-v2.1.0+json")
        self.assertEqual(kw["timeout"], 12)
        body = kw["json"]
        self.assertTrue(body["pre_authorize"])
        self.assertEqual(body["currency"], "MXN")
        self.assertEqual(body["line_items"][0]["unit_price"], 159000)  # cents
        self.assertEqual(body["charges"][0]["payment_method"], {"type": "card", "token_id": "tok_abc"})
        self.assertEqual(body["metadata"], {"orden_id": "orden-1"})
        self.assertEqual(body["customer_info"], {"name": "Ana Pérez", "email": "ana@x.com", "phone": "+528112345678"})

    def test_phone_is_omitted_when_the_client_has_none(self):
        c = SimpleNamespace(nombre_pila="Ana", apellidos="", correo="a@x.com", telefono="")
        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(200, {"id": "o", "payment_status": "pre_authorized"})) as m:
            ConektaGateway().preautorizar("o", 100, "t", c)
        self.assertNotIn("phone", m.call_args.kwargs["json"]["customer_info"])

    def test_declined_card_is_a_rejection(self):
        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(402, {"details": [{"message": "Fondos insuficientes", "code": "conekta.errors.processing.charge.card_declined"}]})):
            with self.assertRaises(PagoRechazado) as cm:
                ConektaGateway().preautorizar("o", 100, "t", CLIENTE)
        self.assertEqual(cm.exception.codigo, "pago_rechazado")
        self.assertIn("card_declined", cm.exception.detalle)

    def test_an_order_that_is_not_pre_authorized_is_a_rejection(self):
        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(200, {"id": "o", "payment_status": "declined"})):
            with self.assertRaises(PagoRechazado):
                ConektaGateway().preautorizar("o", 100, "t", CLIENTE)

    def test_server_errors_and_timeouts_mean_unavailable_not_rejected(self):
        for efecto in (resp(500), requests.Timeout(), requests.ConnectionError()):
            with mock.patch("apps.payments.conekta.requests.request", **({"side_effect": efecto} if isinstance(efecto, Exception) else {"return_value": efecto})):
                with self.assertRaises(PagosNoDisponibles):
                    ConektaGateway().preautorizar("o", 100, "t", CLIENTE)

    def test_capture_refund_and_read_endpoints(self):
        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(200, {"payment_status": "paid"})) as m:
            g = ConektaGateway()
            g.capturar("ord_1", 5000)
            g.reembolsar("ord_1", 2500, "requested_by_client")
            g.obtener("ord_1")
        llamadas = [(c.args, c.kwargs.get("json")) for c in m.call_args_list]
        self.assertEqual(llamadas[0], (("POST", "https://api.conekta.io/orders/ord_1/capture"), {"amount": 5000}))
        self.assertEqual(llamadas[1], (("POST", "https://api.conekta.io/orders/ord_1/refunds"), {"amount": 2500, "reason": "requested_by_client"}))
        self.assertEqual(llamadas[2][0], ("GET", "https://api.conekta.io/orders/ord_1"))

    def test_release_falls_back_to_cancel_when_void_does_not_exist(self):
        respuestas = [resp(404, {"details": [{"message": "nope"}]}), resp(200, {"payment_status": "canceled"})]
        with mock.patch("apps.payments.conekta.requests.request", side_effect=respuestas) as m:
            ConektaGateway().liberar("ord_1")
        self.assertEqual([c.args[1] for c in m.call_args_list], ["https://api.conekta.io/orders/ord_1/void", "https://api.conekta.io/orders/ord_1/cancel"])

    def test_release_does_not_fall_back_on_other_errors(self):
        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(428, {"details": [{"message": "already captured"}]})) as m:
            with self.assertRaises(PagoError):
                ConektaGateway().liberar("ord_1")
        self.assertEqual(m.call_count, 1)

    def test_the_private_key_never_ends_up_in_an_error(self):
        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(401, {"details": [{"message": "bad key"}]})):
            with self.assertRaises(PagoError) as cm:
                ConektaGateway().capturar("o", 1)
        self.assertNotIn("SECRET", f"{cm.exception.codigo} {cm.exception.detalle}")

    @override_settings(CONEKTA_PRIVATE_KEY="")
    def test_not_configured(self):
        self.assertFalse(ConektaGateway().configurado())
        with self.assertRaises(PagosNoDisponibles) as cm:
            ConektaGateway().obtener("x")
        self.assertEqual(cm.exception.codigo, "pagos_no_configurados")


@override_settings(CONEKTA_PRIVATE_KEY="key_SECRET", CONEKTA_API_URL="https://api.conekta.io", CONEKTA_API_VERSION="2.1.0")
class ConektaTarjetasGuardadasTests(SimpleTestCase):
    """What we send for saved cards. The shapes come from Conekta's reference and are NOT yet run against the live
    service (see docs/payments.md)."""

    def test_a_two_digit_expiry_year_is_stored_with_four_digits(self):
        answer = {"id": "cus_1", "payment_sources": {"data": [{"id": "src_1", "brand": "visa", "last4": "4242", "exp_month": "12", "exp_year": "30"}]}}
        user = SimpleNamespace(pk=7, nombre_pila="Ana", apellidos="Pérez", correo="ana@x.com", telefono="")
        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(200, answer)):
            _, fuente = ConektaGateway().crear_cliente(user, "tok_abc")
        self.assertEqual(fuente["exp_anio"], 2030)

    def test_create_customer_with_its_first_card(self):
        answer = {"id": "cus_1", "payment_sources": {"data": [{"id": "src_1", "brand": "VISA", "last4": "4242", "exp_month": "12", "exp_year": "2030"}]}}
        user = SimpleNamespace(pk=7, nombre_pila="Ana", apellidos="Pérez", correo="ana@x.com", telefono="")
        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(200, answer)) as m:
            cid, fuente = ConektaGateway().crear_cliente(user, "tok_abc")
        self.assertEqual((cid, fuente), ("cus_1", {"id": "src_1", "marca": "visa", "ultimos4": "4242", "exp_mes": 12, "exp_anio": 2030}))
        (metodo, url), kw = m.call_args
        self.assertEqual((metodo, url), ("POST", "https://api.conekta.io/customers"))
        self.assertEqual(kw["json"]["payment_sources"], [{"type": "card", "token_id": "tok_abc"}])
        self.assertNotIn("phone", kw["json"])

    def test_add_and_delete_a_source(self):
        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(200, {"id": "src_2", "brand": "mc", "last4": "4444"})) as m:
            self.assertEqual(ConektaGateway().agregar_fuente("cus_1", "tok_x")["ultimos4"], "4444")
        self.assertEqual(m.call_args.args, ("POST", "https://api.conekta.io/customers/cus_1/payment_sources"))
        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(200, {})) as m:
            ConektaGateway().borrar_fuente("cus_1", "src_2")
        self.assertEqual(m.call_args.args, ("DELETE", "https://api.conekta.io/customers/cus_1/payment_sources/src_2"))

    def test_deleting_a_source_already_gone_is_fine(self):
        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(404, {"details": [{"message": "nope"}]})):
            ConektaGateway().borrar_fuente("cus_1", "src_gone")

    def test_charge_with_a_saved_source_sends_the_customer_and_source_ids_and_no_token(self):
        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(200, {"id": "ord_1", "payment_status": "pre_authorized"})) as m:
            ConektaGateway().preautorizar("o1", 5000, "", CLIENTE, customer_id="cus_1", fuente_id="src_1")
        body = m.call_args.kwargs["json"]
        self.assertEqual(body["customer_info"], {"customer_id": "cus_1"})
        self.assertEqual(body["charges"][0]["payment_method"], {"type": "card", "payment_source_id": "src_1"})

    def test_declined_source_creation_is_a_rejection(self):
        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(402, {"details": [{"message": "x", "code": "conekta.errors.processing.bank.declined"}]})):
            with self.assertRaises(PagoRechazado):
                ConektaGateway().agregar_fuente("cus_1", "tok_bad")


@override_settings(CONEKTA_PRIVATE_KEY="key_SECRET", CONEKTA_API_URL="https://api.conekta.io", CONEKTA_API_VERSION="2.1.0")
class ConektaDispersionTests(SimpleTestCase):
    """The payout request is UNVERIFIED against the live service; this only pins what we send and how failures read."""

    def test_posts_the_documented_top_level_fields_and_returns_the_order_id(self):
        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(200, {"id": "pay_1"})) as m:
            self.assertEqual(ConektaGateway().dispersar("ref-1", 67500, "012180015550505058", "Grúas Demo", 1800000000), "pay_1")
        (metodo, url), kw = m.call_args
        self.assertEqual((metodo, url), ("POST", "https://api.conekta.io/payout_orders"))
        cuerpo = kw["json"]
        self.assertEqual((cuerpo["amount"], cuerpo["currency"], cuerpo["allowed_payout_methods"], cuerpo["expires_at"]), (67500, "MXN", ["cashout"], 1800000000))

    def test_an_answer_without_an_id_is_an_error(self):
        from apps.payments.errors import PagoError

        with mock.patch("apps.payments.conekta.requests.request", return_value=resp(200, {})), self.assertRaises(PagoError):
            ConektaGateway().dispersar("ref-1", 100, "012180015550505058", "X", 1800000000)
