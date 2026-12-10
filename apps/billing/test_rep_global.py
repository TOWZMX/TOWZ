from datetime import date, timedelta
from decimal import Decimal as D
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import RolUsuario
from apps.audit.models import AuditoriaLog
from apps.billing import cfdi, facturas_globales
from apps.billing.models import ComplementoPago, ConfiguracionFiscal, EstatusTimbrado, FacturaCfdi
from apps.billing.test_payouts import hora, orden
from apps.orders.test_flow import Mundo, api, usuario

DATOS = {"rfc": "XAXX010101AB1", "razon_social": "Municipio Prueba", "codigo_postal": "64000", "regimen_fiscal": "603"}
NOV, HOY = "2026-11", date(2026, 12, 1)


class Pendiente(cfdi.ProveedorFalso):
    """A provider that accepts the request but has not stamped it yet (HTTP 202)."""

    def timbrar(self, s):
        r = super().timbrar(s)
        return cfdi.ResultadoTimbrado("", r.referencia, True, pendiente=True)

    def timbrar_pago(self, s):
        r = super().timbrar_pago(s)
        return cfdi.ResultadoTimbrado("", r.referencia, True, pendiente=True)

    def consultar(self, referencia):
        return cfdi.EstadoFactura("timbrada", "11111111-2222-3333-4444-555555555555")


class Base(TestCase):
    def setUp(self):
        self.m = Mundo()
        self.admin = usuario("a@x.com", RolUsuario.ADMIN)
        self.prov = cfdi.ProveedorFalso()
        p = mock.patch("apps.billing.cfdi.obtener_proveedor", side_effect=lambda: self.prov)
        p.start()
        self.addCleanup(p.stop)

    def usar(self, prov):
        self.prov = prov


class ClaveYEmisorTests(Base):
    def test_default_key_is_the_accountants_and_the_issuer_is_configured(self):
        self.assertEqual(ConfiguracionFiscal.actual().clave_prod_serv, "78101803")
        from django.conf import settings

        self.assertEqual((settings.CFDI_EMISOR_RFC, settings.CFDI_EMISOR_NOMBRE), ("GZM8909224P4", "Grúas Zavala de Monterrey"))

    def test_individual_invoice_keeps_the_issuer_rfc(self):
        o = orden(self.m, date(2026, 12, 8), metodo="efectivo", pago="sin_pago")
        r = api(o.cliente).post(f"/api/ordenes/{o.pk}/factura/", DATOS, format="json")
        self.assertEqual((r.status_code, r.json()["emisor_rfc"], r.json()["es_global"]), (201, "GZM8909224P4", False))


