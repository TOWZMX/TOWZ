"""Price, surcharges, money split and cancellation charges (business rules sections 1, 2 and 5).

Pure functions over plain values, so they are easy to test. Every rate comes from the editable tables
(ConfiguracionGlobal, VentanaRecargo, DiaFestivo, UnidadTarifa); nothing is hardcoded here.

Order of operations (manager Q1 and Q4):
    base        = max(banderazo + km * por_km, cargo_minimo)
    extra_pct   = sum of every active surcharge (peak windows, night window, weekend, holiday)
    precio      = base * (1 + extra_pct / 100)
    cash        = precio * recargo_efectivo_pct / 100          (only when paying cash, added on top)
    total_final = precio + cash
    split       = 75 / 23 / 2 over total_final, API reserve takes the rounding remainder
"""
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from django.utils import timezone

CENT = Decimal("0.01")
CIEN = Decimal(100)


def q(x) -> Decimal:
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Ventana:
    tipo: str
    desde: time
    hasta: time
    pct_maximo: Decimal


def _minutos(t: time) -> int:
    return t.hour * 60 + t.minute


def pct_ventana(v: Ventana, momento: datetime) -> Decimal:
    """Smooth curve over the window: +1% at the start, the maximum at the midpoint, back to 0 at the end.

    Linear ramps on both sides. Windows may cross midnight (e.g. 22:00 to 06:00).
    Returns 0 outside the window.
    """
    ini, fin = _minutos(v.desde), _minutos(v.hasta)
    ahora = momento.hour * 60 + momento.minute + momento.second / 60
    duracion = (fin - ini) % 1440 or 1440
    transcurrido = (ahora - ini) % 1440
    if transcurrido >= duracion:
        return Decimal(0)
    frac = Decimal(str(transcurrido / duracion))
    pico = v.pct_maximo
    if frac <= Decimal("0.5"):
        pct = Decimal(1) + (pico - 1) * (frac / Decimal("0.5"))
    else:
        pct = pico * (Decimal(1) - frac) / Decimal("0.5")
    return max(pct, Decimal(0))


def es_fin_de_semana(momento: datetime, inicio: time, fin: time) -> bool:
    """From Friday at `inicio` until Monday at `fin`."""
    dia, hora = momento.weekday(), momento.time()
    if dia == 4:
        return hora >= inicio
    if dia in (5, 6):
        return True
    if dia == 0:
        return hora < fin
    return False


@dataclass
class Reglas:
    """Snapshot of every setting the calculation reads."""

    split_socio_pct: Decimal
    split_towz_pct: Decimal
    split_api_pct: Decimal
    recargo_efectivo_pct: Decimal
    fin_semana_activo: bool
    fin_semana_pct: Decimal
    fin_semana_inicio: time
    fin_semana_fin: time
    festivo_activo: bool
    festivo_pct: Decimal
    ventanas: list = field(default_factory=list)
    festivos: set = field(default_factory=set)

    @classmethod
    def desde_db(cls) -> "Reglas":
        from apps.catalogs.models import ConfiguracionGlobal, DiaFestivo, VentanaRecargo

        c = ConfiguracionGlobal.actual()
        return cls(
            split_socio_pct=c.split_socio_pct, split_towz_pct=c.split_towz_pct, split_api_pct=c.split_api_pct,
            recargo_efectivo_pct=c.recargo_efectivo_pct,
            fin_semana_activo=c.fin_semana_activo, fin_semana_pct=c.fin_semana_pct,
            fin_semana_inicio=_como_time(c.fin_semana_inicio), fin_semana_fin=_como_time(c.fin_semana_fin),
            festivo_activo=c.festivo_activo, festivo_pct=c.festivo_pct,
            ventanas=[Ventana(v.tipo, v.desde, v.hasta, v.pct_maximo) for v in VentanaRecargo.objects.filter(activo=True)],
            festivos=set(DiaFestivo.objects.filter(activo=True).values_list("fecha", flat=True)),
        )


def _como_time(v) -> time:
    return v if isinstance(v, time) else time.fromisoformat(v)


@dataclass
class Precio:
    subtotal_base: Decimal
    porcentaje_extra: Decimal
    precio_sin_efectivo: Decimal
    sobrecargo_efectivo: Decimal
    total_final: Decimal
    desglose: dict


