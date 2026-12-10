from datetime import date, datetime, timedelta
from decimal import Decimal as D

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Organizacion, RolUsuario
from apps.audit.models import AuditoriaLog
from apps.billing import payouts
from apps.billing.models import EstatusPagoSocio, MovimientoCuentaCorriente, PagoSocio, TipoMovimiento
from apps.catalogs.models import ConfiguracionGlobal
from apps.orders.models import EstatusOrden, Orden
from apps.orders.test_flow import LAT, LNG, Mundo, api, usuario

CLABE = "002010077777777771"  # valid check digit


def hora(dia: date, h=12):
    return timezone.make_aware(datetime(dia.year, dia.month, dia.day, h, 0))


def orden(m, dia: date, total="900.00", socio="675.00", metodo="conekta_tarjeta", pago="capturado", **kw):
    """A finished trip of this owner, with the split already saved. Built directly: the flow has its own tests."""
    n = Orden.objects.count()
    cli = usuario(f"c{n}@x.com", RolUsuario.CLIENTE)
    campos = dict(
        folio_global=f"TWP-261209-{n:05d}", cliente=cli, operador=m.op, unidad=m.unidad, organizacion_socio=m.org, tipo_unidad_id="A", estatus=EstatusOrden.COMPLETADA,
        origen_direccion="O", origen_lat=LAT, origen_lng=LNG, destino_direccion="D", destino_lat=LAT, destino_lng=LNG,
        distancia_estimada_km=D("5"), subtotal_base=D(total), total_final=D(total), metodo_pago=metodo, estatus_pago=pago,
        monto_capturado=D(total) if pago == "capturado" else None, ts_fin=hora(dia),
        payout_socio_monto=D(socio), payout_towz_monto=D("207.00"), payout_api_monto=D("18.00"), payout_operador_monto=D("270.00"),
        payout_estatus="pendiente",
    )
    campos.update(kw)
    return Orden.objects.create(**campos)


# Payout day is Monday (0). Run on Monday 14 Dec 2026: the period is 7 to 13 Dec.
HOY = date(2026, 12, 14)
INI, FIN = date(2026, 12, 7), date(2026, 12, 13)


class PeriodoTests(TestCase):
    def test_week_ending_before_the_most_recent_payout_day(self):
        for d in range(14, 21):  # Monday 14 to Sunday 20
            self.assertEqual(payouts.periodo_para(date(2026, 12, d), 0), (INI, FIN))
        self.assertEqual(payouts.periodo_para(date(2026, 12, 21), 0), (date(2026, 12, 14), date(2026, 12, 20)))

    def test_other_payout_day(self):
        # payout day Friday (4): run on Friday 18 Dec covers Fri 11 to Thu 17
        self.assertEqual(payouts.periodo_para(date(2026, 12, 18), 4), (date(2026, 12, 11), date(2026, 12, 17)))


