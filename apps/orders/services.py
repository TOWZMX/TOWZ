"""Order lifecycle: dispatch rings, the handshake, status changes, completion, cancellation.

Every function takes the actor explicitly and raises ReglaDeNegocio with a stable `codigo`; views turn that into a 4xx.
All settings come from ConfiguracionGlobal.
"""
import logging
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Organizacion, RolUsuario
from apps.audit.service import registrar
from apps.billing.models import MovimientoCuentaCorriente, TipoMovimiento
from apps.catalogs.models import ConfiguracionGlobal
from apps.fleet import documentos
from apps.fleet.models import ConfiguracionDocumentos, EstatusUnidad, UbicacionPing, UnidadFlotilla

from apps.payments import service as pagos

from .geo import haversine_km
from .models import (
    CanalOrigen, EstatusOrden, EstatusPago, ManiobraEvidencia, MetodoPago, Orden, OrdenEstatusHistorial, siguiente_folio,
)
from .pricing import aplicar_reparto_a_orden, calcular_cancelacion, q


log = logging.getLogger(__name__)


class ReglaDeNegocio(Exception):
    def __init__(self, codigo: str, http: int = 400):
        super().__init__(codigo)
        self.codigo, self.http = codigo, http


# ---- history ---------------------------------------------------------------------------------

def _avisar(evento, usuarios, orden=None, estatus=None):
    """Push after the transaction commits; a push problem never touches the order flow."""
    try:
        from apps.notifications.servicio import al_confirmar
        al_confirmar(evento, [u for u in usuarios if u is not None], orden=orden, estatus=estatus)
    except Exception:  # noqa: BLE001
        pass


def registrar_estatus(orden, usuario=None, lat=None, lng=None):
    OrdenEstatusHistorial.objects.create(orden=orden, estatus=orden.estatus, usuario=usuario, lat=lat, lng=lng)


# ---- dispatch --------------------------------------------------------------------------------

ACTIVAS = [EstatusOrden.BUSCANDO, EstatusOrden.ASIGNADA, EstatusOrden.EN_ORIGEN, EstatusOrden.MANIOBRA, EstatusOrden.EN_TRASLADO, EstatusOrden.DESCENSO]


def segundos_buscando(orden, ahora=None) -> float:
    return ((ahora or timezone.now()) - orden.ts_solicitud).total_seconds()


