"""Payments from organizations on credit orders (government, insurers, companies).

A credit trip is collected from the organization by transfer, not from a card. Central records each transfer here. Once the
payments add up to the order's total the order is marked paid (`credito_pagado_en`, dated by the transfer date of the last payment), and only
then does the fleet owner's share enter a weekly payout: TOWZ pays owners with money it has received. Partial payments are allowed and add up.

Recording a payment here does not stamp the SAT payment complement (REP 2.0). That is a separate step on the invoice
(`facturas/<id>/pagos/`), because the accountant may want to reconcile the transfer first.
"""
from datetime import datetime, time
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.audit.service import registrar
from apps.orders.models import EstatusOrden, MetodoPago, Orden
from apps.orders.pricing import q

from .models import PagoCredito

CERO = Decimal("0.00")


class ErrorCredito(Exception):
    """A rule was broken. `codigo` is stable for the apps."""

    def __init__(self, codigo: str, http: int = 409, **extra):
        super().__init__(codigo)
        self.codigo, self.http, self.extra = codigo, http, extra


def pagado(orden: Orden) -> Decimal:
    return q(sum((p.monto for p in orden.pagos_credito.all()), CERO))


def resumen(orden: Orden) -> dict:
    total = q(orden.total_final or 0)
    ya = pagado(orden)
    return {
        "total": str(total), "pagado": str(ya), "saldo": str(q(max(total - ya, CERO))),
        "pagada": orden.credito_pagado_en is not None,
        "pagada_en": orden.credito_pagado_en.isoformat() if orden.credito_pagado_en else None,
    }


def registrar_pago(orden_id, usuario, monto: Decimal, fecha, referencia: str = "") -> tuple[Orden, PagoCredito]:
    monto = q(monto)
    with transaction.atomic():
        orden = Orden.objects.select_for_update().get(pk=orden_id)
        if orden.metodo_pago != MetodoPago.CREDITO_PPD:
            raise ErrorCredito("no_es_credito")
        if orden.estatus != EstatusOrden.COMPLETADA:
            raise ErrorCredito("orden_no_completada")
        if monto <= CERO:
            raise ErrorCredito("monto_invalido", 400)
        if fecha > timezone.localdate():
            raise ErrorCredito("fecha_futura", 400)
        total, ya = q(orden.total_final or 0), pagado(orden)
        saldo = q(total - ya)
        if saldo <= CERO:
            raise ErrorCredito("ya_pagada")
        if monto > saldo:
            raise ErrorCredito("excede_saldo", saldo=str(saldo))
        pago = PagoCredito.objects.create(orden=orden, monto=monto, fecha_pago=fecha, referencia=referencia, registrado_por=usuario)
        if q(ya + monto) >= total:
            # The day the money arrived (the transfer date Central enters) decides which weekly payout picks it up. A payment
            # entered late is simply caught by the next run, because the payout looks only at an upper bound.
            hoy = timezone.localdate()
            orden.credito_pagado_en = timezone.now() if fecha >= hoy else timezone.make_aware(datetime.combine(fecha, time(12, 0)))
            orden.save(update_fields=["credito_pagado_en"])
        registrar(usuario, "admin", "pago_credito_registrado", folio=orden.folio_global or "", monto=str(monto), referencia=referencia,
                  liquidada=orden.credito_pagado_en is not None)
        return orden, pago
