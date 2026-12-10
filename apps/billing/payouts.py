"""Weekly payouts to fleet owners.

What TOWZ owes an owner: the owner's share (`payout_socio_monto`) of every completed card trip, because TOWZ received the
card money. What an owner owes TOWZ: its commission plus the API reserve on every cash trip (the running cash account).
Each week the two are netted: the card money is first used to clear the cash balance, and only the rest is paid out.

Nothing here talks to a bank. A payout is created as `pendiente` and someone pays it (SPEI from Conekta's dashboard or the
bank), then marks it as paid with the transfer reference. When Conekta's SPEI payouts are enabled, only the step that does
the transfer changes; the amounts, the netting and the audit trail stay as they are.

Safe to run again: a payout is unique per owner and period, and an order can be in at most one payout.

Rules from the 9 Dec 2026 answers:
- Card trips that were completed, and the cancellation fees that were really charged to a card, go in the payout. A cancellation
  fee is split 75/23/2 like any other charge.
- Trips with a refund or an open dispute (`en_disputa`) stay out until Central reviews them. Credit trips (government, insurers,
  companies) are collected from the organization by transfer: they enter a payout only once Central has recorded the full payment
  (`credito_pagado_en`, see `credito.py`), in the period of the last payment's transfer date.
- An owner without a CLABE does not lose the money: the payout is created as `retenido` and is released (becomes `pendiente`)
  the moment a CLABE is saved, or on the next run.
- The whole owner share goes to the owner. Paying the operators directly (`payout_dispersion_auto`) is not built: see
  `dispersar_automatico`.
- A cash block set by an admin (`bloqueo_manual`) is never lifted by the balance coming down.
"""
import logging
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import Organizacion, RolUsuario, TipoEntidad, Usuario
from apps.audit.service import registrar
from apps.catalogs.models import ConfiguracionGlobal
from apps.orders.models import EstatusOrden, EstatusPago, MetodoPago, Orden
from apps.orders.pricing import calcular_reparto, q
from apps.orders.services import ReglaDeNegocio, limite_efectivo, saldo_efectivo

from .models import EstatusPagoSocio, MovimientoCuentaCorriente, PagoSocio, TipoMovimiento

CERO = Decimal("0.00")

log = logging.getLogger(__name__)


def periodo_para(fecha: date, dia_semana: int) -> tuple[date, date]:
    """The full week (payout day to the day before the next one) that ended before the most recent payout day.

    With the payout day on Monday, any date from Monday 14 Dec to Sunday 20 Dec gives 7 Dec to 13 Dec."""
    inicio_ciclo = fecha - timedelta(days=(fecha.weekday() - dia_semana) % 7)
    return inicio_ciclo - timedelta(days=7), inicio_ciclo - timedelta(days=1)


def _limite_superior(fin: date) -> datetime:
    """First instant after the period, in the server's time zone (Monterrey)."""
    return timezone.make_aware(datetime.combine(fin + timedelta(days=1), time.min))


def _base_pagable(org: Organizacion, fin: date):
    """Trips of this owner that TOWZ has really been paid for, are not in any payout yet and are due by the end of the period.
    Card: completed trips, and cancelled trips where a cancellation fee was captured (due when the trip ended).
    Credit: completed trips once the organization has paid the full total (due on the transfer date of the last payment)."""
    limite = _limite_superior(fin)
    tarjeta = Q(metodo_pago=MetodoPago.CONEKTA_TARJETA, estatus_pago=EstatusPago.CAPTURADO, ts_fin__lt=limite) & (
        Q(estatus=EstatusOrden.COMPLETADA, payout_socio_monto__isnull=False) | Q(estatus=EstatusOrden.CANCELADA, monto_capturado__gt=0))
    credito = Q(metodo_pago=MetodoPago.CREDITO_PPD, estatus=EstatusOrden.COMPLETADA, payout_socio_monto__isnull=False,
                credito_pagado_en__isnull=False, credito_pagado_en__lt=limite)
    return Orden.objects.filter(organizacion_socio=org, payout_estatus="pendiente", pago_socio__isnull=True).filter(tarjeta | credito)


