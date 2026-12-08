"""In-memory stand-in for Conekta, used by the tests (and selected automatically by `manage.py test`)."""
import itertools

from .errors import PagoError, PagoRechazado, PagosNoDisponibles

_ids = itertools.count(1)


class FakeGateway:
    ordenes = {}  # conekta id -> dict like Conekta's order
    llamadas = []
    rechazar_tokens = {"tok_declined"}
    caido = False  # simulate Conekta unreachable
    fallar_operaciones = 0  # next N capture/void calls fail

    @classmethod
    def reset(cls):
        cls.ordenes, cls.llamadas, cls.caido, cls.fallar_operaciones = {}, [], False, 0

    def configurado(self):
        return True

    def _op(self, nombre, *args):
        self.llamadas.append((nombre, *args))
        if self.caido:
            raise PagosNoDisponibles("pagos_no_disponibles")
        if nombre in ("capturar", "liberar", "reembolsar") and FakeGateway.fallar_operaciones > 0:
            FakeGateway.fallar_operaciones -= 1
            raise PagosNoDisponibles("pagos_no_disponibles")

    def preautorizar(self, referencia, centavos, token, cliente):
        self._op("preautorizar", referencia, centavos, token)
        if token in self.rechazar_tokens:
            raise PagoRechazado("pago_rechazado", "declined")
        cid = f"ord_fake_{next(_ids)}"
        self.ordenes[cid] = {"id": cid, "payment_status": "pre_authorized", "amount": centavos, "amount_refunded": 0, "metadata": {"orden_id": referencia}}
        return {"id": cid, "estatus": "pre_authorized"}

    def _get(self, cid):
        if cid not in self.ordenes:
            raise PagoError("pago_error", "http 404")
        return self.ordenes[cid]

    def capturar(self, cid, centavos):
        self._op("capturar", cid, centavos)
        o = self._get(cid)
        if o["payment_status"] != "pre_authorized":
            raise PagoError("pago_error", "http 428")
        o["payment_status"], o["captured"] = "paid", centavos
        return o

    def liberar(self, cid):
        self._op("liberar", cid)
        o = self._get(cid)
        if o["payment_status"] != "pre_authorized":
            raise PagoError("pago_error", "http 428")
        o["payment_status"] = "voided"
        return o

    def reembolsar(self, cid, centavos, razon):
        self._op("reembolsar", cid, centavos, razon)
        o = self._get(cid)
        o["amount_refunded"] += centavos
        o["payment_status"] = "refunded" if o["amount_refunded"] >= o.get("captured", o["amount"]) else "partially_refunded"
        return o

    def obtener(self, cid):
        self._op("obtener", cid)
        return dict(self._get(cid))
