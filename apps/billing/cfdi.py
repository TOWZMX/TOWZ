"""CFDI 4.0 invoicing through a PAC (the SAT-authorised stamping provider).

The rest of the code talks only to `ProveedorCfdi`. Which provider runs is chosen by the CFDI_PROVEEDOR variable:
  ""          off: the endpoint answers 503 `facturacion_no_configurada`
  "falso"     the built-in test provider: it invents a UUID and has NO fiscal value (tests and demos)
  "facturapi" Facturapi REST API v2. Checked against its public API reference on 9 Dec 2026, NOT yet run against its
              sandbox (there is no account or key yet): see docs/integrations.md.
"""
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Protocol

import requests
from django.conf import settings


class ErrorProveedor(Exception):
    """The PAC refused or could not be reached. `codigo` is stable for the apps; `detalle` is the provider's own text."""

    def __init__(self, codigo: str, detalle: str = ""):
        super().__init__(codigo)
        self.codigo, self.detalle = codigo, detalle


@dataclass
class Receptor:
    rfc: str
    razon_social: str  # exactly as in the SAT constancia, without the company type (S.A. de C.V.)
    codigo_postal: str  # fiscal postal code of the receptor
    regimen_fiscal: str  # SAT catalogue c_RegimenFiscal, e.g. 601, 612, 626
    uso_cfdi: str = "G03"  # c_UsoCFDI; G03 = general expenses
    correo: str = ""


# Receptor of every monthly global invoice (clients without an RFC). The SAT fixes these values.
RFC_PUBLICO_GENERAL = "XAXX010101000"
NOMBRE_PUBLICO_GENERAL = "PUBLICO EN GENERAL"
REGIMEN_PUBLICO_GENERAL = "616"  # sin obligaciones fiscales
USO_PUBLICO_GENERAL = "S01"  # sin efectos fiscales; the only use a global invoice accepts


@dataclass
class PeriodoGlobal:
    """The `global` block of a global invoice: what period it covers. `mes` is two digits, "01" to "12"."""

    periodicidad: str  # Facturapi names: "month" for the monthly one we issue
    mes: str
    anio: int


@dataclass
class SolicitudCfdi:
    referencia_interna: str  # our FacturaCfdi id, so a retry can be traced
    receptor: Receptor
    descripcion: str
    total: Decimal  # what the client pays
    metodo_pago: str  # PUE or PPD
    forma_pago: str  # c_FormaPago: 01 cash, 04 credit card, 99 to be defined (PPD)
    periodo_global: PeriodoGlobal | None = None  # set only for the monthly global invoice
    # Makes a repeated request of the same attempt harmless. Defaults to `referencia_interna`; the global invoice sets its own
    # (month + payment form + the orders it covers) so that running the command again after a timeout cannot stamp twice.
    clave_idempotencia: str = ""


@dataclass
class SolicitudRep:
    """A payment complement (REP 2.0) for one PPD invoice, for one payment received."""

    referencia_interna: str  # our ComplementoPago id
    receptor: Receptor
    uuid_factura: str  # UUID of the PPD invoice being paid
    monto: Decimal  # paid now, in MXN, with VAT
    parcialidad: int  # installment number, from 1
    saldo_anterior: Decimal  # balance before this payment
    forma_pago: str  # c_FormaPago of how the client paid, e.g. 03 transfer
    fecha_pago: date
    base_iva: Decimal  # the part of `monto` that is the VAT base (monto / 1.16)
    clave_idempotencia: str = ""  # deterministic for the same payment, so a retry after a timeout cannot stamp it twice


@dataclass
class ResultadoTimbrado:
    uuid_sat: str  # empty while `pendiente`
    referencia: str  # the PAC's own id, needed to cancel or download
    es_prueba: bool = False
    pendiente: bool = False  # the PAC accepted the request (HTTP 202 or status pending) but has not stamped it yet


@dataclass
class EstadoFactura:
    estado: str  # "pendiente", "timbrada", "cancelando" (the client or the SAT still has to confirm) or "cancelada"
    uuid_sat: str = ""


