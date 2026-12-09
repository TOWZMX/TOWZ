"""CFDI 4.0 invoicing through a PAC (the SAT-authorised stamping provider).

The rest of the code talks only to `ProveedorCfdi`. Which provider runs is chosen by the CFDI_PROVEEDOR variable:
  ""          off: the endpoint answers 503 `facturacion_no_configurada`
  "falso"     the built-in test provider: it invents a UUID and has NO fiscal value (tests and demos)
  "facturapi" Facturapi, written from its public documentation. NOT yet run against its sandbox: see docs/integrations.md.
"""
import uuid
from dataclasses import dataclass, field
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


@dataclass
class SolicitudCfdi:
    referencia_interna: str  # our FacturaCfdi id, so a retry can be traced
    receptor: Receptor
    descripcion: str
    total: Decimal  # what the client pays
    metodo_pago: str  # PUE or PPD
    forma_pago: str  # c_FormaPago: 01 cash, 04 credit card, 99 to be defined (PPD)


@dataclass
class ResultadoTimbrado:
    uuid_sat: str
    referencia: str  # the PAC's own id, needed to cancel or download
    es_prueba: bool = False


class ProveedorCfdi(Protocol):
    def timbrar(self, solicitud: SolicitudCfdi) -> ResultadoTimbrado: ...
    def cancelar(self, referencia: str, motivo: str = "02") -> None: ...
    def descargar(self, referencia: str, tipo: str) -> tuple[bytes, str]: ...  # (content, content-type); tipo "pdf" or "xml"


@dataclass
class ProveedorFalso:
    """Test provider. It records what it was asked and never touches the network."""

    timbradas: list = field(default_factory=list)
    canceladas: list = field(default_factory=list)
    fallar_con: str = ""  # set to an error code to make timbrar fail

    def timbrar(self, solicitud: SolicitudCfdi) -> ResultadoTimbrado:
        if self.fallar_con:
            raise ErrorProveedor(self.fallar_con, "fallo simulado")
        self.timbradas.append(solicitud)
        return ResultadoTimbrado(str(uuid.uuid5(uuid.NAMESPACE_URL, "towz-prueba/" + solicitud.referencia_interna)), "falso-" + solicitud.referencia_interna, True)

    def cancelar(self, referencia: str, motivo: str = "02") -> None:
        self.canceladas.append((referencia, motivo))

    def descargar(self, referencia: str, tipo: str) -> tuple[bytes, str]:
        return b"FACTURA DE PRUEBA - SIN VALIDEZ FISCAL", "text/plain; charset=utf-8"


class ProveedorFacturapi:
    """Facturapi REST API v2. Shapes follow its public documentation; confirm them against the sandbox before going live."""

    def __init__(self, api_key: str, base: str):
        self.api_key, self.base = api_key, base.rstrip("/")

    def _cabeceras(self):
        return {"Authorization": f"Bearer {self.api_key}"}

    def _llamar(self, metodo: str, ruta: str, **kw):
        try:
            r = requests.request(metodo, self.base + ruta, headers=self._cabeceras(), timeout=20, **kw)
        except requests.RequestException as e:
            raise ErrorProveedor("pac_no_disponible", str(e)[:200])
        if r.status_code in (401, 403):
            raise ErrorProveedor("pac_credenciales", "El proveedor rechazó la llave de acceso.")
        if r.status_code >= 500:
            raise ErrorProveedor("pac_no_disponible", f"HTTP {r.status_code}")
        if r.status_code >= 400:
            try:
                msg = r.json().get("message", "")
            except ValueError:
                msg = ""
            raise ErrorProveedor("pac_rechazo", msg[:300])
        return r

    def timbrar(self, s: SolicitudCfdi) -> ResultadoTimbrado:
        from .models import ConfiguracionFiscal

        r = s.receptor
        fiscal = ConfiguracionFiscal.actual()  # edited by the superuser in Central; the environment only seeds the first row
        cuerpo = {
            "customer": {
                "legal_name": r.razon_social, "tax_id": r.rfc, "tax_system": r.regimen_fiscal,
                "address": {"zip": r.codigo_postal},
                **({"email": r.correo} if r.correo else {}),
            },
            "items": [{
                "quantity": 1,
                "product": {
                    "description": s.descripcion, "product_key": fiscal.clave_prod_serv, "unit_key": fiscal.clave_unidad,
                    "price": float(s.total), "tax_included": fiscal.precio_incluye_iva,
                },
            }],
            "use": r.uso_cfdi, "payment_form": s.forma_pago, "payment_method": s.metodo_pago,
        }
        j = self._llamar("POST", "/invoices", json=cuerpo).json()
        if not j.get("uuid") or not j.get("id"):
            raise ErrorProveedor("pac_respuesta_invalida", "Falta uuid o id en la respuesta.")
        return ResultadoTimbrado(j["uuid"], j["id"])

    def cancelar(self, referencia: str, motivo: str = "02") -> None:
        self._llamar("DELETE", f"/invoices/{referencia}", params={"motive": motivo})

    def descargar(self, referencia: str, tipo: str) -> tuple[bytes, str]:
        r = self._llamar("GET", f"/invoices/{referencia}/{'pdf' if tipo == 'pdf' else 'xml'}")
        return r.content, r.headers.get("Content-Type", "application/octet-stream")


def obtener_proveedor() -> ProveedorCfdi | None:
    """The configured provider, or None when invoicing is off or half configured."""
    nombre = settings.CFDI_PROVEEDOR
    if nombre == "falso":
        return ProveedorFalso()
    if nombre == "facturapi" and settings.FACTURAPI_API_KEY:
        return ProveedorFacturapi(settings.FACTURAPI_API_KEY, settings.FACTURAPI_URL)
    return None