class GenerarTests(TestCase):
    def setUp(self):
        self.m = Mundo()
        self.org = self.m.org
        self.org.clabe_interbancaria = CLABE
        self.org.save()
        self.admin = usuario("admin@x.com", RolUsuario.ADMIN)

    def test_card_trips_of_the_week_are_added_up(self):
        a, b = orden(self.m, date(2026, 12, 8)), orden(self.m, date(2026, 12, 13), total="1000.00", socio="750.00")
        r = payouts.generar(HOY, admin=self.admin).organizaciones[0]
        self.assertEqual((r.resultado, r.ordenes, r.bruto, r.compensacion, r.neto), ("creado", 2, D("1425.00"), D("0.00"), D("1425.00")))
        p = PagoSocio.objects.get()
        self.assertEqual((p.periodo_inicio, p.periodo_fin, p.estatus, p.clabe_destino), (INI, FIN, EstatusPagoSocio.PENDIENTE, CLABE))
        for o in (a, b):
            o.refresh_from_db()
            self.assertEqual((o.pago_socio_id, o.payout_estatus), (p.pk, "programado"))

    def test_simulation_changes_nothing(self):
        o = orden(self.m, date(2026, 12, 9))
        r = payouts.generar(HOY, simular=True).organizaciones[0]
        self.assertEqual((r.resultado, r.neto), ("simulado", D("675.00")))
        o.refresh_from_db()
        self.assertEqual((PagoSocio.objects.count(), o.pago_socio_id, o.payout_estatus), (0, None, "pendiente"))

    def test_running_twice_does_not_duplicate(self):
        orden(self.m, date(2026, 12, 9))
        payouts.generar(HOY)
        r = payouts.generar(HOY).organizaciones[0]
        self.assertEqual(r.resultado, "ya_existia")
        self.assertEqual(PagoSocio.objects.count(), 1)

    def test_trips_outside_or_not_eligible_are_left_out(self):
        orden(self.m, date(2026, 12, 14))                                  # after the period
        orden(self.m, date(2026, 12, 9), metodo="efectivo", pago="sin_pago")  # cash trips are not paid out
        orden(self.m, date(2026, 12, 9), pago="liberado")                  # hold released, nothing was charged
        orden(self.m, date(2026, 12, 9), estatus=EstatusOrden.CANCELADA, pago="liberado")
        orden(self.m, date(2026, 12, 9), payout_estatus="dispersado")
        r = payouts.generar(HOY).organizaciones[0]
        self.assertEqual((r.resultado, PagoSocio.objects.count()), ("sin_ordenes", 0))

    def test_the_edges_of_the_week_use_monterrey_time(self):
        inicio = orden(self.m, INI, ts_fin=hora(INI, 0))       # 00:00 on Monday: in
        fin = orden(self.m, FIN, ts_fin=hora(FIN, 23))         # 23:00 on Sunday: in
        antes = orden(self.m, INI - timedelta(days=1), ts_fin=hora(INI - timedelta(days=1), 23))  # last week, never paid: caught up
        despues = orden(self.m, HOY, ts_fin=hora(HOY, 0))      # 00:00 on the next Monday: out
        payouts.generar(HOY)
        for o, dentro in ((inicio, True), (fin, True), (antes, True), (despues, False)):
            o.refresh_from_db()
            self.assertEqual(o.pago_socio_id is not None, dentro)

    def test_refunded_trips_wait_for_review(self):
        ok = orden(self.m, date(2026, 12, 9))
        reem = orden(self.m, date(2026, 12, 9), monto_reembolsado=D("100.00"))
        r = payouts.generar(HOY).organizaciones[0]
        self.assertEqual((r.ordenes, r.en_revision, r.bruto), (1, 1, D("675.00")))
        reem.refresh_from_db()
        self.assertEqual((reem.pago_socio_id, reem.payout_estatus), (None, "pendiente"))

    def test_cash_balance_is_offset_against_the_payout(self):
        MovimientoCuentaCorriente.objects.create(organizacion=self.org, tipo=TipoMovimiento.COBRO_EFECTIVO, monto=D("247.50"))
        orden(self.m, date(2026, 12, 9))
        r = payouts.generar(HOY).organizaciones[0]
        self.assertEqual((r.bruto, r.compensacion, r.neto), (D("675.00"), D("247.50"), D("427.50")))
        p = PagoSocio.objects.get()
        self.assertEqual((p.monto_bruto, p.compensacion_efectivo, p.monto_neto), (D("675.00"), D("247.50"), D("427.50")))
        from apps.orders.services import saldo_efectivo
        self.assertEqual(saldo_efectivo(self.org), D("0.00"))
        mov = MovimientoCuentaCorriente.objects.get(tipo=TipoMovimiento.COMPENSACION_PAYOUT)
        self.assertEqual((mov.monto, mov.pago_id), (D("-247.50"), p.pk))

    def test_a_bigger_debt_than_the_payout_is_cleared_in_part_and_nothing_is_transferred(self):
        MovimientoCuentaCorriente.objects.create(organizacion=self.org, tipo=TipoMovimiento.COBRO_EFECTIVO, monto=D("1000.00"))
        o = orden(self.m, date(2026, 12, 9))
        self.org.clabe_interbancaria = ""   # not needed: nothing to transfer
        self.org.save()
        r = payouts.generar(HOY).organizaciones[0]
        self.assertEqual((r.resultado, r.compensacion, r.neto), ("creado", D("675.00"), D("0.00")))
        p = PagoSocio.objects.get()
        self.assertEqual((p.estatus, p.conekta_referencia), (EstatusPagoSocio.DISPERSADO, "compensado_con_efectivo"))
        o.refresh_from_db()
        self.assertEqual(o.payout_estatus, "dispersado")
        from apps.orders.services import saldo_efectivo
        self.assertEqual(saldo_efectivo(self.org), D("325.00"))

    def test_an_owner_without_clabe_is_held_not_skipped(self):
        self.org.clabe_interbancaria = ""
        self.org.save()
        MovimientoCuentaCorriente.objects.create(organizacion=self.org, tipo=TipoMovimiento.COBRO_EFECTIVO, monto=D("100.00"))
        o = orden(self.m, date(2026, 12, 9))
        sim = payouts.generar(HOY, simular=True).organizaciones[0]
        self.assertEqual((sim.resultado, PagoSocio.objects.count()), ("retenido_sin_clabe", 0))
        r = payouts.generar(HOY, admin=self.admin).organizaciones[0]
        self.assertEqual((r.resultado, r.neto), ("retenido_sin_clabe", D("575.00")))
        p = PagoSocio.objects.get()
        self.assertEqual((p.estatus, p.clabe_destino, p.monto_neto), (EstatusPagoSocio.RETENIDO, "", D("575.00")))
        o.refresh_from_db()
        self.assertEqual((o.pago_socio_id, o.payout_estatus), (p.pk, "programado"))  # the money is not lost track of
        self.assertTrue(AuditoriaLog.objects.filter(accion="pago_socio_retenido_sin_clabe").exists())

    def test_a_held_payout_is_released_when_the_clabe_is_saved(self):
        self.org.clabe_interbancaria = ""
        self.org.save()
        orden(self.m, date(2026, 12, 9))
        payouts.generar(HOY)
        with self.captureOnCommitCallbacks(execute=True):
            self.org.clabe_interbancaria = CLABE
            self.org.save()
        p = PagoSocio.objects.get()
        self.assertEqual((p.estatus, p.clabe_destino), (EstatusPagoSocio.PENDIENTE, CLABE))
        self.assertTrue(AuditoriaLog.objects.filter(accion="pago_socio_liberado").exists())

    def test_a_held_payout_is_also_released_by_the_next_run(self):
        self.org.clabe_interbancaria = ""
        self.org.save()
        orden(self.m, date(2026, 12, 9))
        payouts.generar(HOY)
        Organizacion.objects.filter(pk=self.org.pk).update(clabe_interbancaria=CLABE)  # no signal on update()
        r = payouts.generar(HOY).organizaciones[0]
        self.assertEqual(r.resultado, "ya_existia")
        self.assertEqual(PagoSocio.objects.get().estatus, EstatusPagoSocio.PENDIENTE)

    def test_a_held_payout_cannot_be_marked_paid_or_failed(self):
        self.org.clabe_interbancaria = ""
        self.org.save()
        orden(self.m, date(2026, 12, 9))
        payouts.generar(HOY)
        p = PagoSocio.objects.get()
        for fn, arg in ((payouts.marcar_dispersado, "SPEI1"), (payouts.marcar_fallido, "x")):
            with self.assertRaises(payouts.ReglaDeNegocio) as ctx:
                fn(p.pk, self.admin, arg)
            self.assertEqual(ctx.exception.codigo, "pago_retenido_sin_clabe")

    def test_collected_cancellation_fees_are_paid_out_with_the_75_23_2_split(self):
        fee = orden(self.m, date(2026, 12, 9), total="900.00", estatus=EstatusOrden.CANCELADA, monto_capturado=D("200.00"),
                    cancelacion_cargo=D("200.00"), payout_socio_monto=D("675.00"), payout_towz_monto=D("207.00"), payout_api_monto=D("18.00"))
        r = payouts.generar(HOY).organizaciones[0]
        self.assertEqual((r.ordenes, r.bruto), (1, D("150.00")))   # 75% of the 200 charged, not of the 900 price
        fee.refresh_from_db()
        self.assertEqual((fee.payout_socio_monto, fee.payout_towz_monto, fee.payout_api_monto), (D("150.00"), D("46.00"), D("4.00")))

    def test_cancellations_without_a_charge_or_before_an_owner_are_not_paid(self):
        orden(self.m, date(2026, 12, 9), estatus=EstatusOrden.CANCELADA, pago="liberado", monto_capturado=None)
        orden(self.m, date(2026, 12, 9), estatus=EstatusOrden.CANCELADA, organizacion_socio=None, payout_socio_monto=None)
        self.assertEqual(payouts.generar(HOY).organizaciones[0].resultado, "sin_ordenes")

    def test_a_refunded_cancellation_fee_waits_for_review(self):
        orden(self.m, date(2026, 12, 9), estatus=EstatusOrden.CANCELADA, monto_capturado=D("200.00"), monto_reembolsado=D("50.00"))
        r = payouts.generar(HOY).organizaciones[0]
        self.assertEqual((r.ordenes, r.en_revision), (0, 1))

    def test_trips_in_dispute_wait_for_review(self):
        ok = orden(self.m, date(2026, 12, 9))
        disputa = orden(self.m, date(2026, 12, 9), en_disputa=True)
        r = payouts.generar(HOY).organizaciones[0]
        self.assertEqual((r.ordenes, r.en_revision, r.bruto), (1, 1, D("675.00")))
        disputa.refresh_from_db()
        self.assertIsNone(disputa.pago_socio_id)
        disputa.en_disputa = False
        disputa.save()
        # settled: the next week's run picks it up
        r2 = payouts.generar(HOY + timedelta(days=7)).organizaciones[0]
        self.assertEqual((r2.ordenes, r2.bruto), (1, D("675.00")))

    def test_credit_trips_are_not_paid_out(self):
        orden(self.m, date(2026, 12, 9), metodo="credito_ppd", pago="sin_pago")
        self.assertEqual(payouts.generar(HOY).organizaciones[0].resultado, "sin_ordenes")

    def test_the_whole_owner_share_is_paid_to_the_owner(self):
        o = orden(self.m, date(2026, 12, 9))  # the operator's 270 is inside the owner's 675
        self.assertEqual(payouts.generar(HOY).organizaciones[0].neto, D("675.00"))
        self.assertGreater(o.payout_operador_monto, 0)

    def test_automatic_dispersion_is_a_stub_that_leaves_the_payout_for_the_manual_transfer(self):
        self.org.payout_dispersion_auto = True
        self.org.save()
        orden(self.m, date(2026, 12, 9))
        with self.captureOnCommitCallbacks(execute=True):
            payouts.generar(HOY)
        self.assertEqual(PagoSocio.objects.get().estatus, EstatusPagoSocio.PENDIENTE)
        self.assertTrue(AuditoriaLog.objects.filter(accion="dispersion_automatica_no_disponible").exists())

    def test_the_payout_day_is_read_from_the_settings(self):
        cfg = ConfiguracionGlobal.actual()
        cfg.payout_dia_semana = 4  # Friday
        cfg.save()
        orden(self.m, date(2026, 12, 12))
        r = payouts.generar(date(2026, 12, 18))
        self.assertEqual((r.periodo_inicio, r.periodo_fin), (date(2026, 12, 11), date(2026, 12, 17)))
        self.assertEqual(r.organizaciones[0].ordenes, 1)

    def test_each_owner_is_paid_for_their_own_trips_only(self):
        otro = Mundo(sufijo="2", org=Organizacion.objects.create(tipo_entidad="flotilla", nombre_comercial="Flota 2", razon_social="F", rfc="ABC010101AB2", clabe_interbancaria=CLABE))
        orden(self.m, date(2026, 12, 9))
        orden(otro, date(2026, 12, 9), total="1000.00", socio="750.00")
        payouts.generar(HOY)
        self.assertEqual({p.organizacion_id: p.monto_neto for p in PagoSocio.objects.all()}, {self.org.pk: D("675.00"), otro.org.pk: D("750.00")})

    def test_government_and_company_accounts_are_not_fleet_owners(self):
        Organizacion.objects.create(tipo_entidad="empresa", nombre_comercial="Empresa", razon_social="E", rfc="ABC010101AB3")
        self.assertEqual([o.organizacion for o in payouts.generar(HOY, simular=True).organizaciones], ["Flota 1"])

    def test_cash_resumes_when_the_balance_falls_back_under_the_limit(self):
        limite = ConfiguracionGlobal.actual().limite_credito_efectivo
        MovimientoCuentaCorriente.objects.create(organizacion=self.org, tipo=TipoMovimiento.COBRO_EFECTIVO, monto=limite + D("100.00"))
        self.org.efectivo_suspendido = True
        self.org.save()
        orden(self.m, date(2026, 12, 9))
        payouts.generar(HOY)
        self.org.refresh_from_db()
        self.assertFalse(self.org.efectivo_suspendido)

    def test_creating_a_payout_is_audited(self):
        orden(self.m, date(2026, 12, 9))
        payouts.generar(HOY, admin=self.admin)
        self.assertTrue(AuditoriaLog.objects.filter(accion="pago_socio_generado", usuario=self.admin).exists())

    def test_command_prints_a_summary(self):
        from io import StringIO
        orden(self.m, date(2026, 12, 9))
        out = StringIO()
        call_command("generar_pagos_semanales", "--fecha", "2026-12-14", "--simular", stdout=out)
        self.assertIn("simulacion", out.getvalue())
        self.assertIn("Flota 1: simulado", out.getvalue())
        self.assertEqual(PagoSocio.objects.count(), 0)


