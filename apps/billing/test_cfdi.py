from datetime import date
from unittest import mock

from django.test import TestCase, override_settings

from apps.accounts.models import RolUsuario
from apps.audit.models import AuditoriaLog
from apps.billing import cfdi
from apps.billing.models import EstatusTimbrado, FacturaCfdi
from apps.billing.test_payouts import orden
from apps.orders.test_flow import Mundo, api, usuario

DATOS = {"rfc": "XAXX010101AB1", "razon_social": "Empresa Prueba", "codigo_postal": "64000", "regimen_fiscal": "601"}


class Base(TestCase):
    def setUp(self):
        self.m = Mundo()
        self.o = orden(self.m, date(2026, 12, 8))
        self.cli = self.o.cliente
        self.admin = usuario("a@x.com", RolUsuario.ADMIN)

    def pedir(self, u=None, datos=None, o=None):
        return api(u or self.cli).post(f"/api/ordenes/{(o or self.o).pk}/factura/", datos or DATOS, format="json")


@override_settings(CFDI_PROVEEDOR="falso")
class FacturarTests(Base):
    def test_client_gets_an_invoice_with_the_test_provider(self):
        r = self.pedir()
        self.assertEqual(r.status_code, 201, r.content)
        j = r.json()
        self.assertEqual((j["estatus"], j["es_prueba"], j["metodo_sat"], j["forma_pago_sat"], j["mes_fiscal"]), ("timbrada", True, "PUE", "04", "2026-12"))
        f = FacturaCfdi.objects.get()
        self.assertEqual((f.receptor_rfc, f.uso_cfdi, f.uuid_sat != ""), ("XAXX010101AB1", "G03", True))
        self.assertTrue(AuditoriaLog.objects.filter(accion="factura_timbrada").exists())

    def test_cash_is_pue_01_and_credit_is_ppd_99(self):
        efectivo = orden(self.m, date(2026, 12, 8), metodo="efectivo", pago="sin_pago")
        self.assertEqual(self.pedir(efectivo.cliente, o=efectivo).json()["forma_pago_sat"], "01")
        credito = orden(self.m, date(2026, 12, 8), metodo="credito_ppd", pago="sin_pago")
        j = self.pedir(credito.cliente, o=credito).json()
        self.assertEqual((j["metodo_sat"], j["forma_pago_sat"]), ("PPD", "99"))

    def test_second_request_for_the_same_order_is_refused(self):
        self.assertEqual(self.pedir().status_code, 201)
        r = self.pedir()
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "ya_facturada"))
        self.assertEqual(FacturaCfdi.objects.count(), 1)

    def test_only_the_client_or_staff_can_ask(self):
        otro = usuario("otro@x.com", RolUsuario.CLIENTE)
        self.assertEqual(self.pedir(otro).status_code, 403)
        self.assertEqual(self.pedir(self.admin).status_code, 201)

    def test_unfinished_order_cannot_be_invoiced(self):
        o = orden(self.m, date(2026, 12, 8), estatus="asignada")
        r = self.pedir(o.cliente, o=o)
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "orden_no_facturable"))

    def test_rfc_is_validated_and_required(self):
        r = self.pedir(datos={**DATOS, "rfc": "ESTO-NO-ES"})
        self.assertEqual(r.status_code, 400)
        r = self.pedir(datos={k: v for k, v in DATOS.items() if k != "rfc"})
        self.assertEqual((r.status_code, r.json()["codigo"]), (400, "rfc_requerido"))

    def test_saved_rfc_of_the_client_is_used_when_not_sent(self):
        self.cli.rfc_facturacion = "ABC010101AB1"
        self.cli.save()
        r = self.pedir(datos={k: v for k, v in DATOS.items() if k != "rfc"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(FacturaCfdi.objects.get().receptor_rfc, "ABC010101AB1")

    def test_provider_failure_is_recorded_and_can_be_retried(self):
        with mock.patch("apps.billing.cfdi.obtener_proveedor", return_value=cfdi.ProveedorFalso(fallar_con="pac_no_disponible")):
            r = self.pedir()
        self.assertEqual((r.status_code, r.json()["codigo"], r.json()["motivo"]), (502, "pac_error", "pac_no_disponible"))
        f = FacturaCfdi.objects.get()
        self.assertEqual((f.estatus_timbrado, f.error_pac), (EstatusTimbrado.ERROR, "pac_no_disponible"))
        self.assertEqual(self.pedir().status_code, 201)  # an errored attempt does not block the retry

    def test_cancel_is_admin_only_and_marks_the_invoice(self):
        fid = self.pedir().json()["id"]
        self.assertEqual(api(self.cli).post(f"/api/facturas/{fid}/cancelar/", {}, format="json").status_code, 403)
        r = api(self.admin).post(f"/api/facturas/{fid}/cancelar/", {"motivo": "02"}, format="json")
        self.assertEqual((r.status_code, r.json()["estatus"]), (200, "cancelada"))
        self.assertEqual(self.pedir().status_code, 201)  # a cancelled invoice can be issued again

    def test_listing_and_download(self):
        fid = self.pedir().json()["id"]
        self.assertEqual(len(api(self.cli).get(f"/api/ordenes/{self.o.pk}/facturas/").json()), 1)
        r = api(self.cli).get(f"/api/facturas/{fid}/archivo/pdf/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("SIN VALIDEZ FISCAL", r.content.decode())
        self.assertEqual(api(self.cli).get(f"/api/facturas/{fid}/archivo/exe/").status_code, 400)
        self.assertEqual(api(usuario("z@x.com", RolUsuario.CLIENTE)).get(f"/api/facturas/{fid}/archivo/pdf/").status_code, 403)


class ProveedorTests(Base):
    def test_off_by_default(self):
        r = self.pedir()
        self.assertEqual((r.status_code, r.json()["codigo"]), (503, "facturacion_no_configurada"))
        self.assertEqual(FacturaCfdi.objects.count(), 0)

    @override_settings(CFDI_PROVEEDOR="facturapi", FACTURAPI_API_KEY="")
    def test_facturapi_without_key_counts_as_off(self):
        self.assertIsNone(cfdi.obtener_proveedor())

    @override_settings(CFDI_PROVEEDOR="facturapi", FACTURAPI_API_KEY="sk_test_x")
    def test_facturapi_request_shape_and_errors(self):
        def resp(codigo, cuerpo):
            m = mock.Mock(status_code=codigo, headers={"Content-Type": "application/xml"}, content=b"<x/>")
            m.json.return_value = cuerpo
            return m

        with mock.patch("apps.billing.cfdi.requests.request", return_value=resp(200, {"id": "inv_1", "uuid": "U-1"})) as rq:
            r = self.pedir()
        self.assertEqual(r.status_code, 201)
        args, kw = rq.call_args
        self.assertEqual((args[0], args[1]), ("POST", "https://www.facturapi.io/v2/invoices"))
        self.assertEqual(kw["headers"]["Authorization"], "Bearer sk_test_x")
        cuerpo = kw["json"]
        self.assertEqual(cuerpo["customer"]["tax_id"], "XAXX010101AB1")
        self.assertEqual((cuerpo["use"], cuerpo["payment_form"], cuerpo["payment_method"]), ("G03", "04", "PUE"))
        self.assertEqual(cuerpo["items"][0]["product"]["price"], 900.0)
        self.assertNotIn("sk_test_x", str(cuerpo))
        f = FacturaCfdi.objects.get()
        self.assertEqual((f.uuid_sat, f.pac_referencia, f.es_prueba), ("U-1", "inv_1", False))
        with mock.patch("apps.billing.cfdi.requests.request", return_value=resp(200, {})) as rq:
            self.assertEqual(api(self.cli).get(f"/api/facturas/{f.pk}/archivo/xml/").status_code, 200)
        self.assertEqual(rq.call_args[0][1], "https://www.facturapi.io/v2/invoices/inv_1/xml")
        for codigo, esperado in ((401, "pac_credenciales"), (503, "pac_no_disponible"), (400, "pac_rechazo")):
            with self.assertRaises(cfdi.ErrorProveedor) as cm, mock.patch("apps.billing.cfdi.requests.request", return_value=resp(codigo, {"message": "rfc no existe"})):
                cfdi.ProveedorFacturapi("k", "https://x").timbrar(mock.Mock(receptor=mock.Mock(rfc="A", razon_social="A", regimen_fiscal="601", codigo_postal="1", uso_cfdi="G03", correo=""), descripcion="d", total=1, forma_pago="01", metodo_pago="PUE"))
            self.assertEqual(cm.exception.codigo, esperado)


class ConfiguracionFiscalTests(Base):
    def test_first_row_is_seeded_from_the_environment(self):
        from apps.billing.models import ConfiguracionFiscal
        with override_settings(CFDI_CLAVE_PROD_SERV="81111500", CFDI_CLAVE_UNIDAD="H87", CFDI_PRECIO_INCLUYE_IVA=False):
            c = ConfiguracionFiscal.actual()
        self.assertEqual((c.clave_prod_serv, c.clave_unidad, c.precio_incluye_iva), ("81111500", "H87", False))
        with override_settings(CFDI_CLAVE_PROD_SERV="00000000"):
            self.assertEqual(ConfiguracionFiscal.actual().clave_prod_serv, "81111500")  # only the first row is seeded

    def test_only_the_superuser_can_read_or_change_it(self):
        admin = usuario("admin-fiscal@x.com", RolUsuario.ADMIN)
        for u in (admin, self.cli):
            self.assertEqual(api(u).get("/api/central/fiscal/").status_code, 403)
            self.assertEqual(api(u).patch("/api/central/fiscal/", {"clave_unidad": "E48"}, format="json").status_code, 403)

    def test_superuser_reads_changes_and_it_is_audited(self):
        su = usuario("super-fiscal@x.com", RolUsuario.SUPERUSUARIO)
        r = api(su).get("/api/central/fiscal/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.json()), {"clave_prod_serv", "clave_unidad", "precio_incluye_iva"})
        r = api(su).patch("/api/central/fiscal/", {"clave_prod_serv": "78101803", "clave_unidad": "e48", "precio_incluye_iva": False}, format="json")
        self.assertEqual((r.status_code, r.json()), (200, {"clave_prod_serv": "78101803", "clave_unidad": "E48", "precio_incluye_iva": False}))
        log = AuditoriaLog.objects.get(accion="config_fiscal_modificada")
        self.assertEqual(log.detalle["antes"]["clave_prod_serv"], "78101800")
        self.assertEqual(log.detalle["despues"]["clave_prod_serv"], "78101803")

    def test_same_values_are_not_audited_and_bad_keys_are_refused(self):
        su = usuario("super-fiscal2@x.com", RolUsuario.SUPERUSUARIO)
        api(su).patch("/api/central/fiscal/", {"clave_unidad": "E48"}, format="json")
        self.assertFalse(AuditoriaLog.objects.filter(accion="config_fiscal_modificada").exists())
        for malo in ({"clave_prod_serv": "1234567"}, {"clave_prod_serv": "7810180A"}, {"clave_unidad": "E"}, {"clave_unidad": "E48X"}, {"clave_unidad": "E 8"}):
            self.assertEqual(api(su).patch("/api/central/fiscal/", malo, format="json").status_code, 400, malo)

    @override_settings(CFDI_PROVEEDOR="facturapi", FACTURAPI_API_KEY="sk_test_x")
    def test_the_stamp_request_uses_the_edited_values(self):
        from apps.billing.models import ConfiguracionFiscal
        c = ConfiguracionFiscal.actual()
        c.clave_prod_serv, c.clave_unidad, c.precio_incluye_iva = "78101803", "E49", False
        c.save()
        m = mock.Mock(status_code=200, headers={}, content=b"")
        m.json.return_value = {"id": "inv_2", "uuid": "U-2"}
        with mock.patch("apps.billing.cfdi.requests.request", return_value=m) as rq:
            self.assertEqual(self.pedir().status_code, 201)
        prod = rq.call_args[1]["json"]["items"][0]["product"]
        self.assertEqual((prod["product_key"], prod["unit_key"], prod["tax_included"]), ("78101803", "E49", False))
