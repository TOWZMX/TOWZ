from datetime import datetime
from decimal import Decimal as D
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase, TestCase

from apps.catalogs.models import ConfiguracionGlobal, UnidadTarifa
from apps.orders import pricing as p
from apps.orders.models import Orden
from apps.accounts.models import Organizacion, Usuario

MTY = ZoneInfo("America/Monterrey")


def dt(y, m, d, h=0, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=MTY)


def reglas(**kw):
    base = dict(
        split_socio_pct=D(75), split_towz_pct=D(23), split_api_pct=D(2), recargo_efectivo_pct=D(10),
        fin_semana_activo=True, fin_semana_pct=D(10), fin_semana_inicio=p._como_time("17:00"), fin_semana_fin=p._como_time("05:00"),
        festivo_activo=True, festivo_pct=D(25), ventanas=[], festivos=set(),
    )
    base.update(kw)
    return p.Reglas(**base)


class T:  # tariff stand-in
    def __init__(self, banderazo, por_km, cargo_minimo=0, cancelacion=0):
        self.banderazo, self.por_km, self.cargo_minimo, self.cancelacion = D(banderazo), D(por_km), D(cargo_minimo), D(cancelacion)


A = T(450, 38, 900, 400)
# Tuesday 2026-12-08, midday: no surcharge applies.
MARTES = dt(2026, 12, 8, 12)


class BaseTests(SimpleTestCase):
    def test_base_is_flag_plus_km(self):
        r = p.calcular_precio(T(450, 38), 30, MARTES, reglas=reglas())
        self.assertEqual(r.subtotal_base, D("1590.00"))
        self.assertEqual(r.total_final, D("1590.00"))
        self.assertEqual(r.porcentaje_extra, D("0.00"))

    def test_no_markup_of_1_30(self):
        r = p.calcular_precio(T(450, 38), 10, MARTES, reglas=reglas())
        self.assertEqual(r.total_final, D("830.00"))

    def test_minimum_charge(self):
        r = p.calcular_precio(A, 1, MARTES, reglas=reglas())
        self.assertEqual(r.subtotal_base, D("900.00"))

    def test_negative_km_rejected(self):
        with self.assertRaises(ValueError):
            p.calcular_precio(A, -1, MARTES, reglas=reglas())