def radio_actual_km(orden, cfg=None, ahora=None) -> Decimal:
    """Expanding rings: step i is active during [i*s, (i+1)*s) seconds; the last ring stays active."""
    cfg = cfg or ConfiguracionGlobal.actual()
    anillos = cfg.anillos_km or [12]
    paso = max(int(segundos_buscando(orden, ahora) // max(cfg.segundos_por_anillo, 1)), 0)
    return Decimal(str(anillos[min(paso, len(anillos) - 1)]))


def busqueda_agotada(orden, cfg=None, ahora=None) -> bool:
    cfg = cfg or ConfiguracionGlobal.actual()
    return segundos_buscando(orden, ahora) > cfg.busqueda_extendida_min * 60


def alerta_central(orden, cfg=None, ahora=None) -> bool:
    cfg = cfg or ConfiguracionGlobal.actual()
    return orden.estatus == EstatusOrden.BUSCANDO and segundos_buscando(orden, ahora) >= cfg.alerta_central_min * 60


def visible_para_despacho(orden) -> bool:
    """Card orders are dispatched only once the card is pre-authorized (Conekta integration pending)."""
    if orden.metodo_pago in (MetodoPago.EFECTIVO, MetodoPago.CREDITO_PPD):
        return True
    return orden.estatus_pago == EstatusPago.PREAUTORIZADO


def distancia_a_origen(unidad, orden):
    if None in (unidad.lat, unidad.lng, orden.origen_lat, orden.origen_lng):
        return None
    return haversine_km(unidad.lat, unidad.lng, orden.origen_lat, orden.origen_lng)


def _distancia_si_alcanza(orden, unidad, radio, cfg):
    """Distance in km if this unit is inside the ring and may take this order (right type, cash allowed), else None."""
    if unidad.tipo_unidad_id != orden.tipo_unidad_id:
        return None
    if orden.metodo_pago == MetodoPago.EFECTIVO and (unidad.organizacion.efectivo_suspendido or not cfg.efectivo_activo):
        return None
    d = distancia_a_origen(unidad, orden)
    return d if d is not None and d <= radio else None


def operadores_alcanzados(orden, cfg=None, ahora=None):
    """The operators the order's current ring reaches right now, by the same rules as `ofertas_para`: available unit of the
    right type inside the ring, validated and active, not excluded from this order, and no expired document."""
    cfg = cfg or ConfiguracionGlobal.actual()
    if orden.estatus != EstatusOrden.BUSCANDO or not visible_para_despacho(orden):
        return []
    radio = radio_actual_km(orden, cfg, ahora)
    cfg_docs = ConfiguracionDocumentos.actual()
    unidades = UnidadFlotilla.objects.filter(
        activo=True, estatus_operativo=EstatusUnidad.DISPONIBLE, tipo_unidad_id=orden.tipo_unidad_id, operador_actual__isnull=False,
    ).select_related("operador_actual", "organizacion")
    alcanzados = {}
    for u in unidades:
        op = u.operador_actual
        if op.pk in alcanzados or not op.activo or op.pendiente_validacion or str(op.pk) in orden.operadores_excluidos:
            continue
        if _distancia_si_alcanza(orden, u, radio, cfg) is None or documentos.bloqueantes(op, u, cfg=cfg_docs):
            continue
        alcanzados[op.pk] = op
    return list(alcanzados.values())


def avisar_oferta(orden_id, ahora=None) -> int:
    """Push 'oferta_nueva' to the operators the order's ring reaches who were not told yet. As the ring widens, only the newly
    reached operators are told. Safe to call as often as you like, and it never raises: the order flow does not depend on it."""
    try:
        orden = Orden.objects.filter(pk=orden_id).first()
        if orden is None:
            return 0
        operadores = operadores_alcanzados(orden, ahora=ahora)
        if not operadores:
            return 0
        from apps.notifications.servicio import avisar_una_vez
        return avisar_una_vez("oferta_nueva", operadores, orden)
    except Exception:  # noqa: BLE001
        log.exception("push: fallo al avisar la oferta de %s", orden_id)
        return 0


def avisar_ofertas_al_confirmar(orden):
    """Announce a new order to the operators near it once the transaction commits, off the request's thread."""
    try:
        from apps.notifications.servicio import en_segundo_plano
        pk = orden.pk
        transaction.on_commit(lambda: en_segundo_plano(avisar_oferta, pk))
    except Exception:  # noqa: BLE001
        log.exception("push: no se pudo programar el aviso de la oferta")


def avisar_ofertas_pendientes(ahora=None) -> int:
    """For every order still searching: tell the operators its ring has reached since the last pass. This is what widens
    the audience as the rings grow, and it also catches orders whose card hold was confirmed by the webhook. Run by
    `manage.py avisar_ofertas`. Returns how many operators were told."""
    total = 0
    for pk in list(Orden.objects.filter(estatus=EstatusOrden.BUSCANDO).values_list("pk", flat=True)):
        total += avisar_oferta(pk, ahora)
    return total


def ofertas_para(usuario, ahora=None):
    """Searching orders whose current ring reaches one of the operator's available units, nearest first."""
    cfg = ConfiguracionGlobal.actual()
    unidades = list(UnidadFlotilla.objects.filter(operador_actual=usuario, activo=True, estatus_operativo=EstatusUnidad.DISPONIBLE))
    # An expired license or unit document takes the unit out of the rings, even if it was already available.
    unidades = [u for u in unidades if not documentos.bloqueantes(usuario, u)]
    if not unidades or usuario.pendiente_validacion or not usuario.activo:
        return []
    res = []
    buscando = Orden.objects.filter(estatus=EstatusOrden.BUSCANDO).select_related("tipo_unidad")
    for o in buscando:
        if str(usuario.pk) in o.operadores_excluidos or not visible_para_despacho(o):
            continue
        radio = radio_actual_km(o, cfg, ahora)
        for u in unidades:
            d = _distancia_si_alcanza(o, u, radio, cfg)
            if d is not None:
                res.append((d, o, u))
                break
    res.sort(key=lambda t: t[0])
    return res


# ---- handshake -------------------------------------------------------------------------------

def tipo_de_folio(orden) -> str:
    if orden.canal_origen == CanalOrigen.CENTRAL_CABINA:
        return "central"
    org = orden.organizacion_cliente
    if orden.canal_origen == CanalOrigen.PORTAL_GOBIERNO or (org and org.tipo_entidad in ("gobierno", "autoridad")):
        return "gobierno"
    return "particular"


def _asignar(orden, unidad, actor, forzada: bool):
    cfg = ConfiguracionGlobal.actual()
    if unidad.estatus_operativo != EstatusUnidad.DISPONIBLE or not unidad.activo:
        raise ReglaDeNegocio("unidad_no_disponible", 409)
    if unidad.tipo_unidad_id != orden.tipo_unidad_id:
        raise ReglaDeNegocio("tipo_de_unidad_incorrecto")
    if orden.metodo_pago == MetodoPago.EFECTIVO and (unidad.organizacion.efectivo_suspendido or not cfg.efectivo_activo):
        raise ReglaDeNegocio("efectivo_suspendido", 403)
    if not forzada:
        d = distancia_a_origen(unidad, orden)
        if d is None or d > radio_actual_km(orden, cfg):
            raise ReglaDeNegocio("fuera_de_rango", 409)
    operador = unidad.operador_actual
    if operador is None:
        raise ReglaDeNegocio("unidad_sin_operador")
    if not forzada and documentos.bloqueantes(operador, unidad):
        raise ReglaDeNegocio("documentos_vencidos", 403)
    if str(operador.pk) in orden.operadores_excluidos and not forzada:
        raise ReglaDeNegocio("operador_excluido", 403)
    if orden.folio_global is None:  # a re-broadcast order keeps the folio it already has
        orden.folio_global = siguiente_folio(tipo_de_folio(orden))
    orden.operador, orden.unidad, orden.organizacion_socio = operador, unidad, unidad.organizacion
    orden.estatus = EstatusOrden.ASIGNADA
    orden.ts_aceptacion = timezone.now()
    orden.save()
    aplicar_reparto_a_orden(orden)
    unidad.estatus_operativo = EstatusUnidad.EN_RUTA_ORIGEN
    unidad.save(update_fields=["estatus_operativo"])
    registrar_estatus(orden, actor)


def aceptar(orden_id, usuario, unidad_id, ahora=None) -> Orden:
    """The handshake. The first operator to accept wins: the order row is locked, so a second accept sees it taken."""
    with transaction.atomic():
        orden = Orden.objects.select_for_update().get(pk=orden_id)
        if orden.estatus != EstatusOrden.BUSCANDO:
            raise ReglaDeNegocio("orden_ya_tomada", 409)
        if not visible_para_despacho(orden):
            raise ReglaDeNegocio("orden_no_disponible", 409)
        unidad = UnidadFlotilla.objects.select_for_update(of=("self",)).select_related("organizacion", "operador_actual").get(pk=unidad_id)
        if unidad.operador_actual_id != usuario.pk:
            raise ReglaDeNegocio("unidad_no_es_tuya", 403)
        if usuario.pendiente_validacion or not usuario.activo:
            raise ReglaDeNegocio("operador_no_validado", 403)
        _asignar(orden, unidad, usuario, forzada=False)
        _avisar("orden_aceptada", [orden.cliente], orden)
    return orden


def asignar_manual(orden_id, admin, unidad_id) -> Orden:
    """Central's Direct / Manual Assignment: skips the distance ring."""
    with transaction.atomic():
        orden = Orden.objects.select_for_update().get(pk=orden_id)
        if orden.estatus != EstatusOrden.BUSCANDO:
            raise ReglaDeNegocio("orden_ya_tomada", 409)
        unidad = UnidadFlotilla.objects.select_for_update(of=("self",)).select_related("organizacion", "operador_actual").get(pk=unidad_id)
        _asignar(orden, unidad, admin, forzada=True)
    registrar(admin, "central", "orden_asignada_manual", folio=orden.folio_global, unidad=str(unidad_id))
    return orden


def soltar(orden_id, usuario) -> Orden:
    """The assigned operator gives the order back before pickup. It returns to the search at once, skipping them."""
    with transaction.atomic():
        orden = Orden.objects.select_for_update().get(pk=orden_id)
        if orden.operador_id != usuario.pk:
            raise ReglaDeNegocio("no_es_tu_orden", 403)
        if orden.estatus not in (EstatusOrden.ASIGNADA, EstatusOrden.EN_ORIGEN):
            raise ReglaDeNegocio("ya_no_se_puede_soltar", 409)
        unidad = orden.unidad
        orden.operadores_excluidos = [*orden.operadores_excluidos, str(usuario.pk)]
        orden.operador = orden.unidad = orden.organizacion_socio = None
        orden.estatus, orden.ts_aceptacion = EstatusOrden.BUSCANDO, None
        orden.ts_solicitud = timezone.now()  # the rings start again from the smallest
        for campo in ("payout_socio_monto", "payout_towz_monto", "payout_api_monto", "payout_operador_monto"):
            setattr(orden, campo, None)
        orden.payout_estatus = ""
        orden.save()
        unidad.estatus_operativo = EstatusUnidad.DISPONIBLE
        unidad.save(update_fields=["estatus_operativo"])
        registrar_estatus(orden, usuario)
    return orden


# ---- progress --------------------------------------------------------------------------------

SIGUIENTE = {
    EstatusOrden.ASIGNADA: EstatusOrden.EN_ORIGEN,
    EstatusOrden.EN_ORIGEN: EstatusOrden.MANIOBRA,
    EstatusOrden.MANIOBRA: EstatusOrden.EN_TRASLADO,
    EstatusOrden.EN_TRASLADO: EstatusOrden.DESCENSO,
    EstatusOrden.DESCENSO: EstatusOrden.COMPLETADA,
}
ESTATUS_UNIDAD = {
    EstatusOrden.EN_ORIGEN: EstatusUnidad.EN_RUTA_ORIGEN,
    EstatusOrden.MANIOBRA: EstatusUnidad.EN_MANIOBRA,
    EstatusOrden.EN_TRASLADO: EstatusUnidad.EN_RUTA_DESTINO,
    EstatusOrden.DESCENSO: EstatusUnidad.EN_MANIOBRA,
}


def avanzar(orden_id, usuario, nuevo: str, lat=None, lng=None) -> Orden:
    with transaction.atomic():
        orden = Orden.objects.select_for_update(of=("self",)).select_related("unidad", "organizacion_socio").get(pk=orden_id)
        if orden.operador_id != usuario.pk:
            raise ReglaDeNegocio("no_es_tu_orden", 403)
        if SIGUIENTE.get(orden.estatus) != nuevo:
            raise ReglaDeNegocio("transicion_invalida", 409)
        ahora = timezone.now()
        if nuevo == EstatusOrden.MANIOBRA:
            orden.ts_inicio_maniobra = ahora
        if nuevo == EstatusOrden.DESCENSO and lat is not None:
            orden.punto_entrega_lat, orden.punto_entrega_lng = lat, lng
        if nuevo == EstatusOrden.COMPLETADA:
            if not ManiobraEvidencia.objects.filter(orden=orden).exists():
                raise ReglaDeNegocio("falta_evidencia", 409)
            _completar(orden, ahora)
        orden.estatus = nuevo
        orden.save()
        if nuevo == EstatusOrden.COMPLETADA:
            pagos.programar(orden, "capturar", orden.total_final)  # card: capture the held amount after commit
        if nuevo in ESTATUS_UNIDAD:
            orden.unidad.estatus_operativo = ESTATUS_UNIDAD[nuevo]
            orden.unidad.save(update_fields=["estatus_operativo"])
        registrar_estatus(orden, usuario, lat, lng)
        _avisar("estatus_orden", [orden.cliente], orden, estatus=nuevo)
    return orden


def _completar(orden, ahora):
    orden.ts_fin = ahora
    orden.unidad.estatus_operativo = EstatusUnidad.DISPONIBLE
    orden.unidad.save(update_fields=["estatus_operativo"])
    if orden.metodo_pago == MetodoPago.EFECTIVO:
        registrar_cobro_efectivo(orden)


# ---- cash account ----------------------------------------------------------------------------

def saldo_efectivo(organizacion) -> Decimal:
    """Positive = the owner owes TOWZ."""
    from django.db.models import Sum

    return organizacion.movimientos.aggregate(t=Sum("monto"))["t"] or Decimal("0.00")


def limite_efectivo(organizacion) -> Decimal:
    return organizacion.limite_credito_efectivo if organizacion.limite_credito_efectivo is not None else ConfiguracionGlobal.actual().limite_credito_efectivo


def registrar_cobro_efectivo(orden):
    """The owner holds the cash. Owes TOWZ its commission plus the API reserve (everything except the owner's share).
    If the balance passes the credit limit, cash trips are suspended for that fleet."""
    org = orden.organizacion_socio
    deuda = q(orden.payout_towz_monto + orden.payout_api_monto)
    MovimientoCuentaCorriente.objects.create(
        organizacion=org, orden=orden, tipo=TipoMovimiento.COBRO_EFECTIVO, monto=deuda, nota=orden.folio_global or "",
    )
    revisar_limite_efectivo(org)


def revisar_limite_efectivo(org):
    saldo = saldo_efectivo(org)
    if saldo > limite_efectivo(org) and not org.efectivo_suspendido:
        org.efectivo_suspendido = True
        org.save(update_fields=["efectivo_suspendido"])
        registrar(None, "sistema", "efectivo_suspendido_por_limite", organizacion=str(org.pk), saldo=str(saldo))
        _avisar("efectivo_suspendido", list(org.usuarios.filter(rol=RolUsuario.SOCIO_FLOTILLA, activo=True)))


# ---- cancellation ----------------------------------------------------------------------------

def km_recorridos_a_origen(orden) -> Decimal:
    """Distance the unit actually drove since accepting, summed from its GPS pings for this order."""
    pings = list(orden.pings.order_by("ts_dispositivo").values_list("lat", "lng"))
    total = Decimal(0)
    for (a, b), (c, d) in zip(pings, pings[1:]):
        total += haversine_km(a, b, c, d)
    return total


def cancelar(orden_id, usuario, motivo=None, razon="") -> Orden:
    with transaction.atomic():
        orden = Orden.objects.select_for_update(of=("self",)).select_related("unidad", "tipo_unidad").get(pk=orden_id)
        es_cliente = orden.cliente_id == usuario.pk
        es_admin = usuario.rol in (RolUsuario.ADMIN, RolUsuario.SUPERUSUARIO)
        es_operador = orden.operador_id == usuario.pk
        if not (es_cliente or es_admin or es_operador):
            raise ReglaDeNegocio("sin_permiso", 403)
        if orden.estatus not in ACTIVAS:
            raise ReglaDeNegocio("orden_no_cancelable", 409)
        # Once loaded, the client cannot cancel from the app: the operator or Central records the partial delivery.
        if es_cliente and not (es_admin or es_operador) and orden.estatus in (EstatusOrden.EN_TRASLADO, EstatusOrden.DESCENSO):
            raise ReglaDeNegocio("ya_cargado_solo_operador_o_central", 403)
        if es_operador and not es_admin and orden.estatus in (EstatusOrden.ASIGNADA, EstatusOrden.EN_ORIGEN):
            raise ReglaDeNegocio("usa_soltar_antes_de_recoger", 400)
        c = calcular_cancelacion(orden.estatus, orden.tipo_unidad, km_recorridos_a_origen(orden), orden.total_final)
        orden.cancelacion_regla, orden.cancelacion_cargo = c.regla, c.cargo
        orden.cancelacion_motivo, orden.cancelacion_razon, orden.cancelado_por = motivo, razon, usuario
        orden.estatus, orden.ts_fin = EstatusOrden.CANCELADA, timezone.now()
        orden.save()
        if orden.unidad:
            orden.unidad.estatus_operativo = EstatusUnidad.DISPONIBLE
            orden.unidad.save(update_fields=["estatus_operativo"])
        registrar_estatus(orden, usuario)
        # Card: free cancellation releases the hold; otherwise capture the charge (never more than the total).
        pagos.programar(orden, "capturar", min(c.cargo, orden.total_final)) if c.cargo > 0 else pagos.programar(orden, "liberar")
        if es_admin and not es_cliente:
            registrar(usuario, "central", "orden_cancelada_por_central", folio=orden.folio_global or "", cargo=str(c.cargo))
        if es_cliente:
            _avisar("orden_cancelada_cliente", [orden.operador], orden)
        else:
            _avisar("orden_cancelada_operador", [orden.cliente], orden)
    return orden