def ordenes_elegibles(org: Organizacion, fin: date):
    """Payable trips without a refund or an open dispute. Trips from earlier weeks that were missed (a capture that was
    retried late) are picked up here too."""
    return _base_pagable(org, fin).filter(Q(monto_reembolsado__isnull=True) | Q(monto_reembolsado=0), en_disputa=False)


def ordenes_para_revision(org: Organizacion, fin: date):
    """Payable trips that were refunded (in part or in full) or are in dispute: left out of the payout until someone decides
    what the owner is owed."""
    return _base_pagable(org, fin).filter(Q(monto_reembolsado__gt=0) | Q(en_disputa=True))


def monto_para_socio(orden: Orden) -> Decimal:
    """What this trip adds to the owner's payout. A completed trip uses the split stored at the handshake. A cancelled one
    only the fee that was really captured, split with the same percentages."""
    if orden.estatus == EstatusOrden.CANCELADA:
        return calcular_reparto(orden.monto_capturado).socio
    return orden.payout_socio_monto


def _fijar_reparto_de_cancelada(orden: Orden):
    """Store the split of the captured fee on a cancelled order, so its record shows what was really shared."""
    org = orden.organizacion_socio
    r = calcular_reparto(orden.monto_capturado, None, getattr(org, "payout_operador_tipo", ""), getattr(org, "payout_operador_valor", None))
    orden.payout_socio_monto, orden.payout_towz_monto = r.socio, r.towz
    orden.payout_api_monto, orden.payout_operador_monto = r.api, r.operador
    orden.save(update_fields=["payout_socio_monto", "payout_towz_monto", "payout_api_monto", "payout_operador_monto"])


@dataclass
class ResultadoOrg:
    organizacion: str
    organizacion_id: str
    bruto: Decimal = CERO
    compensacion: Decimal = CERO
    neto: Decimal = CERO
    ordenes: int = 0
    en_revision: int = 0
    resultado: str = ""  # creado | simulado | ya_existia | sin_ordenes | retenido_sin_clabe
    pago_id: str = ""


@dataclass
class Resumen:
    periodo_inicio: date
    periodo_fin: date
    simulacion: bool
    organizaciones: list[ResultadoOrg] = field(default_factory=list)


def levantar_suspension_si_corresponde(org: Organizacion):
    """Cash trips resume once the owner's balance is back under the credit limit.
    A block that an admin set by hand stays on: only an admin lifts it."""
    if org.bloqueo_manual:
        return
    if org.efectivo_suspendido and saldo_efectivo(org) <= limite_efectivo(org):
        org.efectivo_suspendido = False
        org.save(update_fields=["efectivo_suspendido"])
        registrar(None, "sistema", "efectivo_reanudado_por_saldo", organizacion=str(org.pk), saldo=str(saldo_efectivo(org)))


def bloquear_efectivo(org_id, admin, nota: str = "") -> Organizacion:
    """An admin switches cash off for a fleet. Paying the balance never lifts it."""
    with transaction.atomic():
        org = Organizacion.objects.select_for_update().get(pk=org_id)
        org.bloqueo_manual = org.efectivo_suspendido = True
        org.save(update_fields=["bloqueo_manual", "efectivo_suspendido"])
        registrar(admin, "central", "efectivo_bloqueado_manual", organizacion=str(org.pk), nota=(nota or "")[:200])
    return org