class SurchargeTests(SimpleTestCase):
    pico = p.Ventana("pico", p._como_time("17:00"), p._como_time("20:00"), D(20))
    noche = p.Ventana("nocturno", p._como_time("22:00"), p._como_time("06:00"), D(15))

    def test_window_curve(self):
        self.assertEqual(p.pct_ventana(self.pico, dt(2026, 12, 8, 17, 0)), D(1))
        self.assertEqual(p.pct_ventana(self.pico, dt(2026, 12, 8, 18, 30)), D(20))
        self.assertEqual(p.pct_ventana(self.pico, dt(2026, 12, 8, 20, 0)), D(0))
        self.assertEqual(p.pct_ventana(self.pico, dt(2026, 12, 8, 16, 59)), D(0))
        mid = p.pct_ventana(self.pico, dt(2026, 12, 8, 17, 45))
        self.assertTrue(D(1) < mid < D(20))

    def test_window_crossing_midnight(self):
        self.assertGreater(p.pct_ventana(self.noche, dt(2026, 12, 8, 23, 0)), 0)
        self.assertGreater(p.pct_ventana(self.noche, dt(2026, 12, 9, 2, 0)), 0)
        self.assertEqual(p.pct_ventana(self.noche, dt(2026, 12, 9, 12, 0)), 0)
        self.assertEqual(p.pct_ventana(self.noche, dt(2026, 12, 9, 2, 0)), D(15))  # midpoint of 22:00 to 06:00
        self.assertEqual(p.pct_ventana(self.noche, dt(2026, 12, 8, 22, 0)), D(1))

    def test_peak_applied_to_price(self):
        r = p.calcular_precio(T(1000, 0), 0, dt(2026, 12, 8, 18, 30), reglas=reglas(ventanas=[self.pico]))
        self.assertEqual(r.total_final, D("1200.00"))
        self.assertEqual(r.desglose["recargos"], [{"concepto": "pico", "pct": "20.00"}])

    def test_percentages_are_added(self):
        # Friday 2026-12-25 at 18:30 is peak + weekend + holiday.
        rg = reglas(ventanas=[self.pico], festivos={dt(2026, 12, 25).date()})
        r = p.calcular_precio(T(1000, 0), 0, dt(2026, 12, 25, 18, 30), reglas=rg)
        self.assertEqual(r.porcentaje_extra, D("55.00"))  # 20 + 10 + 25
        self.assertEqual(r.total_final, D("1550.00"))

    def test_weekend_boundaries(self):
        f = lambda *a: p.es_fin_de_semana(dt(*a), p._como_time("17:00"), p._como_time("05:00"))
        self.assertFalse(f(2026, 12, 11, 16, 59))  # Friday before the peak
        self.assertTrue(f(2026, 12, 11, 17, 0))
        self.assertTrue(f(2026, 12, 13, 12, 0))  # Sunday
        self.assertTrue(f(2026, 12, 14, 4, 59))  # Monday before 05:00
        self.assertFalse(f(2026, 12, 14, 5, 0))

    def test_holiday_full_day(self):
        rg = reglas(festivos={dt(2026, 9, 16).date()})
        for h in (0, 12, 23):
            self.assertEqual(p.calcular_precio(T(1000, 0), 0, dt(2026, 9, 16, h), reglas=rg).porcentaje_extra, D("25.00"))
        self.assertEqual(p.calcular_precio(T(1000, 0), 0, dt(2026, 9, 17, 12), reglas=rg).porcentaje_extra, D("0.00"))

    def test_switches_turn_surcharges_off(self):
        rg = reglas(fin_semana_activo=False, festivo_activo=False, festivos={dt(2026, 12, 25).date()})
        self.assertEqual(p.calcular_precio(T(1000, 0), 0, dt(2026, 12, 25, 12), reglas=rg).porcentaje_extra, D("0.00"))


class CashTests(SimpleTestCase):
    def test_cash_surcharge_on_top_of_final_price(self):
        rg = reglas(festivos={MARTES.date()})  # +25%
        r = p.calcular_precio(T(1000, 0), 0, MARTES, efectivo=True, reglas=rg)
        self.assertEqual(r.precio_sin_efectivo, D("1250.00"))
        self.assertEqual(r.sobrecargo_efectivo, D("125.00"))  # 10% of 1250, not of the base
        self.assertEqual(r.total_final, D("1375.00"))

    def test_card_has_no_cash_surcharge(self):
        r = p.calcular_precio(T(1000, 0), 0, MARTES, efectivo=False, reglas=reglas())
        self.assertEqual(r.sobrecargo_efectivo, D("0.00"))

    def test_cash_percentage_editable(self):
        r = p.calcular_precio(T(1000, 0), 0, MARTES, efectivo=True, reglas=reglas(recargo_efectivo_pct=D(15)))
        self.assertEqual(r.total_final, D("1150.00"))


class SplitTests(SimpleTestCase):
    def test_75_23_2(self):
        r = p.calcular_reparto(D("1000.00"), reglas())
        self.assertEqual((r.socio, r.towz, r.api), (D("750.00"), D("230.00"), D("20.00")))

    def test_never_loses_a_cent(self):
        for total in ("0.01", "0.07", "333.33", "1234.57", "9999.99"):
            r = p.calcular_reparto(D(total), reglas())
            self.assertEqual(r.socio + r.towz + r.api, D(total))

    def test_operator_share_comes_from_owner_only(self):
        r = p.calcular_reparto(D("1000.00"), reglas(), "porcentaje", D(40))
        self.assertEqual(r.operador, D("300.00"))
        self.assertEqual((r.towz, r.api), (D("230.00"), D("20.00")))

    def test_fixed_fee_capped_at_owner_share(self):
        self.assertEqual(p.calcular_reparto(D("1000.00"), reglas(), "cuota_fija", D(350)).operador, D("350.00"))
        self.assertEqual(p.calcular_reparto(D("100.00"), reglas(), "cuota_fija", D(350)).operador, D("75.00"))

    def test_manual_cash_computes_nothing(self):
        self.assertEqual(p.calcular_reparto(D("1000.00"), reglas(), "manual_efectivo", D(40)).operador, D("0.00"))

    def test_split_percentages_editable_but_must_add_up(self):
        r = p.calcular_reparto(D("1000.00"), reglas(split_socio_pct=D(70), split_towz_pct=D(28)))
        self.assertEqual(r.socio, D("700.00"))
        with self.assertRaises(ValueError):
            p.calcular_reparto(D("1000.00"), reglas(split_towz_pct=D(30)))


