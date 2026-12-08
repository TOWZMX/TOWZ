"""Card payments for orders: pre-authorize at request, capture or release when the order ends, refunds.

Capture and release go through an outbox: the decision is saved on the order inside the same transaction as the
status change (`pago_pendiente`), and executed right after commit. If Conekta is down, the order is still correct
and the pending action is retried (management command, or the admin action) and never forgotten.
"""
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils.module_loading import import_string

from apps.audit.service import registrar
from apps.orders.models import EstatusPago, MetodoPago, Orden
from apps.orders.pricing import q

from .errors import PagoError, PagosNoDisponibles


def gateway():
    return import_string(settings.PAYMENTS_GATEWAY)()


def centavos(monto) -> int:
    return int((Decimal(monto) * 100).to_integral_value())


def usa_tarjeta(orden) -> bool:
    return orden.metodo_pago == MetodoPago.CONEKTA_TARJETA


def preautorizar_orden(orden, token: str):
    """Hold the order total on the card. Raises PagoRechazado or PagosNoDisponibles."""
    res = gateway().preautorizar(str(orden.pk), centavos(orden.total_final), token, orden.cliente)
    orden.conekta_order_id, orden.estatus_pago = res["id"], EstatusPago.PREAUTORIZADO
    orden.save(update_fields=["conekta_order_id", "estatus_pago"])


def programar(orden, accion: str, monto=None):
    """Record what to do with the held amount and run it after the surrounding transaction commits."""
    if not usa_tarjeta(orden) or orden.estatus_pago != EstatusPago.PREAUTORIZADO:
        return
    if accion == "capturar" and (monto is None or q(monto) <= 0):
        accion, monto = "liberar", None
    orden.pago_pendiente = {"accion": accion, **({"monto": str(q(monto))} if monto is not None else {})}
    orden.save(update_fields=["pago_pendiente"])
    pk = orden.pk
    transaction.on_commit(lambda: procesar_pendiente(pk))


def _marcar(o, estatus, monto=None):
    o.estatus_pago = estatus
    if monto is not None:
        o.monto_capturado = monto
    o.pago_pendiente, o.pago_error = None, ""


def procesar_pendiente(orden_id) -> bool:
    """Run the saved action. True when nothing is pending any more."""
    with transaction.atomic():
        o = Orden.objects.select_for_update().get(pk=orden_id)
        p = o.pago_pendiente
        if not p:
            return True
        gw = gateway()
        try:
            if o.pago_error:  # a retry: the earlier call may have worked and only the answer got lost
                actual = gw.obtener(o.conekta_order_id).get("payment_status")
                if p["accion"] == "capturar" and actual == "paid":
                    _marcar(o, EstatusPago.CAPTURADO, Decimal(p["monto"]))
                    o.save()
                    return True
                if p["accion"] == "liberar" and actual in ("voided", "canceled"):
                    _marcar(o, EstatusPago.LIBERADO)
                    o.save()
                    return True
            if p["accion"] == "capturar":
                gw.capturar(o.conekta_order_id, centavos(p["monto"]))
                _marcar(o, EstatusPago.CAPTURADO, Decimal(p["monto"]))
            else:
                gw.liberar(o.conekta_order_id)
                _marcar(o, EstatusPago.LIBERADO)
            o.save()
            return True
        except PagoError as e:
            if o.pago_error != e.codigo:
                registrar(None, "sistema", "pago_pendiente_fallo", folio=o.folio_global or "", codigo=e.codigo, detalle=e.detalle, operacion=p["accion"])
            o.pago_error = e.codigo
            o.save(update_fields=["pago_error"])
            return False


def procesar_todos_los_pendientes() -> tuple:
    ids = list(Orden.objects.filter(pago_pendiente__isnull=False).values_list("pk", flat=True))
    ok = sum(procesar_pendiente(i) for i in ids)
    return ok, len(ids) - ok