def desbloquear_efectivo(org_id, admin, nota: str = "") -> Organizacion:
    """An admin lifts the manual block. Cash resumes only if the balance is also under the credit limit; otherwise the
    ordinary limit block stays and clears when the owner pays."""
    with transaction.atomic():
        org = Organizacion.objects.select_for_update().get(pk=org_id)
        org.bloqueo_manual = False
        org.efectivo_suspendido = saldo_efectivo(org) > limite_efectivo(org)
        org.save(update_fields=["bloqueo_manual", "efectivo_suspendido"])
        registrar(admin, "central", "efectivo_desbloqueado_manual", organizacion=str(org.pk), nota=(nota or "")[:200],
                  sigue_suspendido=org.efectivo_suspendido)
    return org


def dispersar_automatico(pago: PagoSocio) -> bool:
    """Ask Conekta to send the payout by SPEI. UNTESTED against the live service and OFF by default: it needs
    `PAYOUT_SPEI_AUTO=true` and the organization's `payout_dispersion_auto`. Returns True only when Conekta accepted the
    request. The payout then stays `pendiente` with Conekta's order id as its reference until someone confirms the money
    arrived (`marcar_dispersado`), and any failure leaves it `pendiente` for the manual transfer; it never raises."""
    from django.conf import settings

    from apps.payments.conekta import ConektaGateway
    from apps.payments.errors import PagoError, PagosNoDisponibles

    org = pago.organizacion
    if not getattr(settings, "PAYOUT_SPEI_AUTO", False) or not org.payout_dispersion_auto:
        registrar(None, "sistema", "dispersion_automatica_no_disponible", organizacion=str(pago.organizacion_id), pago=str(pago.pk))
        return False
    if pago.estatus != EstatusPagoSocio.PENDIENTE or not pago.clabe_destino or pago.monto_neto <= 0 or pago.conekta_referencia:
        return False  # held, paid, empty, or already sent: never send twice
    try:
        vence = int((timezone.now() + timedelta(days=3)).timestamp())
        orden_id = ConektaGateway().dispersar(f"pago-socio-{pago.pk}", int((pago.monto_neto * 100).to_integral_value()), pago.clabe_destino,
                                              org.razon_social or org.nombre_comercial, vence)
    except (PagoError, PagosNoDisponibles) as e:
        registrar(None, "sistema", "dispersion_automatica_fallo", organizacion=str(pago.organizacion_id), pago=str(pago.pk), motivo=type(e).__name__)
        return False
    except Exception:  # noqa: BLE001 - a payout problem must never break the run that created it
        log.exception("dispersion automatica fallo para %s", pago.pk)
        return False
    pago.conekta_referencia = str(orden_id)[:80]
    pago.save(update_fields=["conekta_referencia"])
    registrar(None, "sistema", "dispersion_automatica_enviada", organizacion=str(pago.organizacion_id), pago=str(pago.pk), referencia=pago.conekta_referencia)
    return True


def liberar_retenidos(organizacion: Organizacion | None = None, admin=None) -> int:
    """Payouts held for lack of a CLABE become `pendiente` as soon as the owner has one. Returns how many were released."""
    qs = PagoSocio.objects.filter(estatus=EstatusPagoSocio.RETENIDO).exclude(organizacion__clabe_interbancaria="").select_related("organizacion")
    if organizacion:
        qs = qs.filter(organizacion=organizacion)
    liberados = 0
    for pago_id in list(qs.values_list("pk", flat=True)):
        with transaction.atomic():
            pago = PagoSocio.objects.select_for_update().select_related("organizacion").get(pk=pago_id)
            clabe = pago.organizacion.clabe_interbancaria
            if pago.estatus != EstatusPagoSocio.RETENIDO or not clabe:
                continue
            pago.estatus, pago.clabe_destino = EstatusPagoSocio.PENDIENTE, clabe
            pago.save(update_fields=["estatus", "clabe_destino"])
            registrar(admin, "central" if admin else "sistema", "pago_socio_liberado", organizacion=str(pago.organizacion_id), neto=str(pago.monto_neto))
            if pago.organizacion.payout_dispersion_auto:
                dispersar_automatico(pago)
            liberados += 1
    return liberados