class CancellationTests(SimpleTestCase):
    def test_free_while_searching(self):
        self.assertEqual(p.calcular_cancelacion("buscando", A).cargo, D("0.00"))

    def test_before_pickup_fee_plus_distance(self):
        c = p.calcular_cancelacion("en_origen", A, km_recorridos_a_origen=5)
        self.assertEqual((c.regla, c.cargo), ("cargo_cancelacion_mas_recorrido", D("590.00")))  # 400 + 38*5

    def test_after_pickup_full_charge(self):
        c = p.calcular_cancelacion("en_traslado", A, total_final=D("1590.00"))
        self.assertEqual((c.regla, c.cargo), ("cobro_completo_entrega_parcial", D("1590.00")))

    def test_finished_orders_cannot_be_cancelled(self):
        with self.assertRaises(ValueError):
            p.calcular_cancelacion("completada", A)


class DatabaseTests(TestCase):
    """Uses the seeded tariffs and rules, and checks changes in the admin take effect at once."""

    def test_official_tariff_a(self):
        r = p.calcular_precio(UnidadTarifa.objects.get(clave="A"), 30, MARTES)
        self.assertEqual(r.subtotal_base, D("1590.00"))

    def test_editing_a_tariff_changes_the_price(self):
        t = UnidadTarifa.objects.get(clave="A")
        t.por_km = D(40)
        t.save()
        self.assertEqual(p.calcular_precio(t, 30, MARTES).subtotal_base, D("1650.00"))

    def test_editing_settings_changes_the_price(self):
        c = ConfiguracionGlobal.actual()
        c.recargo_efectivo_pct = D(20)
        c.save()
        r = p.calcular_precio(UnidadTarifa.objects.get(clave="A"), 30, MARTES, efectivo=True)
        self.assertEqual(r.total_final, D("1908.00"))

    def test_seeded_holiday_applies(self):
        r = p.calcular_precio(UnidadTarifa.objects.get(clave="B"), 0, dt(2026, 9, 16, 12))
        self.assertEqual(r.porcentaje_extra, D("25.00"))

    def test_apply_to_order(self):
        cli = Usuario.objects.create_user("c@x.com", "contraseña-larga-1", nombre_pila="C")
        socio = Organizacion.objects.create(
            tipo_entidad="flotilla", nombre_comercial="F", razon_social="F", rfc="ABC010101AB1",
            payout_operador_tipo="porcentaje", payout_operador_valor=D(40))
        o = Orden.objects.create(
            canal_origen="app_cliente", tipo_unidad=UnidadTarifa.objects.get(clave="A"), cliente=cli,
            origen_direccion="a", destino_direccion="b", metodo_pago="efectivo", organizacion_socio=socio)
        p.aplicar_precio_a_orden(o, 30, MARTES)
        self.assertEqual(o.total_final, D("1749.00"))  # 1590 + 10% cash
        p.aplicar_reparto_a_orden(o)
        o.refresh_from_db()
        self.assertEqual((o.payout_socio_monto, o.payout_towz_monto, o.payout_api_monto), (D("1311.75"), D("402.27"), D("34.98")))
        self.assertEqual(o.payout_operador_monto, D("524.70"))
        self.assertEqual(o.payout_socio_monto + o.payout_towz_monto + o.payout_api_monto, o.total_final)