def reembolsar(orden, admin, monto=None, razon="requested_by_customer") -> Decimal:
    """Refund part or all of what was captured. Admin only (checked by the view). Returns the amount refunded."""
    with transaction.atomic():
        o = Orden.objects.select_for_update().get(pk=orden.pk)
        if not usa_tarjeta(o) or o.estatus_pago not in (EstatusPago.CAPTURADO, EstatusPago.REEMBOLSADO) or not o.monto_capturado:
            raise PagoError("orden_no_reembolsable")
        disponible = q(o.monto_capturado - (o.monto_reembolsado or 0))
        monto = q(monto) if monto is not None else disponible
        if monto <= 0 or monto > disponible:
            raise PagoError("monto_invalido")
        gateway().reembolsar(o.conekta_order_id, centavos(monto), razon)
        o.monto_reembolsado = q((o.monto_reembolsado or 0) + monto)
        if o.monto_reembolsado >= o.monto_capturado:
            o.estatus_pago = EstatusPago.REEMBOLSADO
        o.save(update_fields=["monto_reembolsado", "estatus_pago"])
        registrar(admin, "central", "orden_reembolsada", folio=o.folio_global or "", monto=str(monto), razon=razon)
    return monto


def _uuid_o_none(v):
    try:
        return uuid.UUID(str(v))
    except (ValueError, TypeError):
        return None


def sincronizar(conekta_order_id: str) -> str:
    """Bring our order in line with what Conekta says. The webhook only tells us WHERE to look: we re-read the order
    with our private key, so a forged notification can do nothing but make us re-read. Idempotent."""
    datos = gateway().obtener(conekta_order_id)
    ref = _uuid_o_none((datos.get("metadata") or {}).get("orden_id"))
    with transaction.atomic():
        o = Orden.objects.select_for_update().filter(conekta_order_id=conekta_order_id).first()
        if o is None and ref:
            o = Orden.objects.select_for_update().filter(pk=ref).first()
        if o is None:
            return "orden_desconocida"
        estado = datos.get("payment_status")
        if estado == "pre_authorized" and o.estatus_pago == EstatusPago.SIN_PAGO:
            o.conekta_order_id, o.estatus_pago = conekta_order_id, EstatusPago.PREAUTORIZADO
            o.save(update_fields=["conekta_order_id", "estatus_pago"])
            if o.estatus == "cancelada":  # an authorization we lost track of (timeout): release it
                programar(o, "liberar")
                return "preautorizacion_huerfana_liberada"
            return "preautorizada"
        if estado == "paid" and o.estatus_pago in (EstatusPago.PREAUTORIZADO, EstatusPago.SIN_PAGO):
            cobrado = q(Decimal(datos.get("amount", 0)) / 100)
            o.conekta_order_id = conekta_order_id
            _marcar(o, EstatusPago.CAPTURADO, o.monto_capturado or cobrado)
            o.save()
            return "capturada"
        if estado in ("voided", "canceled", "expired") and o.estatus_pago in (EstatusPago.PREAUTORIZADO, EstatusPago.SIN_PAGO):
            _marcar(o, EstatusPago.LIBERADO)
            o.save()
            return "liberada"
        if estado == "refunded":
            o.estatus_pago, o.monto_reembolsado = EstatusPago.REEMBOLSADO, o.monto_capturado
            o.save(update_fields=["estatus_pago", "monto_reembolsado"])
            return "reembolsada"
        if estado == "partially_refunded":
            o.monto_reembolsado = q(Decimal(datos.get("amount_refunded", 0)) / 100)
            o.save(update_fields=["monto_reembolsado"])
            return "reembolso_parcial"
        if estado == "declined" and o.estatus_pago == EstatusPago.SIN_PAGO:
            o.estatus_pago = EstatusPago.FALLIDO
            o.save(update_fields=["estatus_pago"])
            return "rechazada"
        if estado == "charged_back":
            registrar(None, "sistema", "contracargo", folio=o.folio_global or "", conekta_order_id=conekta_order_id)
            return "contracargo"
        return "sin_cambios"
