"""Monthly global invoice ("Factura Global al Público en General") for the orders nobody asked an invoice for.

Accountant, 9 Dec 2026: clients without an RFC are covered by one global invoice per month, to the generic receptor
(XAXX010101000, regime 616, use S01), stamped within 24 hours after the month ends. Credit orders of organizations are NOT
here: they are invoiced one by one (PPD) and get payment complements.

It is one invoice per month AND payment form (01 cash, 04 card), because a PUE invoice carries a single form. That split is
my reading of the SAT rules and is on the list for the accountant (docs/integrations.md).

Safe to run every day: an order that already sits in a stamped, pending or being-cancelled global invoice, or that has its own
individual invoice, is left out. Cancelling a global invoice frees its orders for the next run. A failed attempt leaves a row in
`error` and the next run retries with the same idempotency key, so the PAC cannot stamp twice."""
import hashlib
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.service import registrar
from apps.orders.models import EstatusOrden, EstatusPago, MetodoPago, Orden
from apps.orders.pricing import q

from . import cfdi
from .models import EstatusTimbrado, FacturaCfdi, MetodoSat

ACTIVAS = (EstatusTimbrado.PENDIENTE, EstatusTimbrado.TIMBRADA, EstatusTimbrado.CANCELANDO)
FORMAS = {MetodoPago.EFECTIVO: "01", MetodoPago.CONEKTA_TARJETA: "04"}


class ErrorGlobal(Exception):
    def __init__(self, codigo: str, detalle: str = ""):
        super().__init__(codigo)
        self.codigo, self.detalle = codigo, detalle


@dataclass
class GrupoGlobal:
    forma_pago: str
    ordenes: int
    total: Decimal
    resultado: str = ""  # "simulado", "timbrada", "pendiente", "error" or "ya_emitida"
    factura: str = ""
    error: str = ""


@dataclass
class ResultadoGlobal:
    mes: str
    grupos: list = field(default_factory=list)
    en_revision: int = 0  # refunded orders left out: someone has to decide
    dias_desde_cierre: int = 0  # more than 1 means the 24-hour window after the month end was missed
    fuera_de_plazo: bool = False


def mes_anterior(hoy: date) -> str:
    anio, mes = (hoy.year - 1, 12) if hoy.month == 1 else (hoy.year, hoy.month - 1)
    return f"{anio:04d}-{mes:02d}"


def _rango(mes: str) -> tuple[datetime, datetime]:
    try:
        anio, m = int(mes[:4]), int(mes[5:7])
        assert len(mes) == 7 and mes[4] == "-" and 1 <= m <= 12
    except (ValueError, AssertionError):
        raise ErrorGlobal("mes_invalido", "El mes debe ser AAAA-MM.")
    sig = date(anio + (m == 12), 1 if m == 12 else m + 1, 1)
    return timezone.make_aware(datetime.combine(date(anio, m, 1), time.min)), timezone.make_aware(datetime.combine(sig, time.min))


def ordenes_sin_factura(mes: str):
    """Completed orders of the month, paid by clients (cash or card), with no invoice of their own and in no active global invoice."""
    ini, fin = _rango(mes)
    return Orden.objects.filter(
        estatus__in=(EstatusOrden.COMPLETADA, EstatusOrden.LIQUIDADA), total_final__gt=0, ts_fin__gte=ini, ts_fin__lt=fin,
        organizacion_cliente__isnull=True, metodo_pago__in=list(FORMAS),
    ).filter(Q(metodo_pago=MetodoPago.EFECTIVO) | Q(estatus_pago=EstatusPago.CAPTURADO)).exclude(
        facturas__estatus_timbrado__in=ACTIVAS,
    ).exclude(facturas_globales__estatus_timbrado__in=ACTIVAS)


def _con_reembolso(mes: str):
    return ordenes_sin_factura(mes).filter(monto_reembolsado__gt=0)


def _clave(mes: str, forma: str, ids: list) -> str:
    h = hashlib.sha256((f"{mes}|{forma}|" + ",".join(sorted(str(i) for i in ids))).encode()).hexdigest()
    return "glob-" + h[:40]