class RepTests(Base):
    def setUp(self):
        super().setUp()
        self.o = orden(self.m, date(2026, 12, 8), total="900.00", metodo="credito_ppd", pago="sin_pago")
        r = api(self.admin).post(f"/api/ordenes/{self.o.pk}/factura/", DATOS, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.f = FacturaCfdi.objects.get()
        self.assertEqual((self.f.metodo_sat, self.f.forma_pago_sat), ("PPD", "99"))

    def pagar(self, monto, dia=date(2026, 12, 1), u=None, **kw):
        return api(u or self.admin).post(f"/api/facturas/{self.f.pk}/pagos/", {"monto": monto, "fecha_pago": dia.isoformat(), "referencia": "SPEI123", **kw}, format="json")

    def test_two_payments_make_two_complements_with_installments_and_balances(self):
        r = self.pagar("400.00")
        self.assertEqual(r.status_code, 201, r.content)
        j = r.json()
        self.assertEqual((j["parcialidad"], j["saldo_anterior"], j["estatus"], j["forma_pago_sat"], j["saldo"], j["pagado"]), (1, "900.00", "timbrada", "03", "500.00", "400.00"))
        j = self.pagar("500.00").json()
        self.assertEqual((j["parcialidad"], j["saldo_anterior"], j["saldo"]), (2, "500.00", "0.00"))
        s1, s2 = self.prov.pagos
        self.assertEqual((s1.uuid_factura, s1.monto, s1.base_iva, s1.forma_pago, s1.fecha_pago), (self.f.uuid_sat, D("400.00"), D("344.83"), "03", date(2026, 12, 1)))
        self.assertEqual((s2.parcialidad, s2.saldo_anterior), (2, D("500.00")))
        self.f.refresh_from_db()
        self.assertEqual(self.f.rep_uuid_sat, ComplementoPago.objects.get(parcialidad=2).uuid_sat)
        self.assertEqual(AuditoriaLog.objects.filter(accion="complemento_pago_timbrado").count(), 2)

    def test_cannot_pay_more_than_the_balance(self):
        self.assertEqual(self.pagar("400.00").status_code, 201)
        r = self.pagar("500.01")
        self.assertEqual((r.status_code, r.json()["codigo"], r.json()["saldo"]), (409, "monto_excede_saldo", "500.00"))
        self.assertEqual(ComplementoPago.objects.count(), 1)

    def test_bad_input(self):
        self.assertEqual(self.pagar("0").status_code, 400)
        r = self.pagar("100.00", dia=timezone.localdate() + timedelta(days=1))
        self.assertEqual((r.status_code, r.json()["codigo"]), (400, "fecha_futura"))
        self.assertEqual(self.pagar("100.00", forma_pago="3").status_code, 400)
        self.assertEqual(ComplementoPago.objects.count(), 0)

    def test_only_ppd_invoices_of_one_order_get_a_complement(self):
        efectivo = orden(self.m, date(2026, 12, 8), metodo="efectivo", pago="sin_pago")
        api(self.admin).post(f"/api/ordenes/{efectivo.pk}/factura/", DATOS, format="json")
        pue = FacturaCfdi.objects.get(orden=efectivo)
        r = api(self.admin).post(f"/api/facturas/{pue.pk}/pagos/", {"monto": "10", "fecha_pago": "2026-12-01"}, format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "factura_sin_complemento"))

    def test_only_staff_records_payments_but_the_client_can_read_them(self):
        self.assertEqual(self.pagar("100.00", u=self.o.cliente).status_code, 403)
        self.pagar("100.00")
        r = api(self.o.cliente).get(f"/api/facturas/{self.f.pk}/pagos/")
        self.assertEqual((r.status_code, r.json()["saldo"], len(r.json()["complementos"])), (200, "800.00", 1))
        self.assertEqual(api(usuario("z@x.com", RolUsuario.CLIENTE)).get(f"/api/facturas/{self.f.pk}/pagos/").status_code, 403)

    def test_failed_stamp_is_recorded_and_the_retry_uses_the_same_key(self):
        malo = cfdi.ProveedorFalso(fallar_con="pac_no_disponible")
        self.usar(malo)
        r = self.pagar("300.00")
        self.assertEqual((r.status_code, r.json()["codigo"], r.json()["motivo"]), (502, "pac_error", "pac_no_disponible"))
        self.assertEqual(ComplementoPago.objects.get().estatus_timbrado, EstatusTimbrado.ERROR)
        self.assertTrue(AuditoriaLog.objects.filter(accion="complemento_pago_error").exists())
        self.usar(cfdi.ProveedorFalso())
        r = self.pagar("300.00")
        self.assertEqual((r.status_code, r.json()["parcialidad"], r.json()["saldo_anterior"]), (201, 1, "900.00"))  # the failed row did not take the balance
        clave = malo.intentos[0].clave_idempotencia
        self.assertTrue(clave.startswith("rep-"))
        self.assertEqual(self.prov.pagos[0].clave_idempotencia, clave)  # the same payment, retried, keeps its key
        self.assertNotEqual(self.pagar("300.00", referencia="OTRA").status_code, 500)
        self.assertNotEqual(self.prov.pagos[1].clave_idempotencia, clave)  # a different payment gets its own

    def test_pending_complement_blocks_the_next_until_it_is_stamped(self):
        self.usar(Pendiente())
        r = self.pagar("300.00")
        self.assertEqual((r.status_code, r.json()["estatus"]), (201, "pendiente"))
        r = self.pagar("100.00")
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "complemento_en_tramite"))
        j = api(self.admin).get(f"/api/facturas/{self.f.pk}/pagos/").json()  # the list asks the PAC and updates it
        self.assertEqual(j["complementos"][0]["estatus"], "timbrada")
        self.f.refresh_from_db()
        self.assertEqual(self.f.rep_uuid_sat, "11111111-2222-3333-4444-555555555555")
        self.assertEqual(self.pagar("100.00").status_code, 201)

    def test_cancelling_a_complement_frees_the_balance_and_unblocks_cancelling_the_invoice(self):
        cid = self.pagar("900.00").json()["id"]
        r = api(self.admin).post(f"/api/facturas/{self.f.pk}/cancelar/", {"motivo": "02"}, format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "tiene_complementos_activos"))
        self.assertEqual(self.pagar("1.00").json()["codigo"], "monto_excede_saldo")
        self.assertEqual(api(self.o.cliente).post(f"/api/complementos/{cid}/cancelar/").status_code, 403)
        r = api(self.admin).post(f"/api/complementos/{cid}/cancelar/")
        self.assertEqual((r.status_code, r.json()["estatus"]), (200, "cancelada"))
        self.assertEqual(self.prov.canceladas[-1][1], "02")
        self.assertEqual(api(self.admin).post(f"/api/complementos/{cid}/cancelar/").status_code, 409)  # twice does nothing
        j = self.pagar("900.00").json()
        self.assertEqual((j["parcialidad"], j["saldo_anterior"]), (1, "900.00"))
        self.assertEqual(AuditoriaLog.objects.filter(accion="complemento_pago_cancelado").count(), 1)

    def test_download_follows_the_invoice_permissions(self):
        cid = self.pagar("100.00").json()["id"]
        self.assertEqual(api(self.o.cliente).get(f"/api/complementos/{cid}/archivo/pdf/").status_code, 200)
        self.assertEqual(api(self.o.cliente).get(f"/api/complementos/{cid}/archivo/exe/").status_code, 400)
        self.assertEqual(api(usuario("z@x.com", RolUsuario.CLIENTE)).get(f"/api/complementos/{cid}/archivo/pdf/").status_code, 403)

    def test_without_a_provider_nothing_is_created(self):
        with mock.patch("apps.billing.cfdi.obtener_proveedor", return_value=None):
            r = self.pagar("100.00")
        self.assertEqual((r.status_code, r.json()["codigo"]), (503, "facturacion_no_configurada"))
        self.assertEqual(ComplementoPago.objects.count(), 0)