class ProveedorCfdi(Protocol):
    def timbrar(self, solicitud: SolicitudCfdi) -> ResultadoTimbrado: ...
    def timbrar_pago(self, solicitud: SolicitudRep) -> ResultadoTimbrado: ...
    def cancelar(self, referencia: str, motivo: str = "02", sustitucion: str = "") -> str: ...  # "cancelada" or "cancelando"
    def consultar(self, referencia: str) -> EstadoFactura: ...
    def descargar(self, referencia: str, tipo: str) -> tuple[bytes, str]: ...  # (content, content-type); tipo "pdf" or "xml"


@dataclass
class ProveedorFalso:
    """Test provider. It records what it was asked and never touches the network."""

    intentos: list = field(default_factory=list)  # every request received, also the ones that failed (to compare a retry's key)
    timbradas: list = field(default_factory=list)
    pagos: list = field(default_factory=list)
    canceladas: list = field(default_factory=list)
    fallar_con: str = ""  # set to an error code to make timbrar fail

    def timbrar(self, solicitud: SolicitudCfdi) -> ResultadoTimbrado:
        self.intentos.append(solicitud)
        if self.fallar_con:
            raise ErrorProveedor(self.fallar_con, "fallo simulado")
        self.timbradas.append(solicitud)
        return ResultadoTimbrado(str(uuid.uuid5(uuid.NAMESPACE_URL, "towz-prueba/" + solicitud.referencia_interna)), "falso-" + solicitud.referencia_interna, True)

    def timbrar_pago(self, solicitud: SolicitudRep) -> ResultadoTimbrado:
        self.intentos.append(solicitud)
        if self.fallar_con:
            raise ErrorProveedor(self.fallar_con, "fallo simulado")
        self.pagos.append(solicitud)
        return ResultadoTimbrado(str(uuid.uuid5(uuid.NAMESPACE_URL, "towz-prueba-rep/" + solicitud.referencia_interna)), "falso-rep-" + solicitud.referencia_interna, True)

    def cancelar(self, referencia: str, motivo: str = "02", sustitucion: str = "") -> str:
        self.canceladas.append((referencia, motivo))
        return "cancelada"

    def consultar(self, referencia: str) -> EstadoFactura:
        return EstadoFactura("timbrada", str(uuid.uuid5(uuid.NAMESPACE_URL, "towz-prueba/" + referencia.removeprefix("falso-"))))

    def descargar(self, referencia: str, tipo: str) -> tuple[bytes, str]:
        return b"FACTURA DE PRUEBA - SIN VALIDEZ FISCAL", "text/plain; charset=utf-8"