class LiquidacionYEstadosTests(TestCase):
    def setUp(self):
        self.m = Mundo()
        self.org = self.m.org
        self.org.clabe_interbancaria = CLABE
        self.org.save()
        self.admin = usuario("admin@x.com", RolUsuario.ADMIN)

    def pago(self):
        orden(self.m, date(2026, 12, 9))
        payouts.generar(HOY)
        return PagoSocio.objects.get()

    def test_mark_as_paid_needs_a_reference_and_updates_the_orders(self):
        p = self.pago()
        c = api(self.admin)
        self.assertEqual(c.post(f"/api/pagos-socios/{p.pk}/dispersado/", {"referencia": ""}, format="json").status_code, 400)
        r = c.post(f"/api/pagos-socios/{p.pk}/dispersado/", {"referencia": "SPEI-12345"}, format="json")
        self.assertEqual((r.status_code, r.json()["estatus"], r.json()["referencia"]), (200, "dispersado", "SPEI-12345"))
        self.assertEqual(Orden.objects.get().payout_estatus, "dispersado")
        self.assertEqual(c.post(f"/api/pagos-socios/{p.pk}/dispersado/", {"referencia": "OTRA"}, format="json").status_code, 409)

    def test_a_failed_transfer_can_be_marked_paid_later(self):
        p = self.pago()
        c = api(self.admin)
        self.assertEqual(c.post(f"/api/pagos-socios/{p.pk}/fallido/", {"motivo": "CLABE rechazada"}, format="json").json()["estatus"], "fallido")
        self.assertEqual(Orden.objects.get().payout_estatus, "programado")
        self.assertEqual(c.post(f"/api/pagos-socios/{p.pk}/dispersado/", {"referencia": "SPEI-2"}, format="json").status_code, 200)

    def test_settling_the_cash_balance(self):
        MovimientoCuentaCorriente.objects.create(organizacion=self.org, tipo=TipoMovimiento.COBRO_EFECTIVO, monto=D("300.00"))
        c = api(self.admin)
        r = c.post("/api/central/cuentas-efectivo/liquidar/", {"organizacion": str(self.org.pk), "monto": "120.00", "nota": "Depósito"}, format="json")
        self.assertEqual((r.status_code, r.json()["saldo"]), (200, "180.00"))
        r = c.post("/api/central/cuentas-efectivo/liquidar/", {"organizacion": str(self.org.pk), "monto": "500.00"}, format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "monto_mayor_al_saldo"))

    def test_generate_endpoint_defaults_to_a_dry_run(self):
        orden(self.m, date(2026, 12, 9))
        c = api(self.admin)
        r = c.post("/api/pagos-socios/generar/", {"fecha": "2026-12-14"}, format="json")
        self.assertEqual((r.status_code, r.json()["simulacion"], r.json()["organizaciones"][0]["resultado"]), (200, True, "simulado"))
        self.assertEqual(PagoSocio.objects.count(), 0)
        r = c.post("/api/pagos-socios/generar/", {"fecha": "2026-12-14", "simular": False}, format="json")
        self.assertEqual(r.json()["organizaciones"][0]["resultado"], "creado")
        self.assertEqual(PagoSocio.objects.count(), 1)

    def test_list_masks_the_clabe_and_owners_see_only_their_own(self):
        p = self.pago()
        c = api(self.admin)
        fila = c.get("/api/pagos-socios/").json()[0]
        self.assertEqual((fila["monto_neto"], fila["ordenes"], fila["clabe_destino"][-4:]), ("675.00", 1, CLABE[-4:]))
        self.assertNotIn(CLABE, str(fila))
        socio = usuario("socio@x.com", RolUsuario.SOCIO_FLOTILLA, organizacion=self.org)
        self.assertEqual(len(api(socio).get("/api/pagos-socios/").json()), 1)
        otro_org = Organizacion.objects.create(tipo_entidad="flotilla", nombre_comercial="Otra", razon_social="O", rfc="ABC010101AB9")
        otro = usuario("otro@x.com", RolUsuario.SOCIO_FLOTILLA, organizacion=otro_org)
        self.assertEqual(api(otro).get("/api/pagos-socios/").json(), [])

    def test_only_admins_can_change_anything(self):
        p = self.pago()
        for rol in (RolUsuario.SERVICIO_CLIENTE, RolUsuario.CONSULTOR, RolUsuario.SOCIO_FLOTILLA, RolUsuario.OPERADOR, RolUsuario.CLIENTE):
            c = api(usuario(f"{rol}@x.com", rol, organizacion=self.org))
            self.assertEqual(c.post("/api/pagos-socios/generar/", {}, format="json").status_code, 403, rol)
            self.assertEqual(c.post(f"/api/pagos-socios/{p.pk}/dispersado/", {"referencia": "X"}, format="json").status_code, 403, rol)
            self.assertEqual(c.post("/api/central/cuentas-efectivo/liquidar/", {"organizacion": str(self.org.pk), "monto": "1"}, format="json").status_code, 403, rol)
        for rol in (RolUsuario.CLIENTE, RolUsuario.OPERADOR, RolUsuario.SERVICIO_CLIENTE):
            self.assertEqual(api(usuario(f"v{rol}@x.com", rol)).get("/api/pagos-socios/").status_code, 403, rol)