def calcular_precio(tarifa, km, momento: Optional[datetime] = None, efectivo: bool = False, reglas: Optional[Reglas] = None) -> Precio:
    """`tarifa` is a UnidadTarifa (or anything with banderazo, por_km, cargo_minimo)."""
    reglas = reglas or Reglas.desde_db()
    momento = timezone.localtime(momento or timezone.now())
    km = Decimal(str(km))
    if km < 0:
        raise ValueError("Los kilómetros no pueden ser negativos.")

    base = q(max(tarifa.banderazo + km * tarifa.por_km, tarifa.cargo_minimo))

    partes = []
    for v in reglas.ventanas:
        pct = pct_ventana(v, momento)
        if pct > 0:
            partes.append((v.tipo, pct))
    if reglas.fin_semana_activo and es_fin_de_semana(momento, reglas.fin_semana_inicio, reglas.fin_semana_fin):
        partes.append(("fin_de_semana", reglas.fin_semana_pct))
    if reglas.festivo_activo and momento.date() in reglas.festivos:
        partes.append(("festivo", reglas.festivo_pct))

    extra = sum((p for _, p in partes), Decimal(0))
    precio = q(base * (1 + extra / CIEN))
    cash = q(precio * reglas.recargo_efectivo_pct / CIEN) if efectivo else Decimal("0.00")
    return Precio(
        subtotal_base=base,
        porcentaje_extra=extra.quantize(CENT, rounding=ROUND_HALF_UP),
        precio_sin_efectivo=precio,
        sobrecargo_efectivo=cash,
        total_final=precio + cash,
        desglose={
            "km": str(km),
            "recargos": [{"concepto": n, "pct": str(p.quantize(CENT, rounding=ROUND_HALF_UP))} for n, p in partes],
            "recargo_efectivo_pct": str(reglas.recargo_efectivo_pct) if efectivo else "0",
        },
    )


@dataclass
class Reparto:
    socio: Decimal
    towz: Decimal
    api: Decimal
    operador: Decimal  # taken out of the owner's share, never from TOWZ or the API reserve


def calcular_reparto(total: Decimal, reglas: Optional[Reglas] = None, payout_tipo: str = "", payout_valor=None) -> Reparto:
    reglas = reglas or Reglas.desde_db()
    if reglas.split_socio_pct + reglas.split_towz_pct + reglas.split_api_pct != 100:
        raise ValueError("El reparto debe sumar 100%.")
    total = q(total)
    socio = q(total * reglas.split_socio_pct / CIEN)
    towz = q(total * reglas.split_towz_pct / CIEN)
    api = total - socio - towz  # remainder, so cents are never lost
    operador = Decimal("0.00")
    if payout_tipo == "porcentaje" and payout_valor is not None:
        operador = q(socio * Decimal(payout_valor) / CIEN)
    elif payout_tipo == "cuota_fija" and payout_valor is not None:
        operador = min(q(payout_valor), socio)
    # "manual_efectivo": the owner settles with the operator by hand, so nothing is computed.
    return Reparto(socio=socio, towz=towz, api=api, operador=min(operador, socio))


ANTES_DE_RECOGER = {"asignada", "en_origen", "maniobra"}
DESPUES_DE_RECOGER = {"en_traslado", "descenso"}


@dataclass
class Cancelacion:
    regla: str
    cargo: Decimal


def calcular_cancelacion(estatus: str, tarifa, km_recorridos_a_origen=0, total_final: Optional[Decimal] = None) -> Cancelacion:
    """buscando: free. Before pickup: cancellation fee + per-km rate x km already driven to the origin.
    After pickup: full charge with partial delivery."""
    if estatus == "buscando":
        return Cancelacion("", Decimal("0.00"))
    if estatus in ANTES_DE_RECOGER:
        cargo = q(tarifa.cancelacion + tarifa.por_km * Decimal(str(km_recorridos_a_origen)))
        return Cancelacion("cargo_cancelacion_mas_recorrido", cargo)
    if estatus in DESPUES_DE_RECOGER:
        if total_final is None:
            raise ValueError("Se necesita el total de la orden para el cobro completo.")
        return Cancelacion("cobro_completo_entrega_parcial", q(total_final))
    raise ValueError(f"No se puede cancelar una orden en estatus {estatus}.")


def aplicar_precio_a_orden(orden, km, momento=None, reglas=None, guardar=True) -> Precio:
    """Fill the price fields of an Orden. The split is applied later, at the handshake, once the owner is known."""
    efectivo = orden.metodo_pago == "efectivo"
    p = calcular_precio(orden.tipo_unidad, km, momento, efectivo, reglas)
    orden.distancia_estimada_km = Decimal(str(km))
    orden.subtotal_base = p.subtotal_base
    orden.porcentaje_extra_aplicado = p.porcentaje_extra
    orden.sobrecargo_efectivo_monto = p.sobrecargo_efectivo
    orden.total_final = p.total_final
    orden.desglose_precio = p.desglose
    if guardar:
        orden.save(update_fields=[
            "distancia_estimada_km", "subtotal_base", "porcentaje_extra_aplicado",
            "sobrecargo_efectivo_monto", "total_final", "desglose_precio",
        ])
    return p


def aplicar_reparto_a_orden(orden, reglas=None, guardar=True) -> Reparto:
    """Snapshot the split on the order. Call at the handshake, when organizacion_socio is known."""
    org = orden.organizacion_socio
    r = calcular_reparto(orden.total_final, reglas, getattr(org, "payout_operador_tipo", ""), getattr(org, "payout_operador_valor", None))
    orden.payout_socio_monto, orden.payout_towz_monto = r.socio, r.towz
    orden.payout_api_monto, orden.payout_operador_monto = r.api, r.operador
    orden.payout_estatus = "pendiente"
    if guardar:
        orden.save(update_fields=["payout_socio_monto", "payout_towz_monto", "payout_api_monto", "payout_operador_monto", "payout_estatus"])
    return r