class ProveedorFacturapi:
    """Facturapi REST API v2 (https://www.facturapi.io/v2, `Authorization: Bearer <secret key>`, `sk_test_...` for test mode).

    Confirmed in the public API reference (9 Dec 2026): POST /invoices with an inline customer, items[].product, `use`,
    `payment_form`, `payment_method` (PUE default), `type` (I default), `external_id` and `idempotency_key`; HTTP 202 means
    accepted but not stamped yet; DELETE /invoices/{id}?motive=01..04&substitution= (required for 01 and 04) can leave the
    invoice `valid` with cancellation_status pending/verifying; GET /invoices/{id}/pdf, /xml and /zip; errors are
    {message, code, errors[]} with 400, 401, 404, 409, 429 and 500. NOT confirmed: the shape of the error for a receptor whose
    data does not match the SAT, and which dashboard settings a brand-new test organization needs."""

    TIMEOUT = 30  # seconds; a stamp normally takes a few seconds, the SAT can be slow

    def __init__(self, api_key: str, base: str):
        self.api_key, self.base = api_key, base.rstrip("/")

    def _cabeceras(self):
        return {"Authorization": f"Bearer {self.api_key}", "Accept-Language": "es"}

    @staticmethod
    def _mensaje(r) -> str:
        """The provider's own text: the top-level message plus the message of each entry in `errors`, without leaking anything else."""
        try:
            j = r.json()
        except ValueError:
            return ""
        if not isinstance(j, dict):
            return ""
        partes = [str(j.get("message", ""))] + [str(e.get("message", "")) for e in j.get("errors") or [] if isinstance(e, dict)]
        return "; ".join(p for p in dict.fromkeys(partes) if p)

    def _llamar(self, metodo: str, ruta: str, **kw):
        try:
            r = requests.request(metodo, self.base + ruta, headers=self._cabeceras(), timeout=self.TIMEOUT, **kw)
        except requests.RequestException as e:
            raise ErrorProveedor("pac_no_disponible", str(e)[:200])
        if r.status_code in (401, 403):
            raise ErrorProveedor("pac_credenciales", "El proveedor rechazó la llave de acceso.")
        if r.status_code == 404:
            raise ErrorProveedor("pac_no_encontrado", self._mensaje(r)[:300])
        if r.status_code == 409:  # for example idempotency_key_in_use: the same attempt is still being processed
            raise ErrorProveedor("pac_conflicto", self._mensaje(r)[:300])
        if r.status_code == 429 or r.status_code >= 500:
            raise ErrorProveedor("pac_no_disponible", f"HTTP {r.status_code}")
        if r.status_code >= 400:
            raise ErrorProveedor("pac_rechazo", self._mensaje(r)[:300])
        return r

    def timbrar(self, s: SolicitudCfdi) -> ResultadoTimbrado:
        from .models import ConfiguracionFiscal

        r = s.receptor
        fiscal = ConfiguracionFiscal.actual()  # edited by the superuser in Central; the environment only seeds the first row
        cuerpo = {
            "type": "I",
            "customer": {
                "legal_name": r.razon_social, "tax_id": r.rfc, "tax_system": r.regimen_fiscal,
                "address": {"zip": r.codigo_postal},
                # No email on purpose: this system sends no invoice emails yet, and Facturapi rejects addresses it does not
                # accept (the demo ones, for example), which would block an invoice that does not need one.
            },
            "items": [{
                "quantity": 1,
                "product": {
                    "description": s.descripcion, "product_key": fiscal.clave_prod_serv, "unit_key": fiscal.clave_unidad,
                    "unit_name": "Servicio", "price": float(Decimal(s.total).quantize(Decimal("0.01"))),
                    "tax_included": fiscal.precio_incluye_iva,
                },
            }],
            "use": r.uso_cfdi, "payment_form": s.forma_pago, "payment_method": s.metodo_pago,
            # Our own id: it lets staff find the invoice in the Facturapi dashboard, and a repeated request of the same attempt
            # cannot stamp twice.
            "external_id": s.referencia_interna, "idempotency_key": s.clave_idempotencia or s.referencia_interna,
        }
        if s.periodo_global:
            # Required by the API when the receptor is XAXX010101000 (public in general). `periodicity` uses Facturapi's own
            # names; "month" is the one its receipts guide shows. NOT yet run against the sandbox: see docs/integrations.md.
            cuerpo["global"] = {"periodicity": s.periodo_global.periodicidad, "months": s.periodo_global.mes, "year": s.periodo_global.anio}
        resp = self._llamar("POST", "/invoices", json=cuerpo)
        j = resp.json()
        if not isinstance(j, dict) or not j.get("id"):
            raise ErrorProveedor("pac_respuesta_invalida", "Falta el id de la factura en la respuesta.")
        if j.get("uuid"):
            return ResultadoTimbrado(j["uuid"], j["id"], es_prueba=j.get("livemode") is False)
        if resp.status_code == 202 or j.get("status") in ("pending", "draft"):
            return ResultadoTimbrado("", j["id"], es_prueba=j.get("livemode") is False, pendiente=True)
        raise ErrorProveedor("pac_respuesta_invalida", "Falta el uuid en la respuesta.")

    def timbrar_pago(self, s: SolicitudRep) -> ResultadoTimbrado:
        """Payment complement: an invoice of type P whose `complements` entry lists the PPD invoice paid. Body taken from
        Facturapi's "Pago" guide (9 Dec 2026): `related_documents[]` with uuid, amount, installment, last_balance (the balance
        BEFORE this payment) and the VAT `taxes` prorated to what was paid. The guide does not document `date`; it is sent
        because the SAT wants the payment date, and has NOT been run against the sandbox."""
        r = s.receptor
        cuerpo = {
            "type": "P",
            "customer": {"legal_name": r.razon_social, "tax_id": r.rfc, "tax_system": r.regimen_fiscal, "address": {"zip": r.codigo_postal}},
            "complements": [{
                "type": "pago",
                "data": [{
                    "payment_form": s.forma_pago, "date": s.fecha_pago.isoformat(),
                    "related_documents": [{
                        "uuid": s.uuid_factura, "amount": float(s.monto.quantize(Decimal("0.01"))), "installment": s.parcialidad,
                        "last_balance": float(s.saldo_anterior.quantize(Decimal("0.01"))),
                        "taxes": [{"base": float(s.base_iva.quantize(Decimal("0.01"))), "type": "IVA", "rate": 0.16}],
                    }],
                }],
            }],
            "external_id": s.referencia_interna, "idempotency_key": s.clave_idempotencia or s.referencia_interna,
        }
        resp = self._llamar("POST", "/invoices", json=cuerpo)
        j = resp.json()
        if not isinstance(j, dict) or not j.get("id"):
            raise ErrorProveedor("pac_respuesta_invalida", "Falta el id del complemento en la respuesta.")
        if j.get("uuid"):
            return ResultadoTimbrado(j["uuid"], j["id"], es_prueba=j.get("livemode") is False)
        if resp.status_code == 202 or j.get("status") in ("pending", "draft"):
            return ResultadoTimbrado("", j["id"], es_prueba=j.get("livemode") is False, pendiente=True)
        raise ErrorProveedor("pac_respuesta_invalida", "Falta el uuid en la respuesta.")

    @staticmethod
    def _estado(j: dict) -> EstadoFactura:
        if j.get("status") == "canceled":
            return EstadoFactura("cancelada", j.get("uuid") or "")
        if j.get("cancellation_status") in ("pending", "verifying"):
            return EstadoFactura("cancelando", j.get("uuid") or "")
        if j.get("uuid") and j.get("status") == "valid":
            return EstadoFactura("timbrada", j["uuid"])
        return EstadoFactura("pendiente", j.get("uuid") or "")

    def cancelar(self, referencia: str, motivo: str = "02", sustitucion: str = "") -> str:
        params = {"motive": motivo, **({"substitution": sustitucion} if sustitucion else {})}
        j = self._llamar("DELETE", f"/invoices/{referencia}", params=params).json()
        estado = self._estado(j if isinstance(j, dict) else {}).estado
        if estado not in ("cancelada", "cancelando"):
            raise ErrorProveedor("pac_respuesta_invalida", "La respuesta no dice que la factura quedó cancelada ni en trámite.")
        return estado

    def consultar(self, referencia: str) -> EstadoFactura:
        j = self._llamar("GET", f"/invoices/{referencia}").json()
        return self._estado(j if isinstance(j, dict) else {})

    def descargar(self, referencia: str, tipo: str) -> tuple[bytes, str]:
        tipo = "pdf" if tipo == "pdf" else "xml"
        r = self._llamar("GET", f"/invoices/{referencia}/{tipo}")
        mime = r.headers.get("Content-Type", "")
        if not mime or mime.startswith("application/octet-stream"):  # the reference does not state the type of the direct download
            mime = "application/pdf" if tipo == "pdf" else "application/xml"
        return r.content, mime


def obtener_proveedor() -> ProveedorCfdi | None:
    """The configured provider, or None when invoicing is off or half configured."""
    nombre = settings.CFDI_PROVEEDOR
    if nombre == "falso":
        return ProveedorFalso()
    if nombre == "facturapi" and settings.FACTURAPI_API_KEY:
        return ProveedorFacturapi(settings.FACTURAPI_API_KEY, settings.FACTURAPI_URL)
    return None
