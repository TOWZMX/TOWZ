"""The only module that talks HTTP to Conekta. Everything else goes through the gateway interface, so a
change in Conekta's API touches this file alone.

Confirmed in Conekta's reference: POST /orders/{id}/capture {amount}, POST /orders/{id}/refunds {amount, reason},
POST /orders/{id}/cancel, order statuses and webhook event names. Amounts are in cents.
NOT yet confirmed against the live service (see docs/payments.md; run the staging smoke test): the create-order body
(`pre_authorize`, `charges[].payment_method.token_id`), the void endpoint, Basic auth with the private key,
the Accept version header and the webhook payload shape.
"""
import requests
from django.conf import settings

from .errors import PagoError, PagoRechazado, PagosNoDisponibles

TIMEOUT = 12


# Verified against staging: "requested_by_customer" is rejected (422). Others are tried by the smoke test.
RAZON_REEMBOLSO_DEFAULT = "requested_by_client"
RAZONES_REEMBOLSO = {"requested_by_client", "other", "duplicated_transaction", "suspected_fraud", "cannot_be_fulfilled"}

class ConektaGateway:
    def __init__(self):
        self.base = settings.CONEKTA_API_URL.rstrip("/")
        self.key = settings.CONEKTA_PRIVATE_KEY

    def configurado(self) -> bool:
        return bool(self.key)

    # ---- low level ----
    def _headers(self):
        return {
            "Accept": f"application/vnd.conekta-v{settings.CONEKTA_API_VERSION}+json",
            "Content-Type": "application/json",
            "Accept-Language": "es",
        }

    def _call(self, metodo, ruta, cuerpo=None, rechazo=PagoError):
        if not self.configurado():
            raise PagosNoDisponibles("pagos_no_configurados")
        try:
            r = requests.request(metodo, f"{self.base}{ruta}", json=cuerpo, headers=self._headers(), auth=(self.key, ""), timeout=TIMEOUT)
        except requests.RequestException as e:
            raise PagosNoDisponibles("pagos_no_disponibles", type(e).__name__)
        try:
            datos = r.json()
        except ValueError:
            datos = {}
        if r.status_code >= 500:
            raise PagosNoDisponibles("pagos_no_disponibles", f"http {r.status_code}")
        if r.status_code >= 400:
            detalles = datos.get("details") or [{}]
            raise rechazo("pago_rechazado" if rechazo is PagoRechazado else "pago_error",
                          f"http {r.status_code}: {detalles[0].get('message', '')} {detalles[0].get('code', '')}".strip())
        return datos

    # ---- gateway interface ----
    def preautorizar(self, referencia, centavos, token, cliente):
        cuerpo = {
            "currency": "MXN",
            "pre_authorize": True,
            "customer_info": {
                "name": f"{cliente.nombre_pila} {cliente.apellidos}".strip(),
                "email": cliente.correo,
                **({"phone": cliente.telefono} if cliente.telefono else {}),
            },
            "line_items": [{"name": "Servicio de grúa TOWZ", "unit_price": centavos, "quantity": 1}],
            "metadata": {"orden_id": referencia},
            "charges": [{"payment_method": {"type": "card", "token_id": token}}],
        }
        datos = self._call("POST", "/orders", cuerpo, rechazo=PagoRechazado)
        estado = datos.get("payment_status")
        if estado != "pre_authorized":
            raise PagoRechazado("pago_rechazado", f"estado {estado}")
        return {"id": datos["id"], "estatus": estado}

    def capturar(self, conekta_id, centavos):
        return self._call("POST", f"/orders/{conekta_id}/capture", {"amount": centavos})

    def liberar(self, conekta_id):
        """Release the held amount. Tries the void endpoint, then cancel if the first does not exist."""
        try:
            return self._call("POST", f"/orders/{conekta_id}/void", {})
        except PagosNoDisponibles:
            raise
        except PagoError as e:
            if "http 404" in e.detalle or "http 405" in e.detalle:
                return self._call("POST", f"/orders/{conekta_id}/cancel", {})
            raise

    def reembolsar(self, conekta_id, centavos, razon=None):
        # Conekta validates `reason` against a fixed list (free text gives HTTP 422), so the free-text
        # reason stays in our audit log and only a known code is sent.
        codigo = razon if razon in RAZONES_REEMBOLSO else RAZON_REEMBOLSO_DEFAULT
        return self._call("POST", f"/orders/{conekta_id}/refunds", {"amount": centavos, "reason": codigo})

    def obtener(self, conekta_id):
        return self._call("GET", f"/orders/{conekta_id}")