def generar(fecha: date | None = None, simular: bool = False, organizacion: Organizacion | None = None, admin=None) -> Resumen:
    """Create the payout of every fleet owner for the period that ended before `fecha`'s payout day (today by default)."""
    fecha = fecha or timezone.localdate()
    cfg = ConfiguracionGlobal.actual()
    inicio, fin = periodo_para(fecha, cfg.payout_dia_semana)
    resumen = Resumen(inicio, fin, simular)
    if not simular:
        liberar_retenidos(organizacion, admin)
    orgs = Organizacion.objects.filter(tipo_entidad=TipoEntidad.FLOTILLA, activo=True)
    if organizacion:
        orgs = orgs.filter(pk=organizacion.pk)
    for org in orgs.order_by("nombre_comercial"):
        resumen.organizaciones.append(_generar_org(org, inicio, fin, simular, admin))
    return resumen


def _generar_org(org: Organizacion, inicio: date, fin: date, simular: bool, admin) -> ResultadoOrg:
    r = ResultadoOrg(organizacion=org.nombre_comercial, organizacion_id=str(org.pk))
    with transaction.atomic():
        Organizacion.objects.select_for_update().get(pk=org.pk)  # one run at a time per owner
        r.en_revision = ordenes_para_revision(org, fin).count()
        existente = PagoSocio.objects.filter(organizacion=org, periodo_inicio=inicio, periodo_fin=fin).first()
        if existente:
            r.resultado, r.pago_id = "ya_existia", str(existente.pk)
            r.bruto, r.compensacion, r.neto = existente.monto_bruto, existente.compensacion_efectivo, existente.monto_neto
            return r
        ordenes = list(ordenes_elegibles(org, fin).select_for_update())
        r.ordenes = len(ordenes)
        if not ordenes:
            r.resultado = "sin_ordenes"
            return r
        bruto = q(sum((monto_para_socio(o) for o in ordenes), CERO))
        saldo = saldo_efectivo(org)
        compensacion = min(bruto, max(saldo, CERO))
        neto = q(bruto - compensacion)
        r.bruto, r.compensacion, r.neto = bruto, compensacion, neto
        sin_clabe = neto > 0 and not org.clabe_interbancaria
        if simular:
            r.resultado = "retenido_sin_clabe" if sin_clabe else "simulado"
            return r
        if neto <= 0:
            estatus = EstatusPagoSocio.DISPERSADO
        else:
            estatus = EstatusPagoSocio.RETENIDO if sin_clabe else EstatusPagoSocio.PENDIENTE
        pago = PagoSocio.objects.create(
            organizacion=org, periodo_inicio=inicio, periodo_fin=fin, monto_bruto=bruto, compensacion_efectivo=compensacion,
            monto_neto=neto, clabe_destino=org.clabe_interbancaria if neto > 0 and not sin_clabe else "",
            estatus=estatus, conekta_referencia="compensado_con_efectivo" if neto <= 0 else "",
        )
        if compensacion > 0:
            MovimientoCuentaCorriente.objects.create(
                organizacion=org, pago=pago, tipo=TipoMovimiento.COMPENSACION_PAYOUT, monto=-compensacion,
                nota=f"Pago semanal {inicio} a {fin}",
            )
            levantar_suspension_si_corresponde(org)
        for o in ordenes:
            if o.estatus == EstatusOrden.CANCELADA:
                _fijar_reparto_de_cancelada(o)
        Orden.objects.filter(pk__in=[o.pk for o in ordenes]).update(
            pago_socio=pago, payout_estatus="programado" if neto > 0 else "dispersado",
        )
        registrar(admin, "central" if admin else "sistema", "pago_socio_generado", organizacion=str(org.pk),
                  periodo=f"{inicio}..{fin}", bruto=str(bruto), compensacion=str(compensacion), neto=str(neto), ordenes=len(ordenes))
        r.resultado, r.pago_id = "retenido_sin_clabe" if sin_clabe else "creado", str(pago.pk)
        if sin_clabe:
            registrar(admin, "central" if admin else "sistema", "pago_socio_retenido_sin_clabe", organizacion=str(org.pk), neto=str(neto))
        elif neto > 0 and org.payout_dispersion_auto:
            transaction.on_commit(lambda: dispersar_automatico(pago))
    return r


