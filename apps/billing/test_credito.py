from datetime import date, timedelta
from decimal import Decimal as D

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import RolUsuario
from apps.audit.models import AuditoriaLog
from apps.billing import credito, payouts
from apps.billing.models import PagoCredito, PagoSocio
from apps.billing.test_payouts import CLABE, FIN, HOY, INI, orden
from apps.orders.models import EstatusOrden
from apps.orders.test_flow import Mundo, api, usuario


def credito_orden(m, dia, total="1000.00", socio="750.00", **kw):
    return orden(m, dia, total=total, socio=socio, metodo="credito_ppd", pago="sin_pago", **kw)


class RegistrarPagoTests(TestCase):
    def setUp(self):
        self.m = Mundo()
        self.admin = usuario("admin@x.com", RolUsuario.ADMIN)
        self.o = credito_orden(self.m, date(2026, 12, 8))
        self.hoy = timezone.localdate()

    def test_full_payment_marks_the_order_paid(self):
        o, p = credito.registrar_pago(self.o.pk, self.admin, D("1000.00"), self.hoy, "SPEI123")
        self.assertIsNotNone(o.credito_pagado_en)
        self.assertEqual(credito.resumen(o)["saldo"], "0.00")
        self.assertTrue(AuditoriaLog.objects.filter(accion="pago_credito_registrado").exists())

    def test_the_transfer_date_decides_the_payout_week(self):
        antes = timezone.localdate() - timedelta(days=10)
        o, _ = credito.registrar_pago(self.o.pk, self.admin, D("1000.00"), antes)
        self.assertEqual(timezone.localtime(o.credito_pagado_en).date(), antes)

    def test_partial_payments_add_up(self):
        o, _ = credito.registrar_pago(self.o.pk, self.admin, D("400.00"), self.hoy)
        self.assertIsNone(o.credito_pagado_en)
        self.assertEqual(credito.resumen(o)["saldo"], "600.00")
        o, _ = credito.registrar_pago(self.o.pk, self.admin, D("600.00"), self.hoy)
        self.assertIsNotNone(o.credito_pagado_en)
        self.assertEqual(PagoCredito.objects.count(), 2)

    def test_rules(self):
        reglas = [
            (D("1000.01"), self.hoy, "excede_saldo"),
            (D("100.00"), self.hoy + timedelta(days=1), "fecha_futura"),
        ]
        for monto, fecha, codigo in reglas:
            with self.assertRaises(credito.ErrorCredito) as c:
                credito.registrar_pago(self.o.pk, self.admin, monto, fecha)
            self.assertEqual(c.exception.codigo, codigo)
        credito.registrar_pago(self.o.pk, self.admin, D("1000.00"), self.hoy)
        with self.assertRaises(credito.ErrorCredito) as c:
            credito.registrar_pago(self.o.pk, self.admin, D("1.00"), self.hoy)
        self.assertEqual(c.exception.codigo, "ya_pagada")

    def test_only_completed_credit_orders(self):
        tarjeta = orden(self.m, date(2026, 12, 8))
        with self.assertRaises(credito.ErrorCredito) as c:
            credito.registrar_pago(tarjeta.pk, self.admin, D("10.00"), self.hoy)
        self.assertEqual(c.exception.codigo, "no_es_credito")
        pendiente = credito_orden(self.m, date(2026, 12, 8), estatus=EstatusOrden.EN_TRASLADO)
        with self.assertRaises(credito.ErrorCredito) as c:
            credito.registrar_pago(pendiente.pk, self.admin, D("10.00"), self.hoy)
        self.assertEqual(c.exception.codigo, "orden_no_completada")


class PagoCreditoApiTests(TestCase):
    def setUp(self):
        self.m = Mundo()
        self.o = credito_orden(self.m, date(2026, 12, 8))
        self.url = f"/api/ordenes/{self.o.pk}/pagos-credito/"
        self.hoy = timezone.localdate().isoformat()

    def test_admin_records_and_reads(self):
        c = api(usuario("admin@x.com", RolUsuario.ADMIN))
        r = c.post(self.url, {"monto": "250.00", "fecha_pago": self.hoy, "referencia": "ABC"}, format="json")
        self.assertEqual((r.status_code, r.json()["saldo"], r.json()["pagada"]), (201, "750.00", False))
        g = c.get(self.url).json()
        self.assertEqual((g["pagado"], len(g["pagos"])), ("250.00", 1))

    def test_error_codes_are_stable(self):
        c = api(usuario("admin@x.com", RolUsuario.ADMIN))
        r = c.post(self.url, {"monto": "5000.00", "fecha_pago": self.hoy}, format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "excede_saldo"))

    def test_nobody_else_can_record(self):
        for rol in (RolUsuario.CLIENTE, RolUsuario.OPERADOR, RolUsuario.SERVICIO_CLIENTE):
            r = api(usuario(f"{rol}@x.com", rol)).post(self.url, {"monto": "10.00", "fecha_pago": self.hoy}, format="json")
            self.assertEqual(r.status_code, 403, rol)


class PayoutDeCreditoTests(TestCase):
    def setUp(self):
        self.m = Mundo()
        self.m.org.clabe_interbancaria = CLABE
        self.m.org.save()
        self.admin = usuario("admin@x.com", RolUsuario.ADMIN)

    def test_unpaid_credit_trip_stays_out(self):
        credito_orden(self.m, date(2026, 12, 8))
        r = payouts.generar(HOY, admin=self.admin).organizaciones
        self.assertEqual(PagoSocio.objects.count(), 0)
        self.assertTrue(all(x.ordenes == 0 for x in r))

    def test_paid_credit_trip_joins_the_payout_of_the_week_it_was_paid(self):
        o = credito_orden(self.m, date(2026, 11, 20))  # a trip from weeks ago, paid in the period
        o.credito_pagado_en = payouts._limite_superior(INI) + timedelta(hours=3)
        o.save()
        r = payouts.generar(HOY, admin=self.admin).organizaciones[0]
        self.assertEqual((r.resultado, r.ordenes, r.bruto), ("creado", 1, D("750.00")))
        o.refresh_from_db()
        self.assertEqual(o.payout_estatus, "programado")

    def test_credit_paid_after_the_period_waits_for_the_next_one(self):
        o = credito_orden(self.m, date(2026, 12, 8))
        o.credito_pagado_en = payouts._limite_superior(FIN) + timedelta(hours=2)  # Monday 14 Dec
        o.save()
        payouts.generar(HOY, admin=self.admin)
        self.assertEqual(PagoSocio.objects.count(), 0)
        payouts.generar(HOY + timedelta(days=7), admin=self.admin)
        self.assertEqual(PagoSocio.objects.count(), 1)

    def test_card_and_credit_are_added_in_one_payout(self):
        orden(self.m, date(2026, 12, 9))
        o = credito_orden(self.m, date(2026, 12, 8))
        o.credito_pagado_en = payouts._limite_superior(INI) + timedelta(hours=5)
        o.save()
        r = payouts.generar(HOY, admin=self.admin).organizaciones[0]
        self.assertEqual((r.ordenes, r.bruto), (2, D("1425.00")))