class SemillaDemoTests(TestCase):
    ENV = {"DEMO_SEED": "true", "DEMO_PASSWORD": "tres-palabras-largas-7!"}

    def test_demo_seed_leaves_a_week_of_card_trips_ready_to_pay_out(self):
        from io import StringIO
        from unittest import mock
        with mock.patch.dict("os.environ", self.ENV):
            call_command("seed_demo", stdout=StringIO())
            call_command("seed_demo", stdout=StringIO())  # running again adds nothing
        self.assertEqual(Orden.objects.count(), 8)  # 3 card trips + 3 government + 2 company credit trips
        r = payouts.generar(timezone.localdate(), simular=True).organizaciones[0]
        self.assertEqual((r.resultado, r.ordenes, r.bruto), ("simulado", 3, D("2700.00")))

    def test_a_paid_demo_credit_order_joins_the_payout(self):
        from io import StringIO
        from unittest import mock
        from apps.billing import credito
        from apps.billing.models import PagoCredito
        with mock.patch.dict("os.environ", self.ENV):
            call_command("seed_demo", stdout=StringIO())
        o = Orden.objects.filter(metodo_pago="credito_ppd", organizacion_cliente__nombre_comercial="Municipio Demo").order_by("folio_global").first()
        self.assertIsNotNone(o.payout_socio_monto)  # the seed saves the owner's split, or paying could never release it
        hoy = timezone.localdate()
        self.assertEqual(payouts.generar(hoy, simular=True).organizaciones[0].ordenes, 3)  # unpaid: still out
        credito.registrar_pago(o.pk, None, o.total_final, hoy, "SPEI-DEMO")  # paid today: it belongs to the next week's payout
        self.assertEqual(payouts.generar(hoy, simular=True).organizaciones[0].ordenes, 3)
        inicio, _ = payouts.periodo_para(hoy, ConfiguracionGlobal.actual().payout_dia_semana)
        PagoCredito.objects.all().delete()
        Orden.objects.filter(pk=o.pk).update(credito_pagado_en=None)
        credito.registrar_pago(o.pk, None, o.total_final, inicio + timedelta(days=2), "SPEI-DEMO")  # paid last week: it joins this week's run
        self.assertEqual(payouts.generar(hoy, simular=True).organizaciones[0].ordenes, 4)

    def test_reset_demo_brings_back_the_starting_point(self):
        from io import StringIO
        from unittest import mock
        from apps.accounts.models import Usuario
        from apps.fleet.models import EstatusUnidad, UnidadFlotilla
        from apps.orders.services import saldo_efectivo
        with mock.patch.dict("os.environ", self.ENV):
            call_command("seed_demo", stdout=StringIO())
            org = Organizacion.objects.get(nombre_comercial="Grúas Demo MTY")
            MovimientoCuentaCorriente.objects.create(organizacion=org, tipo=TipoMovimiento.COBRO_EFECTIVO, monto=D("247.50"))
            payouts.generar(timezone.localdate())          # pays last week's trips
            self.assertEqual((PagoSocio.objects.count(), Orden.objects.exclude(pago_socio=None).count()), (1, 3))  # credit trips are not paid out
            from apps.billing import credito
            from apps.billing.models import PagoCredito
            parcial = Orden.objects.filter(metodo_pago="credito_ppd").order_by("folio_global").first()
            credito.registrar_pago(parcial.pk, None, D("100.00"), timezone.localdate(), "SPEI-DEMO")  # reset must clear it too
            Usuario.objects.create_user("pedro@x.com", None, rol=RolUsuario.CLIENTE, nombre_pila="Pedro", sin_cuenta=True)
            org.efectivo_suspendido = True
            org.save()
            UnidadFlotilla.objects.update(estatus_operativo=EstatusUnidad.EN_RUTA_ORIGEN)
            with self.assertRaises(Exception):              # needs --confirmar
                call_command("reset_demo", stdout=StringIO())
            call_command("reset_demo", "--confirmar", stdout=StringIO())
            org.refresh_from_db()
        self.assertEqual((PagoSocio.objects.count(), MovimientoCuentaCorriente.objects.count(), saldo_efectivo(org), org.efectivo_suspendido), (0, 0, D("0.00"), False))
        self.assertEqual((Orden.objects.count(), Orden.objects.filter(payout_estatus="pendiente", pago_socio=None, metodo_pago="conekta_tarjeta").count()), (8, 3))
        self.assertEqual(PagoCredito.objects.count(), 0)
        self.assertFalse(Usuario.objects.filter(correo="pedro@x.com").exists())
        self.assertEqual(UnidadFlotilla.objects.get().estatus_operativo, EstatusUnidad.DISPONIBLE)
        self.assertTrue(AuditoriaLog.objects.filter(accion="demo_reiniciada").exists())

    def test_viewers_see_only_their_own_demo_orders_and_the_dossier_has_evidence(self):
        from io import StringIO
        from unittest import mock
        from apps.accounts.models import Usuario
        from apps.orders.portal import ordenes_del_portal
        with mock.patch.dict("os.environ", self.ENV):
            call_command("seed_demo", stdout=StringIO())
        gob = Usuario.objects.get(correo="gobierno@demo.towz")
        emp = Usuario.objects.get(correo="empresa@demo.towz")
        self.assertTrue(gob.acceso_portal_viewer and emp.acceso_portal_viewer)
        self.assertTrue(gob.organizacion.requiere_folio_oficio)
        self.assertEqual(gob.organizacion.municipio_jurisdiccion, "Monterrey")
        self.assertEqual(sorted(o.folio_oficio for o in ordenes_del_portal(gob)), ["OFICIO-DEMO-001", "OFICIO-DEMO-002", "OFICIO-DEMO-003"])
        self.assertEqual(ordenes_del_portal(emp).count(), 2)
        self.assertFalse(set(ordenes_del_portal(gob)) & set(ordenes_del_portal(emp)))
        self.assertTrue(all(o.evidencia.foto_frente_url and o.estatus == "completada" for o in ordenes_del_portal(gob)))
        # the card trips of the demo client never reach either viewer, and credit trips never reach the weekly payout
        self.assertFalse(ordenes_del_portal(gob).filter(metodo_pago="conekta_tarjeta").exists())
        self.assertFalse(ordenes_del_portal(emp).filter(metodo_pago="conekta_tarjeta").exists())

    def test_demo_unit_policy_is_about_to_expire_but_the_unit_can_still_go_available(self):
        from io import StringIO
        from unittest import mock
        from apps.fleet import documentos
        from apps.fleet.models import UnidadFlotilla
        with mock.patch.dict("os.environ", self.ENV):
            call_command("seed_demo", stdout=StringIO())
        u = UnidadFlotilla.objects.get()
        filas = documentos.documentos_de(u.operador_actual, u)
        estados = {f["documento"]: f["estado"] for f in filas}
        self.assertEqual(estados.get("poliza"), "por_vencer")
        self.assertEqual(documentos.bloqueantes(u.operador_actual, u), [])

    def test_reset_demo_refuses_without_the_switch(self):
        from io import StringIO
        from unittest import mock
        with mock.patch.dict("os.environ", {"DEMO_SEED": "false"}):
            with self.assertRaises(Exception):
                call_command("reset_demo", "--confirmar", stdout=StringIO())


