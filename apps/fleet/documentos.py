"""License and unit-document expiry: what is expiring, and who must be blocked.

A document is valid through its expiry date (inclusive). From `aviso_dias` days before it, it is "por_vencer";
the day after, it is "vencido". Blocking applies when an operator goes available, when offers are listed and when
an offer is accepted. A trip already in progress is never interrupted. All rules come from ConfiguracionDocumentos.
"""
from datetime import date

from django.utils import timezone

from .models import ConfiguracionDocumentos

ETIQUETAS = {
    "licencia": "Licencia de conducir",
    "poliza": "Póliza de seguro",
    "tarjeta_circulacion": "Tarjeta de circulación",
}


def _estado(vence, hoy: date, cfg) -> tuple[str, int | None]:
    if vence is None:
        return "sin_fecha", None
    dias = (vence - hoy).days
    if dias < 0:
        return "vencido", dias
    return ("por_vencer" if dias <= cfg.aviso_dias else "vigente"), dias


def _fila(clave, vence, hoy, cfg, **extra):
    estado, dias = _estado(vence, hoy, cfg)
    return {"documento": clave, "etiqueta": ETIQUETAS[clave], "vence": vence, "dias": dias, "estado": estado, **extra}


def documentos_de(operador, unidad, hoy=None, cfg=None) -> list[dict]:
    """Every checked document of this operator (license) and unit (policy, circulation card), with its state."""
    cfg = cfg or ConfiguracionDocumentos.actual()
    hoy = hoy or timezone.localdate()
    filas = []
    if operador is not None and cfg.revisar_licencia:
        filas.append(_fila("licencia", operador.licencia_vigencia, hoy, cfg))
    if unidad is not None and cfg.revisar_poliza:
        filas.append(_fila("poliza", unidad.poliza_vigencia, hoy, cfg))
    if unidad is not None and cfg.revisar_tarjeta_circulacion:
        filas.append(_fila("tarjeta_circulacion", unidad.tarjeta_circulacion_vigencia, hoy, cfg))
    return filas


def bloqueantes(operador, unidad, hoy=None, cfg=None) -> list[dict]:
    """The documents that stop this operator on this unit from working. Empty list: free to work."""
    cfg = cfg or ConfiguracionDocumentos.actual()
    if not cfg.bloqueo_activo:
        return []
    return [d for d in documentos_de(operador, unidad, hoy, cfg)
            if d["estado"] == "vencido" or (d["estado"] == "sin_fecha" and cfg.exigir_fecha)]


def avisos(operador, unidad, hoy=None, cfg=None) -> list[dict]:
    """What Drive shows as a warning: anything expired, expiring soon, or (when required) missing."""
    return [d for d in documentos_de(operador, unidad, hoy, cfg) if d["estado"] in ("vencido", "por_vencer", "sin_fecha")]


def detalle_para_api(filas: list[dict]) -> list[dict]:
    return [{**f, "vence": f["vence"].isoformat() if f["vence"] else None} for f in filas]