def _avisar_socio(pago: PagoSocio, evento: str):
    """Push to the owner's people once the change is committed. A push problem never undoes a payout."""
    from apps.notifications.servicio import al_confirmar

    duenos = list(Usuario.objects.filter(organizacion_id=pago.organizacion_id, rol=RolUsuario.SOCIO_FLOTILLA, activo=True))
    al_confirmar(evento, duenos)


def marcar_dispersado(pago_id, admin, referencia: str) -> PagoSocio:
    """Someone made the SPEI transfer; record its reference. Allowed from pending or failed."""
    referencia = (referencia or "").strip()
    if not referencia:
        raise ReglaDeNegocio("referencia_requerida", 400)
    with transaction.atomic():
        pago = PagoSocio.objects.select_for_update().get(pk=pago_id)
        if pago.estatus == EstatusPagoSocio.DISPERSADO:
            raise ReglaDeNegocio("pago_ya_dispersado", 409)
        if pago.estatus == EstatusPagoSocio.RETENIDO:
            raise ReglaDeNegocio("pago_retenido_sin_clabe", 409)
        pago.estatus, pago.conekta_referencia = EstatusPagoSocio.DISPERSADO, referencia[:80]
        pago.save(update_fields=["estatus", "conekta_referencia"])
        pago.ordenes.update(payout_estatus="dispersado")
        registrar(admin, "central", "pago_socio_dispersado", organizacion=str(pago.organizacion_id), neto=str(pago.monto_neto), referencia=referencia[:80])
        _avisar_socio(pago, "pago_dispersado")
    return pago


def marcar_fallido(pago_id, admin, motivo: str) -> PagoSocio:
    """The transfer did not go through. The orders stay programmed so the money is not lost track of."""
    with transaction.atomic():
        pago = PagoSocio.objects.select_for_update().get(pk=pago_id)
        if pago.estatus == EstatusPagoSocio.DISPERSADO:
            raise ReglaDeNegocio("pago_ya_dispersado", 409)
        if pago.estatus == EstatusPagoSocio.RETENIDO:
            raise ReglaDeNegocio("pago_retenido_sin_clabe", 409)
        pago.estatus = EstatusPagoSocio.FALLIDO
        pago.save(update_fields=["estatus"])
        registrar(admin, "central", "pago_socio_fallido", organizacion=str(pago.organizacion_id), neto=str(pago.monto_neto), motivo=(motivo or "")[:200])
        _avisar_socio(pago, "pago_fallido")
    return pago


def liquidar(organizacion_id, monto: Decimal, admin, nota: str = "") -> MovimientoCuentaCorriente:
    """The owner paid TOWZ part or all of the cash balance it owes (outside the system); record it."""
    monto = q(Decimal(monto))
    if monto <= 0:
        raise ReglaDeNegocio("monto_invalido", 400)
    with transaction.atomic():
        org = Organizacion.objects.select_for_update().get(pk=organizacion_id)
        saldo = saldo_efectivo(org)
        if monto > saldo:
            raise ReglaDeNegocio("monto_mayor_al_saldo", 409)
        mov = MovimientoCuentaCorriente.objects.create(
            organizacion=org, tipo=TipoMovimiento.LIQUIDACION, monto=-monto, nota=(nota or "Liquidación de saldo")[:250],
        )
        registrar(admin, "central", "saldo_efectivo_liquidado", organizacion=str(org.pk), monto=str(monto), saldo_restante=str(saldo - monto))
        levantar_suspension_si_corresponde(org)
    return mov