def _resp(codigo, cuerpo):
    m = mock.Mock(status_code=codigo, headers={}, content=b"")
    m.json.return_value = cuerpo
    return m


@override_settings(CFDI_PROVEEDOR="facturapi", FACTURAPI_API_KEY="sk_test_x", CFDI_EMISOR_CP="64000")
class FacturapiCuerpoTests(TestCase):
    def test_payment_complement_body(self):
        p = cfdi.obtener_proveedor.__wrapped__() if hasattr(cfdi.obtener_proveedor, "__wrapped__") else cfdi.ProveedorFacturapi("sk_test_x", "https://www.facturapi.io/v2")
        s = cfdi.SolicitudRep("c1", cfdi.Receptor("XAXX010101AB1", "Municipio", "64000", "603"), "UUID-1", D("400.00"), 2, D("500.00"), "03", date(2026, 12, 1), D("344.83"), "rep-abc")
        with mock.patch("apps.billing.cfdi.requests.request", return_value=_resp(200, {"id": "inv_p", "uuid": "U-P", "livemode": False})) as rq:
            r = p.timbrar_pago(s)
        self.assertEqual((r.uuid_sat, r.referencia, r.es_prueba), ("U-P", "inv_p", True))
        c = rq.call_args.kwargs["json"]
        self.assertEqual((c["type"], c["idempotency_key"], c["external_id"]), ("P", "rep-abc", "c1"))
        doc = c["complements"][0]["data"][0]
        self.assertEqual((c["complements"][0]["type"], doc["payment_form"], doc["date"]), ("pago", "03", "2026-12-01"))
        self.assertEqual(doc["related_documents"], [{"uuid": "UUID-1", "amount": 400.0, "installment": 2, "last_balance": 500.0, "taxes": [{"base": 344.83, "type": "IVA", "rate": 0.16}]}])
        with mock.patch("apps.billing.cfdi.requests.request", return_value=_resp(202, {"id": "inv_p"})):
            self.assertTrue(p.timbrar_pago(s).pendiente)

    def test_global_invoice_body(self):
        p = cfdi.ProveedorFacturapi("sk_test_x", "https://www.facturapi.io/v2")
        s = cfdi.SolicitudCfdi("f1", cfdi.Receptor("XAXX010101000", "PUBLICO EN GENERAL", "64000", "616", "S01"), "Servicios", D("1500.00"), "PUE", "01",
                               periodo_global=cfdi.PeriodoGlobal("month", "11", 2026), clave_idempotencia="glob-abc")
        with mock.patch("apps.billing.cfdi.requests.request", return_value=_resp(200, {"id": "inv_g", "uuid": "U-G"})) as rq:
            p.timbrar(s)
        c = rq.call_args.kwargs["json"]
        self.assertEqual(c["global"], {"periodicity": "month", "months": "11", "year": 2026})
        self.assertEqual((c["customer"]["tax_id"], c["customer"]["tax_system"], c["use"], c["payment_method"], c["payment_form"]), ("XAXX010101000", "616", "S01", "PUE", "01"))
        self.assertEqual((c["idempotency_key"], c["external_id"]), ("glob-abc", "f1"))
        # a normal invoice carries no `global` block and keeps its own id as the key
        s2 = cfdi.SolicitudCfdi("f2", cfdi.Receptor("ABC010101AB1", "Empresa", "64000", "601"), "Servicio", D("900.00"), "PUE", "04")
        with mock.patch("apps.billing.cfdi.requests.request", return_value=_resp(200, {"id": "inv_n", "uuid": "U-N"})) as rq:
            p.timbrar(s2)
        c = rq.call_args.kwargs["json"]
        self.assertNotIn("global", c)
        self.assertEqual(c["idempotency_key"], "f2")


