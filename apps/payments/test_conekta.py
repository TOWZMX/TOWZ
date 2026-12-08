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
            g.reembolsar("ord_1", 2500, "requested_by_customer")
            g.obtener("ord_1")
        llamadas = [(c.args, c.kwargs.get("json")) for c in m.call_args_list]
        self.assertEqual(llamadas[0], (("POST", "https://api.conekta.io/orders/ord_1/capture"), {"amount": 5000}))
        self.assertEqual(llamadas[1], (("POST", "https://api.conekta.io/orders/ord_1/refunds"), {"amount": 2500, "reason": "requested_by_customer"}))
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