class BloqueoManualTests(TestCase):
    def setUp(self):
        self.m = Mundo()
        self.org = self.m.org
        self.admin = usuario("admin2@x.com", RolUsuario.ADMIN)
        self.limite = ConfiguracionGlobal.actual().limite_credito_efectivo

    def _deuda(self, monto):
        MovimientoCuentaCorriente.objects.create(organizacion=self.org, tipo=TipoMovimiento.COBRO_EFECTIVO, monto=D(monto))

    def test_paying_the_balance_does_not_lift_a_manual_block(self):
        self._deuda(self.limite + D("100.00"))
        payouts.bloquear_efectivo(self.org.pk, self.admin, "adeuda documentos")
        payouts.liquidar(self.org.pk, D("100.00") + self.limite, self.admin)  # balance far under the limit
        self.org.refresh_from_db()
        self.assertTrue(self.org.efectivo_suspendido and self.org.bloqueo_manual)

    def test_a_payout_offset_does_not_lift_a_manual_block_either(self):
        self.org.clabe_interbancaria = CLABE
        self.org.save()
        self._deuda("100.00")
        payouts.bloquear_efectivo(self.org.pk, self.admin)
        orden(self.m, date(2026, 12, 9))
        payouts.generar(HOY)
        self.org.refresh_from_db()
        self.assertTrue(self.org.efectivo_suspendido)

    def test_an_admin_lifts_it_and_cash_resumes_if_the_balance_is_under_the_limit(self):
        payouts.bloquear_efectivo(self.org.pk, self.admin)
        org = payouts.desbloquear_efectivo(self.org.pk, self.admin, "ya entregó")
        self.assertFalse(org.efectivo_suspendido or org.bloqueo_manual)
        self.assertEqual([a.accion for a in AuditoriaLog.objects.order_by("ts")][-2:], ["efectivo_bloqueado_manual", "efectivo_desbloqueado_manual"])

    def test_lifting_the_manual_block_keeps_the_limit_block_when_the_balance_is_still_over(self):
        self._deuda(self.limite + D("100.00"))
        payouts.bloquear_efectivo(self.org.pk, self.admin)
        org = payouts.desbloquear_efectivo(self.org.pk, self.admin)
        self.assertEqual((org.bloqueo_manual, org.efectivo_suspendido), (False, True))
        payouts.liquidar(self.org.pk, D("200.00"), self.admin)  # now an ordinary limit block: paying lifts it
        self.org.refresh_from_db()
        self.assertFalse(self.org.efectivo_suspendido)

    def test_the_endpoint_blocks_and_unblocks_and_only_admins_can(self):
        url = "/api/central/cuentas-efectivo/bloqueo/"
        c = usuario("cli@x.com", RolUsuario.CLIENTE)
        self.assertEqual(api(c).post(url, {"organizacion": str(self.org.pk), "bloqueado": True}, format="json").status_code, 403)
        r = api(self.admin).post(url, {"organizacion": str(self.org.pk), "bloqueado": True, "nota": "x"}, format="json")
        self.assertEqual((r.status_code, r.data["bloqueo_manual"], r.data["efectivo_suspendido"]), (200, True, True))
        r = api(self.admin).post(url, {"organizacion": str(self.org.pk), "bloqueado": False}, format="json")
        self.assertEqual((r.data["bloqueo_manual"], r.data["efectivo_suspendido"]), (False, False))
        self.assertEqual(api(self.admin).post(url, {"organizacion": "00000000-0000-0000-0000-000000000000", "bloqueado": True}, format="json").status_code, 404)

    def test_switching_cash_off_in_django_admin_is_a_manual_block(self):
        from django.contrib import admin as dj
        from django.test import RequestFactory
        from apps.accounts.admin import OrganizacionAdmin

        ma = OrganizacionAdmin(Organizacion, dj.site)
        class F:  # the bit of a ModelForm that save_model reads
            changed_data = ["efectivo_suspendido"]
        self.org.efectivo_suspendido = True
        ma.save_model(RequestFactory().post("/"), self.org, F(), True)
        self.org.refresh_from_db()
        self.assertTrue(self.org.bloqueo_manual)

    def test_the_panel_reads_and_changes_the_payout_day(self):
        root = usuario("root@x.com", RolUsuario.SUPERUSUARIO)
        self.assertEqual(api(root).get("/api/central/condiciones/").data["payout_dia_semana"], 0)
        r = api(root).put("/api/central/condiciones/", {"payout_dia_semana": 3}, format="json")
        self.assertEqual((r.status_code, r.data["payout_dia_semana"]), (200, 3))
        self.assertEqual(ConfiguracionGlobal.actual().payout_dia_semana, 3)
        self.assertEqual(api(root).put("/api/central/condiciones/", {"payout_dia_semana": 7}, format="json").status_code, 400)
        admin = usuario("a3@x.com", RolUsuario.ADMIN)
        self.assertEqual(api(admin).put("/api/central/condiciones/", {"payout_dia_semana": 2}, format="json").status_code, 403)