def generar(mes: str | None = None, hoy: date | None = None, simular: bool = False, proveedor=None) -> ResultadoGlobal:
    hoy = hoy or timezone.localdate()
    mes = mes or mes_anterior(hoy)
    ini, fin = _rango(mes)
    r = ResultadoGlobal(mes=mes)
    r.dias_desde_cierre = (hoy - fin.date()).days + 1 if hoy >= fin.date() else 0
    r.fuera_de_plazo = r.dias_desde_cierre > 1
    if hoy < fin.date():
        raise ErrorGlobal("mes_no_cerrado", "El mes todavía no termina.")
    if not simular:
        if not settings.CFDI_EMISOR_CP:
            raise ErrorGlobal("emisor_cp_no_configurado", "Falta CFDI_EMISOR_CP: la factura global lleva el código postal fiscal del emisor.")
        proveedor = proveedor or cfdi.obtener_proveedor()
        if proveedor is None:
            raise ErrorGlobal("facturacion_no_configurada")
        _refrescar_pendientes(mes, proveedor)
    r.en_revision = _con_reembolso(mes).count()
    base = ordenes_sin_factura(mes).exclude(monto_reembolsado__gt=0)
    for metodo, forma in FORMAS.items():
        ids = list(base.filter(metodo_pago=metodo).values_list("pk", flat=True))
        if not ids:
            continue
        if simular:
            r.grupos.append(GrupoGlobal(forma, len(ids), q(sum(Orden.objects.filter(pk__in=ids).values_list("total_final", flat=True))), "simulado"))
            continue
        r.grupos.append(_emitir(mes, forma, ids, proveedor))
    return r


def _refrescar_pendientes(mes: str, proveedor) -> None:
    from .views_cfdi import _refrescar

    for f in FacturaCfdi.objects.filter(es_global=True, mes_fiscal=mes, estatus_timbrado__in=(EstatusTimbrado.PENDIENTE, EstatusTimbrado.CANCELANDO)):
        _refrescar(f, proveedor)


def _emitir(mes: str, forma: str, ids: list, proveedor) -> GrupoGlobal:
    with transaction.atomic():
        # Lock the orders and look again: two runs at once must not put the same order in two invoices.
        bloqueadas = list(Orden.objects.select_for_update().filter(pk__in=ids).values_list("pk", flat=True))
        ids = [i for i in bloqueadas if ordenes_sin_factura(mes).filter(pk=i).exists()]
        if not ids:
            return GrupoGlobal(forma, 0, Decimal("0.00"), "ya_emitida")
        total = q(sum(Orden.objects.filter(pk__in=ids).values_list("total_final", flat=True)))
        f = FacturaCfdi.objects.create(
            orden=None, es_global=True, receptor_rfc=cfdi.RFC_PUBLICO_GENERAL, receptor_nombre=cfdi.NOMBRE_PUBLICO_GENERAL,
            receptor_cp=settings.CFDI_EMISOR_CP, receptor_regimen=cfdi.REGIMEN_PUBLICO_GENERAL, uso_cfdi=cfdi.USO_PUBLICO_GENERAL,
            metodo_sat=MetodoSat.PUE, forma_pago_sat=forma, mes_fiscal=mes, emisor_rfc=settings.CFDI_EMISOR_RFC,
        )
        f.ordenes.set(ids)
    anio, m = int(mes[:4]), mes[5:7]
    solicitud = cfdi.SolicitudCfdi(
        referencia_interna=str(f.pk),
        receptor=cfdi.Receptor(f.receptor_rfc, f.receptor_nombre, f.receptor_cp, f.receptor_regimen, f.uso_cfdi),
        descripcion=f"Servicios de arrastre de vehículo del mes {mes} (público en general)", total=total, metodo_pago=MetodoSat.PUE, forma_pago=forma,
        periodo_global=cfdi.PeriodoGlobal("month", m, anio), clave_idempotencia=_clave(mes, forma, ids),
    )
    g = GrupoGlobal(forma, len(ids), total, factura=str(f.pk))
    try:
        res = proveedor.timbrar(solicitud)
    except cfdi.ErrorProveedor as e:
        f.estatus_timbrado, f.error_pac = EstatusTimbrado.ERROR, e.codigo[:40]
        f.save(update_fields=["estatus_timbrado", "error_pac"])
        registrar(None, "sistema", "factura_global_error", mes=mes, forma=forma, ordenes=len(ids), codigo=e.codigo, factura=str(f.pk))
        g.resultado, g.error = "error", e.codigo
        return g
    f.estatus_timbrado = EstatusTimbrado.PENDIENTE if res.pendiente else EstatusTimbrado.TIMBRADA
    f.uuid_sat, f.pac_referencia, f.es_prueba, f.error_pac = res.uuid_sat, res.referencia[:80], res.es_prueba, ""
    f.save(update_fields=["estatus_timbrado", "uuid_sat", "pac_referencia", "es_prueba", "error_pac"])
    registrar(None, "sistema", "factura_global_pendiente" if res.pendiente else "factura_global_timbrada", mes=mes, forma=forma, ordenes=len(ids),
              total=str(total), uuid=res.uuid_sat, factura=str(f.pk), prueba=res.es_prueba)
    g.resultado = g.resultado or ("pendiente" if res.pendiente else "timbrada")
    return g