@override_settings(CFDI_EMISOR_CP="64000")
class GlobalTests(Base):
    def setUp(self):
        super().setUp()
        d = date(2026, 11, 15)
        self.efe = orden(self.m, d, total="500.00", metodo="efectivo", pago="sin_pago")
        self.efe2 = orden(self.m, d, total="300.00", metodo="efectivo", pago="sin_pago")
        self.tar = orden(self.m, d, total="900.00")

    def correr(self, **kw):
        return facturas_globales.generar(NOV, HOY, **kw)

    def test_one_global_invoice_per_payment_form_with_the_sat_fixed_receptor(self):
        r = self.correr()
        self.assertEqual(sorted((g.forma_pago, g.ordenes, g.total, g.resultado) for g in r.grupos), [("01", 2, D("800.00"), "timbrada"), ("04", 1, D("900.00"), "timbrada")])
        self.assertFalse(r.fuera_de_plazo)
        fs = FacturaCfdi.objects.filter(es_global=True)
        self.assertEqual(fs.count(), 2)
        f = fs.get(forma_pago_sat="01")
        self.assertEqual((f.orden_id, f.receptor_rfc, f.receptor_nombre, f.receptor_regimen, f.uso_cfdi, f.receptor_cp), (None, "XAXX010101000", "PUBLICO EN GENERAL", "616", "S01", "64000"))
        self.assertEqual((f.metodo_sat, f.mes_fiscal, f.emisor_rfc, f.estatus_timbrado, f.ordenes.count()), ("PUE", NOV, "GZM8909224P4", "timbrada", 2))
        s = next(x for x in self.prov.timbradas if x.forma_pago == "01")
        self.assertEqual((s.total, s.periodo_global.periodicidad, s.periodo_global.mes, s.periodo_global.anio), (D("800.00"), "month", "11", 2026))
        self.assertEqual(AuditoriaLog.objects.filter(accion="factura_global_timbrada").count(), 2)

    def test_running_it_again_creates_nothing(self):
        self.correr()
        r = self.correr()
        self.assertEqual(r.grupos, [])
        self.assertEqual(FacturaCfdi.objects.filter(es_global=True).count(), 2)
        self.assertEqual(len(self.prov.timbradas), 2)

    def test_what_is_left_out(self):
        d = date(2026, 11, 20)
        orden(self.m, date(2026, 10, 31), total="111.00", metodo="efectivo", pago="sin_pago")  # another month
        orden(self.m, date(2026, 12, 1), total="111.00", metodo="efectivo", pago="sin_pago")  # another month
        orden(self.m, d, total="222.00", metodo="credito_ppd", pago="sin_pago")  # credit: invoiced one by one
        orden(self.m, d, total="222.00", metodo="efectivo", pago="sin_pago", organizacion_cliente=self.m.org)  # organization client
        orden(self.m, d, total="222.00", pago="preautorizado")  # card not captured
        orden(self.m, d, total="222.00", metodo="efectivo", pago="sin_pago", estatus="cancelada")
        propia = orden(self.m, d, total="222.00", metodo="efectivo", pago="sin_pago")  # already has its own invoice
        api(propia.cliente).post(f"/api/ordenes/{propia.pk}/factura/", DATOS, format="json")
        orden(self.m, d, total="400.00", pago="capturado", monto_reembolsado=D("50.00"))  # refunded: someone reviews it
        r = self.correr()
        self.assertEqual(sorted((g.forma_pago, g.ordenes, g.total) for g in r.grupos), [("01", 2, D("800.00")), ("04", 1, D("900.00"))])
        self.assertEqual(r.en_revision, 1)

    def test_a_failed_stamp_is_retried_with_the_same_key_and_no_order_is_lost(self):
        malo = cfdi.ProveedorFalso(fallar_con="pac_no_disponible")
        self.usar(malo)
        r = self.correr()
        self.assertEqual({g.resultado for g in r.grupos}, {"error"})
        self.assertEqual(FacturaCfdi.objects.filter(es_global=True, estatus_timbrado="error").count(), 2)
        self.assertTrue(AuditoriaLog.objects.filter(accion="factura_global_error").exists())
        self.usar(cfdi.ProveedorFalso())
        r = self.correr()
        self.assertEqual({g.resultado for g in r.grupos}, {"timbrada"})
        self.assertEqual(FacturaCfdi.objects.filter(es_global=True, estatus_timbrado="timbrada").count(), 2)
        claves = sorted(s.clave_idempotencia for s in self.prov.timbradas)
        self.assertTrue(all(c.startswith("glob-") for c in claves))
        self.assertEqual(sorted(s.clave_idempotencia for s in malo.intentos), claves)  # same orders, same key: the PAC cannot stamp twice
        self.assertEqual(self.correr().grupos, [])

    def test_a_pending_global_invoice_covers_its_orders_until_it_is_cancelled(self):
        self.usar(Pendiente())
        self.correr()
        self.assertEqual(FacturaCfdi.objects.filter(es_global=True, estatus_timbrado="pendiente").count(), 2)
        self.usar(cfdi.ProveedorFalso())
        self.assertEqual(self.correr().grupos, [])  # pending still covers them, nothing is stamped twice
        FacturaCfdi.objects.filter(es_global=True).update(estatus_timbrado="timbrada")
        f = FacturaCfdi.objects.get(es_global=True, forma_pago_sat="04")
        r = api(self.admin).post(f"/api/facturas/{f.pk}/cancelar/", {"motivo": "02"}, format="json")
        self.assertEqual((r.status_code, r.json()["estatus"]), (200, "cancelada"))
        r = self.correr()
        self.assertEqual([(g.forma_pago, g.ordenes) for g in r.grupos], [("04", 1)])  # only the freed orders come back

    def test_a_covered_order_cannot_also_be_invoiced_alone(self):
        self.correr()
        r = api(self.efe.cliente).post(f"/api/ordenes/{self.efe.pk}/factura/", DATOS, format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "ya_en_factura_global"))

    def test_simulation_changes_nothing(self):
        r = self.correr(simular=True)
        self.assertEqual(sorted((g.forma_pago, g.ordenes, g.resultado) for g in r.grupos), [("01", 2, "simulado"), ("04", 1, "simulado")])
        self.assertEqual((FacturaCfdi.objects.count(), self.prov.timbradas), (0, []))

    def test_month_rules(self):
        with self.assertRaises(facturas_globales.ErrorGlobal) as e:
            facturas_globales.generar(NOV, date(2026, 11, 30))
        self.assertEqual(e.exception.codigo, "mes_no_cerrado")
        with self.assertRaises(facturas_globales.ErrorGlobal) as e:
            facturas_globales.generar("2026-13", HOY)
        self.assertEqual(e.exception.codigo, "mes_invalido")
        self.assertEqual(facturas_globales.mes_anterior(date(2027, 1, 1)), "2026-12")
        self.assertEqual(facturas_globales.mes_anterior(date(2026, 12, 1)), NOV)
        self.assertTrue(facturas_globales.generar(NOV, date(2026, 12, 3), simular=True).fuera_de_plazo)  # the 24-hour window passed

    @override_settings(CFDI_EMISOR_CP="")
    def test_without_the_issuers_postal_code_nothing_is_stamped(self):
        with self.assertRaises(facturas_globales.ErrorGlobal) as e:
            self.correr()
        self.assertEqual(e.exception.codigo, "emisor_cp_no_configurado")
        self.assertEqual(FacturaCfdi.objects.count(), 0)

    def test_without_a_provider_nothing_is_stamped(self):
        with mock.patch("apps.billing.cfdi.obtener_proveedor", return_value=None), self.assertRaises(facturas_globales.ErrorGlobal) as e:
            self.correr()
        self.assertEqual(e.exception.codigo, "facturacion_no_configurada")

    def test_command(self):
        out = StringIO()
        call_command("generar_factura_global", "--mes", NOV, "--fecha", "2026-12-01", "--simular", stdout=out)
        self.assertIn("forma 01: simulado, ordenes 2, total 800.00", out.getvalue())
        self.assertEqual(FacturaCfdi.objects.count(), 0)
        call_command("generar_factura_global", "--fecha", "2026-12-01", stdout=out)
        self.assertEqual(FacturaCfdi.objects.filter(es_global=True).count(), 2)
        out = StringIO()
        call_command("generar_factura_global", "--fecha", "2026-12-01", stdout=out)
        self.assertIn("Nada que facturar", out.getvalue())
        with self.assertRaises(CommandError):
            call_command("generar_factura_global", "--mes", NOV, "--fecha", "2026-11-30")

    def test_endpoint_dry_run_by_default_and_staff_only(self):
        mes = {"mes": NOV}
        with mock.patch("apps.billing.facturas_globales.timezone.localdate", return_value=HOY):
            self.assertEqual(api(self.efe.cliente).post("/api/central/facturas-globales/", mes, format="json").status_code, 403)
            r = api(self.admin).post("/api/central/facturas-globales/", mes, format="json")
            self.assertEqual((r.status_code, r.json()["simulacion"], FacturaCfdi.objects.count()), (200, True, 0))
            r = api(self.admin).post("/api/central/facturas-globales/", {**mes, "simular": False}, format="json")
            self.assertEqual((r.status_code, [g["resultado"] for g in r.json()["grupos"]]), (200, ["timbrada", "timbrada"]))
            self.assertTrue(AuditoriaLog.objects.filter(accion="factura_global_generada").exists())
            self.assertEqual(api(self.admin).post("/api/central/facturas-globales/", {"mes": "2026-13"}, format="json").status_code, 400)
        j = api(self.admin).get(f"/api/central/facturas-globales/?mes={NOV}").json()
        self.assertEqual((len(j), j[0]["es_global"], sorted(x["ordenes"] for x in j)), (2, True, [1, 2]))
        self.assertEqual(api(self.efe.cliente).get("/api/central/facturas-globales/").status_code, 403)

    def test_global_files_are_for_staff_only(self):
        self.correr()
        f = FacturaCfdi.objects.filter(es_global=True).first()
        self.assertEqual(api(self.efe.cliente).get(f"/api/facturas/{f.pk}/archivo/pdf/").status_code, 403)
        self.assertEqual(api(self.efe.cliente).post(f"/api/facturas/{f.pk}/actualizar/").status_code, 403)
        self.assertEqual(api(self.admin).get(f"/api/facturas/{f.pk}/archivo/pdf/").status_code, 200)
