"""Payment complement (REP 2.0) for PPD invoices: credit orders are invoiced one by one as PPD / form 99 (accountant, 9 Dec) and, each
time the organization pays and Central reconciles the transfer, one complement is stamped for that payment.

Rules enforced here, because the SAT rejects the complement otherwise:
- only a stamped, active PPD invoice can receive one;
- the amount cannot exceed the balance, and the installment number and previous balance are computed here, never typed;
- a complement still being stamped (or cancelled) blocks the next one, so installments stay in order.
"""
import hashlib
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.audit.service import registrar
from apps.orders.pricing import q

from . import cfdi
from .models import ComplementoPago, ConfiguracionFiscal, EstatusTimbrado, FacturaCfdi, MetodoSat

ACTIVOS = (EstatusTimbrado.PENDIENTE, EstatusTimbrado.TIMBRADA, EstatusTimbrado.CANCELANDO)
EN_TRAMITE = (EstatusTimbrado.PENDIENTE, EstatusTimbrado.CANCELANDO)
IVA = Decimal("1.16")


class ErrorRep(Exception):
    """A rule was broken. `codigo` is stable for the apps."""

    def __init__(self, codigo: str, http: int = 409, **extra):
        super().__init__(codigo)
        self.codigo, self.http, self.extra = codigo, http, extra


def total_factura(f: FacturaCfdi) -> Decimal:
    """What the invoice adds up to. The price already includes VAT (confirmed 9 Dec) unless the Panel says otherwise."""
    base = Decimal(f.orden.total_final or 0)
    return q(base if ConfiguracionFiscal.actual().precio_incluye_iva else base * IVA)


def pagado(f: FacturaCfdi) -> Decimal:
    return sum((c.monto for c in f.complementos.filter(estatus_timbrado__in=ACTIVOS)), Decimal("0.00"))


def resumen(f: FacturaCfdi) -> dict:
    if f.metodo_sat != MetodoSat.PPD or f.es_global or f.orden_id is None:
        return {"aplica": False}
    total, ya = total_factura(f), pagado(f)
    return {"aplica": True, "total": str(total), "pagado": str(ya), "saldo": str(q(total - ya))}


def _clave(f: FacturaCfdi, parcialidad: int, monto: Decimal, fecha: date, referencia: str) -> str:
    """Same payment, same key: a retry after a timeout cannot stamp the complement twice."""
    h = hashlib.sha256(f"{f.pk}|{parcialidad}|{monto}|{fecha}|{referencia}".encode()).hexdigest()
    return "rep-" + h[:40]


def registrar_pago(f: FacturaCfdi, usuario, monto: Decimal, fecha: date, forma: str, referencia: str, proveedor) -> ComplementoPago:
    monto = q(monto)
    if monto <= 0:
        raise ErrorRep("monto_invalido", 400)
    if fecha > timezone.localdate():
        raise ErrorRep("fecha_futura", 400)
    with transaction.atomic():
        f = FacturaCfdi.objects.select_for_update(of=("self",)).select_related("orden").get(pk=f.pk)  # two taps must not take the same balance
        if f.es_global or f.orden_id is None or f.metodo_sat != MetodoSat.PPD:
            raise ErrorRep("factura_sin_complemento")  # only PPD invoices of one order get a payment complement
        if f.estatus_timbrado != EstatusTimbrado.TIMBRADA or not f.uuid_sat:
            raise ErrorRep("factura_no_timbrada")
        if f.complementos.filter(estatus_timbrado__in=EN_TRAMITE).exists():
            raise ErrorRep("complemento_en_tramite")
        total, ya = total_factura(f), pagado(f)
        saldo = q(total - ya)
        if monto > saldo:
            raise ErrorRep("monto_excede_saldo", saldo=str(saldo))
        parcialidad = f.complementos.filter(estatus_timbrado__in=ACTIVOS).count() + 1
        c = ComplementoPago.objects.create(
            factura=f, monto=monto, fecha_pago=fecha, forma_pago_sat=forma, referencia=referencia[:80], parcialidad=parcialidad,
            saldo_anterior=saldo, registrado_por=usuario,
        )
    solicitud = cfdi.SolicitudRep(
        referencia_interna=str(c.pk),
        receptor=cfdi.Receptor(f.receptor_rfc, f.receptor_nombre, f.receptor_cp, f.receptor_regimen, f.uso_cfdi),
        uuid_factura=f.uuid_sat, monto=monto, parcialidad=parcialidad, saldo_anterior=saldo, forma_pago=forma, fecha_pago=fecha,
        base_iva=q(monto / IVA), clave_idempotencia=_clave(f, parcialidad, monto, fecha, referencia),
    )
    folio = f.orden.folio_global or ""
    try:
        r = proveedor.timbrar_pago(solicitud)
    except cfdi.ErrorProveedor as e:
        c.estatus_timbrado, c.error_pac = EstatusTimbrado.ERROR, e.codigo[:40]
        c.save(update_fields=["estatus_timbrado", "error_pac"])
        registrar(usuario, "central", "complemento_pago_error", folio=folio, factura=str(f.pk), complemento=str(c.pk), codigo=e.codigo)
        raise ErrorRep("pac_error", 502, motivo=e.codigo, detalle=e.detalle, complemento=str(c.pk))
    c.estatus_timbrado = EstatusTimbrado.PENDIENTE if r.pendiente else EstatusTimbrado.TIMBRADA
    c.uuid_sat, c.pac_referencia, c.es_prueba, c.error_pac = r.uuid_sat, r.referencia[:80], r.es_prueba, ""
    c.save(update_fields=["estatus_timbrado", "uuid_sat", "pac_referencia", "es_prueba", "error_pac"])
    if r.uuid_sat:
        f.rep_uuid_sat = r.uuid_sat
        f.save(update_fields=["rep_uuid_sat"])
    registrar(usuario, "central", "complemento_pago_pendiente" if r.pendiente else "complemento_pago_timbrado", folio=folio, factura=str(f.pk),
              complemento=str(c.pk), uuid=r.uuid_sat, monto=str(monto), parcialidad=parcialidad, referencia=referencia[:80], prueba=r.es_prueba)
    return c


def refrescar(c: ComplementoPago, proveedor) -> None:
    """Where a pending stamp or cancellation stands. Never raises: the list must still load."""
    if c.estatus_timbrado not in EN_TRAMITE or not c.pac_referencia or proveedor is None:
        return
    try:
        e = proveedor.consultar(c.pac_referencia)
    except cfdi.ErrorProveedor:
        return
    nuevo = {"timbrada": EstatusTimbrado.TIMBRADA, "cancelada": EstatusTimbrado.CANCELADA, "cancelando": EstatusTimbrado.CANCELANDO}.get(e.estado)
    if nuevo is None or (nuevo == c.estatus_timbrado and e.uuid_sat == c.uuid_sat):
        return
    c.estatus_timbrado, c.uuid_sat = nuevo, e.uuid_sat or c.uuid_sat
    c.save(update_fields=["estatus_timbrado", "uuid_sat"])
    if nuevo == EstatusTimbrado.TIMBRADA and c.uuid_sat:
        FacturaCfdi.objects.filter(pk=c.factura_id).update(rep_uuid_sat=c.uuid_sat)
    registrar(None, "sistema", "complemento_pago_actualizado", complemento=str(c.pk), estatus=nuevo, uuid=c.uuid_sat)