class DispersionAutomaticaTests(TestCase):
    """Automatic SPEI is off by default and was only exercised with a fake Conekta: nothing here talks to the real one."""

    def setUp(self):
        from unittest import mock

        self.mock = mock
        self.m = Mundo()
        self.org = self.m.org
        self.org.clabe_interbancaria, self.org.payout_dispersion_auto = CLABE, True
        self.org.save()
        orden(self.m, date(2026, 12, 8))

    def generar(self):
        with self.captureOnCommitCallbacks(execute=True):
            payouts.generar(HOY)
        return PagoSocio.objects.get()

    def auditado(self, accion):
        return AuditoriaLog.objects.filter(accion=accion).exists()

    def test_off_by_default_even_when_the_owner_asked_for_it(self):
        with self.mock.patch("apps.payments.conekta.ConektaGateway.dispersar") as d:
            p = self.generar()
        d.assert_not_called()
        self.assertEqual((p.estatus, p.conekta_referencia), (EstatusPagoSocio.PENDIENTE, ""))
        self.assertTrue(self.auditado("dispersion_automatica_no_disponible"))

    def test_on_sends_the_amount_in_cents_to_the_owners_clabe_and_keeps_it_pending(self):
        with self.settings(PAYOUT_SPEI_AUTO=True), self.mock.patch("apps.payments.conekta.ConektaGateway.dispersar", return_value="pay_123") as d:
            p = self.generar()
        (ref, centavos, clabe, nombre, vence), _ = d.call_args
        self.assertEqual((centavos, clabe), (67500, CLABE))
        self.assertEqual(ref, f"pago-socio-{p.pk}")
        self.assertEqual((p.estatus, p.conekta_referencia), (EstatusPagoSocio.PENDIENTE, "pay_123"))  # still needs confirming
        self.assertTrue(self.auditado("dispersion_automatica_enviada"))

    def test_never_sent_twice(self):
        with self.settings(PAYOUT_SPEI_AUTO=True), self.mock.patch("apps.payments.conekta.ConektaGateway.dispersar", return_value="pay_123") as d:
            p = self.generar()
            self.assertFalse(payouts.dispersar_automatico(p))
        self.assertEqual(d.call_count, 1)

    def test_a_conekta_failure_leaves_the_payout_for_the_manual_transfer(self):
        from apps.payments.errors import PagosNoDisponibles

        with self.settings(PAYOUT_SPEI_AUTO=True), self.mock.patch("apps.payments.conekta.ConektaGateway.dispersar", side_effect=PagosNoDisponibles("x")):
            p = self.generar()
        self.assertEqual((p.estatus, p.conekta_referencia), (EstatusPagoSocio.PENDIENTE, ""))
        self.assertTrue(self.auditado("dispersion_automatica_fallo"))

    def test_an_owner_who_did_not_ask_for_it_is_not_sent_anything(self):
        self.org.payout_dispersion_auto = False
        self.org.save()
        with self.settings(PAYOUT_SPEI_AUTO=True), self.mock.patch("apps.payments.conekta.ConektaGateway.dispersar") as d:
            self.generar()
        d.assert_not_called()
