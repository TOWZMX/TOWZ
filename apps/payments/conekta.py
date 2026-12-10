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
    def preautorizar(self, referencia, centavos, token, cliente, customer_id=None, fuente_id=None):
        """Hold `centavos` on a one-time token, or on a saved payment source (`customer_id` and `fuente_id`)."""
        if fuente_id:
            info = {"customer_id": customer_id}
            metodo = {"type": "card", "payment_source_id": fuente_id}
        else:
            info = {
                "name": f"{cliente.nombre_pila} {cliente.apellidos}".strip(),
                "email": cliente.correo,
                **({"phone": cliente.telefono} if cliente.telefono else {}),
            }
            metodo = {"type": "card", "token_id": token}
        cuerpo = {
            "currency": "MXN",
            "pre_authorize": True,
            "customer_info": info,
            "line_items": [{"name": "Servicio de grúa TOWZ", "unit_price": centavos, "quantity": 1}],
            "metadata": {"orden_id": referencia},
            "charges": [{"payment_method": metodo}],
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

    # ---- saved cards: a Conekta customer with payment sources ----
    # NOT yet confirmed against the live service (run it once with a test key): the customer body, the
    # `payment_sources` list in its answer, POST /customers/{id}/payment_sources and DELETE of one source.
    @staticmethod
    def _fuente(d):
        return {"id": d.get("id", ""), "marca": str(d.get("brand", "")).lower(), "ultimos4": str(d.get("last4", ""))[-4:],
                "exp_mes": _entero(d.get("exp_month")), "exp_anio": _anio(d.get("exp_year"))}

    def dispersar(self, referencia, centavos, clabe, nombre, vence_en):
        """Ask Conekta to send `centavos` by SPEI to `clabe`. Returns the payout order id. NOT confirmed against the live
        service (see `_dispersion_cuerpo`); the money is only known to have moved once someone confirms it."""
        datos = self._call("POST", "/payout_orders", _dispersion_cuerpo(referencia, centavos, clabe, nombre, vence_en))
        if not datos.get("id"):
            raise PagoError("pago_error", "orden de dispersion sin id")
        return datos["id"]

    def crear_cliente(self, usuario, token):
        """Create the customer with its first card from a one-time token. Returns the customer id and the card."""
        cuerpo = {
            "name": f"{usuario.nombre_pila} {usuario.apellidos}".strip() or usuario.nombre_pila,
            "email": usuario.correo,
            **({"phone": usuario.telefono} if usuario.telefono else {}),
            "metadata": {"usuario_id": str(usuario.pk)},
            "payment_sources": [{"type": "card", "token_id": token}],
        }
        datos = self._call("POST", "/customers", cuerpo, rechazo=PagoRechazado)
        fuentes = (datos.get("payment_sources") or {}).get("data") or []
        if not datos.get("id") or not fuentes:
            raise PagoError("pago_error", "cliente sin fuente de pago")
        return datos["id"], self._fuente(fuentes[0])

    def agregar_fuente(self, customer_id, token):
        datos = self._call("POST", f"/customers/{customer_id}/payment_sources", {"type": "card", "token_id": token}, rechazo=PagoRechazado)
        if not datos.get("id"):
            raise PagoError("pago_error", "fuente sin id")
        return self._fuente(datos)

    def borrar_fuente(self, customer_id, fuente_id):
        try:
            return self._call("DELETE", f"/customers/{customer_id}/payment_sources/{fuente_id}")
        except PagoError as e:
            if "http 404" in e.detalle:  # already gone at Conekta: the goal is reached
                return {}
            raise


def _dispersion_cuerpo(referencia, centavos, clabe, nombre, vence_en):
    """UNVERIFIED shape. Conekta's reference lists the top-level fields of POST /payout_orders (allowed_payout_methods,
    amount, currency, customer_info, expires_at, payout, reason) but not the nested `payout` and `customer_info` ones. This
    follows the documented top level and the usual cashout layout; run it once with a test key and fix what Conekta rejects."""
    return {
        "reference_id": referencia,
        "allowed_payout_methods": ["cashout"],
        "amount": centavos,
        "currency": "MXN",
        "reason": "Pago semanal a socio de flotilla",
        "expires_at": vence_en,
        "customer_info": {"name": nombre},
        "payout": {"payout_method": {"type": "cashout", "clabe": clabe}},
        "metadata": {"referencia": referencia},
    }


def _anio(v):
    """Conekta can return the expiry year as two digits ("30"); store four ("2030")."""
    n = _entero(v)
    return n + 2000 if n is not None and 0 <= n < 100 else n


def _entero(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None
