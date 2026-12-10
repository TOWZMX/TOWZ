import csv
import io
from decimal import Decimal as D

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Organizacion, RolUsuario
from apps.audit.models import AuditoriaLog
from apps.orders.models import ManiobraEvidencia, Orden, OrdenEstatusHistorial
from apps.orders.test_flow import Mundo, api, usuario


def org(nombre, tipo, **kw):
    return Organizacion.objects.create(tipo_entidad=tipo, nombre_comercial=nombre, razon_social=nombre, rfc="ABC010101AB1", **kw)


class PortalTests(TestCase):
    def setUp(self):
        self.m = Mundo()
        self.mty = org("Municipio MTY", "gobierno", municipio_jurisdiccion="Monterrey", requiere_folio_oficio=True)
        self.transito = org("Tránsito MTY", "autoridad", municipio_jurisdiccion="monterrey")
        self.gdl = org("Municipio GDL", "gobierno", municipio_jurisdiccion="Guadalajara")
        self.qualitas = org("Qualitas", "aseguradora", dominios_correo=["@qualitas.com.mx"])
        self.otra = org("Otra Aseguradora", "aseguradora", dominios_correo=["@otra.com", "@", ".com"])
        self.viewer_gob = usuario("gob@mty.gob", RolUsuario.VIEWER_GOBIERNO, organizacion=self.mty, acceso_portal_viewer=True)
        self.viewer_emp = usuario("v@qualitas.com.mx", RolUsuario.VIEWER_EMPRESA, organizacion=self.qualitas, acceso_portal_viewer=True)
        self.n = 0
        self.o_mty = self.orden(self.mty, folio_oficio="OF-1")
        self.o_transito = self.orden(self.transito)
        self.o_gdl = self.orden(self.gdl)
        self.o_qua = self.orden(self.qualitas, cliente_correo="asegurado@qualitas.com.mx", total="1500.00")
        self.o_dom = self.orden(None, cliente_correo="asegurado2@qualitas.com.mx", total="900.00")  # right domain, not the org's order
        self.o_qua_ajeno = self.orden(self.qualitas, cliente_correo="otro@gmail.com")  # the org's order, unauthorized domain
        self.o_otra = self.orden(self.otra, cliente_correo="x@otra.com")
        self.o_particular = self.orden(None, cliente_correo="juan@gmail.com")

    def orden(self, org_cliente, folio_oficio="", cliente_correo=None, total="990.00"):
        self.n += 1
        cli = usuario(cliente_correo or f"c{self.n}@x.com", RolUsuario.CLIENTE, nombre_pila="Ana", apellidos="Pérez", telefono="8112345678")
        o = Orden.objects.create(
            canal_origen="portal_gobierno" if org_cliente and org_cliente.tipo_entidad in ("gobierno", "autoridad") else "app_cliente",
            tipo_unidad_id="A", cliente=cli, organizacion_cliente=org_cliente, operador=self.m.op, unidad=self.m.unidad,
            organizacion_socio=self.m.org, folio_global=f"TWG-261209-{self.n:05d}", folio_oficio=folio_oficio,
            origen_direccion="Origen", destino_direccion="Destino", estatus="completada", total_final=D(total), metodo_pago="credito_ppd",
            payout_socio_monto=D("742.50"), payout_towz_monto=D("227.70"), payout_api_monto=D("19.80"), payout_operador_monto=D("297.00"),
            ts_fin=timezone.now(), conekta_order_id="ord_secreto")
        OrdenEstatusHistorial.objects.create(orden=o, estatus="asignada")
        OrdenEstatusHistorial.objects.create(orden=o, estatus="completada")
        return o

    def folios(self, r):
        return {x["folio"] for x in r.json()["resultados"]}

    def evidencia(self, o):
        f = "https://api.towz.test/api/archivos/abc/"
        return ManiobraEvidencia.objects.create(orden=o, vehiculo_segmento="civil", marca="Nissan", modelo="Versa", placas_vehiculo="ABC123",
                                                color="Rojo", foto_placa_url=f, foto_frente_url=f, foto_izquierdo_url=f, foto_trasero_url=f,
                                                foto_derecho_url=f, firma_cliente_url=f, agente_nombre="Agente Uno")

    # ---- who sees what ----
    def test_government_sees_its_jurisdiction_only(self):
        r = api(self.viewer_gob).get("/api/portal/ordenes/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.folios(r), {self.o_mty.folio_global, self.o_transito.folio_global})
        self.assertEqual(r.json()["total"], 2)

    def test_company_needs_its_organization_and_an_authorized_email_domain(self):
        r = api(self.viewer_emp).get("/api/portal/ordenes/")
        self.assertEqual(self.folios(r), {self.o_qua.folio_global})
        self.assertEqual(r.json()["resumen"], {"servicios_concluidos": 1})

    def test_company_without_a_valid_domain_sees_nothing(self):
        sin = org("Sin dominio", "empresa", dominios_correo=["@", ".com", ""])
        self.orden(sin, cliente_correo="a@sindominio.com")
        v = usuario("v@sindominio.com", RolUsuario.VIEWER_EMPRESA, organizacion=sin, acceso_portal_viewer=True)
        self.assertEqual(api(v).get("/api/portal/ordenes/").json()["total"], 0)

    def test_loose_email_domains_never_match_everyone(self):
        v = usuario("v@otra.com", RolUsuario.VIEWER_EMPRESA, organizacion=self.otra, acceso_portal_viewer=True)
        self.assertEqual(self.folios(api(v).get("/api/portal/ordenes/")), {self.o_otra.folio_global})

    def test_government_without_jurisdiction_sees_nothing(self):
        sin = org("Sin municipio", "gobierno")
        v = usuario("g@x.gob", RolUsuario.VIEWER_GOBIERNO, organizacion=sin, acceso_portal_viewer=True)
        self.assertEqual(api(v).get("/api/portal/ordenes/").json()["total"], 0)

    def test_needs_portal_access_and_an_organization(self):
        self.viewer_emp.acceso_portal_viewer = False
        self.viewer_emp.save()
        self.assertEqual(api(self.viewer_emp).get("/api/portal/ordenes/").status_code, 403)
        sin_org = usuario("so@x.com", RolUsuario.VIEWER_EMPRESA, acceso_portal_viewer=True)
        self.assertEqual(api(sin_org).get("/api/portal/ordenes/").status_code, 403)

    def test_other_roles_are_refused(self):
        for rol in (RolUsuario.CLIENTE, RolUsuario.ADMIN, RolUsuario.OPERADOR):
            self.assertEqual(api(usuario(f"{rol}@x.com", rol)).get("/api/portal/ordenes/").status_code, 403)
        self.assertEqual(api(usuario("an@x.com", RolUsuario.CLIENTE)).get(f"/api/portal/ordenes/{self.o_qua.pk}/").status_code, 403)

    # ---- privacy ----
    def test_no_payouts_no_phone_no_surname_no_card_reference(self):
        self.evidencia(self.o_qua)
        crudo = api(self.viewer_emp).get("/api/portal/ordenes/").content.decode() + api(self.viewer_emp).get(f"/api/portal/ordenes/{self.o_qua.pk}/").content.decode()
        for secreto in ("742.50", "227.70", "19.80", "297.00", "payout", "ord_secreto", "8112345678", "Pérez", "conekta"):
            self.assertNotIn(secreto, crudo)
        # Viewers never see money or the payment method (9 Dec answers).
        for dinero in ("1500.00", "total_final", "metodo_pago", "credito_ppd", "cancelacion_cargo", "importe_concluido"):
            self.assertNotIn(dinero, crudo)

    # ---- dossier ----
    def test_dossier_has_vehicle_photos_signature_and_timeline(self):
        self.evidencia(self.o_qua)
        r = api(self.viewer_emp).get(f"/api/portal/ordenes/{self.o_qua.pk}/")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertEqual(d["cliente"], {"nombre_pila": "Ana"})
        self.assertEqual(d["operador"], {"nombre_pila": "Op1"})
        self.assertEqual(d["evidencia"]["placas_vehiculo"], "ABC123")
        self.assertTrue(d["evidencia"]["firma_cliente_url"])
        self.assertEqual(len(d["evidencia"]["fotos"]), 6)
        self.assertEqual([h["estatus"] for h in d["historial"]], ["asignada", "completada"])
        self.assertEqual(d["unidad"]["placas"], "PL-1")

    def test_dossier_without_evidence_is_null(self):
        self.assertIsNone(api(self.viewer_emp).get(f"/api/portal/ordenes/{self.o_qua.pk}/").json()["evidencia"])

    def test_cannot_open_another_organizations_dossier(self):
        self.assertEqual(api(self.viewer_emp).get(f"/api/portal/ordenes/{self.o_gdl.pk}/").status_code, 404)
        self.assertEqual(api(self.viewer_gob).get(f"/api/portal/ordenes/{self.o_qua.pk}/?folio_oficio=X").status_code, 404)

    def test_government_must_give_the_official_folio_where_required(self):
        c = api(self.viewer_gob)
        r = c.get(f"/api/portal/ordenes/{self.o_mty.pk}/")
        self.assertEqual((r.status_code, r.json()["codigo"]), (400, "folio_oficio_requerido"))
        self.assertEqual(c.get(f"/api/portal/ordenes/{self.o_mty.pk}/?folio_oficio=OF-99").status_code, 200)
        self.assertEqual(c.get("/api/portal/ordenes/exportar/").status_code, 400)
        self.assertEqual(c.get("/api/portal/ordenes/exportar/?folio_oficio=OF-99").status_code, 200)

    def test_every_lookup_is_audited(self):
        self.evidencia(self.o_mty)
        c = api(self.viewer_gob)
        c.get("/api/portal/ordenes/")
        c.get(f"/api/portal/ordenes/{self.o_mty.pk}/?folio_oficio=OF-99")
        c.get("/api/portal/ordenes/exportar/?folio_oficio=OF-99")
        acciones = list(AuditoriaLog.objects.filter(usuario=self.viewer_gob).order_by("id").values_list("accion", flat=True))
        self.assertEqual(acciones, ["portal_listado", "portal_consulta_expediente", "portal_exportacion"])
        exp = AuditoriaLog.objects.get(accion="portal_consulta_expediente")
        self.assertEqual((exp.folio_relacionado, exp.placa_consultada, exp.detalle["folio_oficio"]), (self.o_mty.folio_global, "ABC123", "OF-99"))
        self.assertEqual(exp.usuario_rol, "viewer_gobierno")

    # ---- filters and export ----
    def test_filters(self):
        c = api(self.viewer_emp)
        self.assertEqual(self.folios(c.get(f"/api/portal/ordenes/?q={self.o_qua.folio_global}")), {self.o_qua.folio_global})
        self.assertEqual(c.get("/api/portal/ordenes/?estatus=cancelada").json()["total"], 0)
        self.assertEqual(c.get("/api/portal/ordenes/?estatus=completada").json()["total"], 1)
        self.assertEqual(c.get("/api/portal/ordenes/?desde=2999-01-01").json()["total"], 0)
        self.assertEqual(c.get("/api/portal/ordenes/?limite=1").json()["total"], 1)
        self.assertEqual(len(c.get("/api/portal/ordenes/?limite=1").json()["resultados"]), 1)
        self.assertEqual(c.get("/api/portal/ordenes/?limite=abc").status_code, 400)

    def test_search_by_vehicle_plate(self):
        self.evidencia(self.o_qua)
        self.assertEqual(self.folios(api(self.viewer_emp).get("/api/portal/ordenes/?q=abc123")), {self.o_qua.folio_global})

    def test_csv_export_matches_the_scope_and_neutralizes_formulas(self):
        self.o_qua.origen_direccion = "=HYPERLINK(\"http://x\")"
        self.o_qua.save()
        r = api(self.viewer_emp).get("/api/portal/ordenes/exportar/")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r["Content-Type"].startswith("text/csv"))
        self.assertIn("attachment", r["Content-Disposition"])
        filas = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
        self.assertEqual(filas[0][0], "folio")
        self.assertEqual({f[0] for f in filas[1:]}, {self.o_qua.folio_global})
        for oculta in ("metodo_pago", "total", "cargo_cancelacion"):
            self.assertNotIn(oculta, filas[0])
        orig = next(f for f in filas[1:] if f[0] == self.o_qua.folio_global)[filas[0].index("origen")]
        self.assertTrue(orig.startswith("'="))
        crudo = r.content.decode()
        self.assertNotIn("742.50", crudo)
        self.assertEqual(AuditoriaLog.objects.get(accion="portal_exportacion").detalle["filas"], 1)
