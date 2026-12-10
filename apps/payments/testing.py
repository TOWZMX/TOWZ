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

    clientes = {}  # customer id -> {fuente id: {...}}
    fuentes_rechazadas = set()  # source ids whose charges are declined

    @classmethod
    def reset(cls):
        cls.ordenes, cls.llamadas, cls.caido, cls.fallar_operaciones = {}, [], False, 0
        cls.clientes, cls.fuentes_rechazadas = {}, set()

    def configurado(self):
        return True

    def _op(self, nombre, *args):
        self.llamadas.append((nombre, *args))
        if self.caido:
            raise PagosNoDisponibles("pagos_no_disponibles")
        if nombre in ("capturar", "liberar", "reembolsar") and FakeGateway.fallar_operaciones > 0:
            FakeGateway.fallar_operaciones -= 1
            raise PagosNoDisponibles("pagos_no_disponibles")

    def preautorizar(self, referencia, centavos, token, cliente, customer_id=None, fuente_id=None):
        self._op("preautorizar", referencia, centavos, token if not fuente_id else f"fuente:{fuente_id}")
        if fuente_id:
            if fuente_id not in self.clientes.get(customer_id, {}):
                raise PagoError("pago_error", "http 404")
            if fuente_id in self.fuentes_rechazadas:
                raise PagoRechazado("pago_rechazado", "declined")
        elif token in self.rechazar_tokens:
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

    # ---- saved cards ----
    def _nueva_fuente(self, customer_id, token):
        if token in self.rechazar_tokens:
            raise PagoRechazado("pago_rechazado", "declined")
        marca, ultimos4 = ("mastercard", "4444") if token == "tok_mc" else ("visa", "4242")
        fid = f"src_fake_{next(_ids)}"
        fuente = {"id": fid, "marca": marca, "ultimos4": ultimos4, "exp_mes": 12, "exp_anio": 2030}
        self.clientes[customer_id][fid] = fuente
        if token == "tok_fuente_rechazada":
            self.fuentes_rechazadas.add(fid)
        return dict(fuente)

    def crear_cliente(self, usuario, token):
        self._op("crear_cliente", str(usuario.pk), token)
        cid = f"cus_fake_{next(_ids)}"
        self.clientes[cid] = {}
        return cid, self._nueva_fuente(cid, token)

    def agregar_fuente(self, customer_id, token):
        self._op("agregar_fuente", customer_id, token)
        if customer_id not in self.clientes:
            raise PagoError("pago_error", "http 404")
        return self._nueva_fuente(customer_id, token)

    def borrar_fuente(self, customer_id, fuente_id):
        self._op("borrar_fuente", customer_id, fuente_id)
        self.clientes.get(customer_id, {}).pop(fuente_id, None)
        return {}
