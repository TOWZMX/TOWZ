from datetime import timedelta

from django.test import TestCase
from rest_framework.test import APIClient
from django.utils import timezone

from apps.accounts.models import RolUsuario
from apps.fleet.models import ConfiguracionDocumentos, EstatusUnidad
from apps.orders.test_flow import Mundo, api, cliente_api, pedir, usuario


def hoy():
    return timezone.localdate()


class DocumentosBloqueoTests(TestCase):
    def setUp(self):
        self.m = Mundo()
        self.c = api(self.m.op)
        self.m.unidad.estatus_operativo = EstatusUnidad.DESCONECTADO
        self.m.unidad.save()

    def ponerse_disponible(self):
        return self.c.post("/api/unidades/estatus/", {"unidad": str(self.m.unidad.pk), "estatus_operativo": "disponible"}, format="json")

    def test_no_dates_on_file_does_not_block_by_default(self):
        self.assertEqual(self.ponerse_disponible().status_code, 200)

    def test_expired_license_blocks_going_available(self):
        self.m.op.licencia_vigencia = hoy() - timedelta(days=1)
        self.m.op.save()
        r = self.ponerse_disponible()
        self.assertEqual((r.status_code, r.json()["codigo"]), (403, "documentos_vencidos"))
        self.assertEqual(r.json()["documentos"][0]["documento"], "licencia")

    def test_license_valid_through_its_expiry_date(self):
        self.m.op.licencia_vigencia = hoy()
        self.m.op.save()
        self.assertEqual(self.ponerse_disponible().status_code, 200)

    def test_expired_unit_documents_block(self):
        for campo, clave in (("poliza_vigencia", "poliza"), ("tarjeta_circulacion_vigencia", "tarjeta_circulacion")):
            setattr(self.m.unidad, campo, hoy() - timedelta(days=3))
            self.m.unidad.save()
            r = self.ponerse_disponible()
            self.assertEqual((r.status_code, r.json()["documentos"][0]["documento"]), (403, clave))
            setattr(self.m.unidad, campo, hoy() + timedelta(days=200))
            self.m.unidad.save()

    def test_missing_date_blocks_only_when_required(self):
        cfg = ConfiguracionDocumentos.actual()
        cfg.exigir_fecha = True
        cfg.save()
        self.assertEqual(self.ponerse_disponible().status_code, 403)
        cfg.exigir_fecha = False
        cfg.save()
        self.assertEqual(self.ponerse_disponible().status_code, 200)

    def test_master_switch_and_per_document_switch(self):
        self.m.op.licencia_vigencia = hoy() - timedelta(days=10)
        self.m.op.save()
        cfg = ConfiguracionDocumentos.actual()
        cfg.revisar_licencia = False
        cfg.save()
        self.assertEqual(self.ponerse_disponible().status_code, 200)
        cfg.revisar_licencia, cfg.bloqueo_activo = True, False
        cfg.save()
        self.assertEqual(self.ponerse_disponible().status_code, 200)

    def test_expired_document_removes_unit_from_rings_and_blocks_accept(self):
        self.m.unidad.estatus_operativo = EstatusUnidad.DISPONIBLE
        self.m.unidad.save()
        _, cc = cliente_api("cli@x.com")
        o = pedir(cc)
        self.assertEqual(len(self.c.get("/api/ordenes/ofertas/").json()), 1)
        self.m.op.licencia_vigencia = hoy() - timedelta(days=1)
        self.m.op.save()
        self.assertEqual(self.c.get("/api/ordenes/ofertas/").json(), [])
        r = self.c.post(f"/api/ordenes/{o.pk}/aceptar/", {"unidad": str(self.m.unidad.pk)}, format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (403, "documentos_vencidos"))
        o.refresh_from_db()
        self.assertEqual(o.estatus, "buscando")
        # once the license is renewed the same order can be accepted
        self.m.op.licencia_vigencia = hoy() + timedelta(days=365)
        self.m.op.save()
        r = self.c.post(f"/api/ordenes/{o.pk}/aceptar/", {"unidad": str(self.m.unidad.pk)}, format="json")
        self.assertEqual(r.status_code, 200)

    def test_admin_can_still_force_assign(self):
        self.m.unidad.estatus_operativo = EstatusUnidad.DISPONIBLE
        self.m.unidad.save()
        self.m.op.licencia_vigencia = hoy() - timedelta(days=1)
        self.m.op.save()
        _, cc = cliente_api("cli@x.com")
        o = pedir(cc)
        admin = usuario("admin@x.com", RolUsuario.ADMIN)
        r = api(admin).post(f"/api/ordenes/{o.pk}/asignar/", {"unidad": str(self.m.unidad.pk)}, format="json")
        self.assertEqual(r.status_code, 200, r.content)

    def test_drive_gets_warnings_with_the_units(self):
        self.m.op.licencia_vigencia = hoy() + timedelta(days=10)
        self.m.unidad.poliza_vigencia = hoy() + timedelta(days=400)
        self.m.op.save()
        self.m.unidad.save()
        u = self.c.get("/api/unidades/mis-unidades/").json()[0]
        self.assertFalse(u["bloqueada_por_documentos"])
        self.assertEqual([(d["documento"], d["estado"], d["dias"]) for d in u["documentos"] if d["estado"] != "sin_fecha"], [("licencia", "por_vencer", 10)])
        self.m.op.licencia_vigencia = hoy() - timedelta(days=2)
        self.m.op.save()
        u = self.c.get("/api/unidades/mis-unidades/").json()[0]
        self.assertTrue(u["bloqueada_por_documentos"])
        self.assertEqual(u["documentos"][0]["estado"], "vencido")

    def test_warning_window_is_editable(self):
        self.m.op.licencia_vigencia = hoy() + timedelta(days=45)
        self.m.op.save()
        self.assertEqual([d["documento"] for d in self.c.get("/api/unidades/mis-unidades/").json()[0]["documentos"] if d["estado"] == "por_vencer"], [])
        cfg = ConfiguracionDocumentos.actual()
        cfg.aviso_dias = 60
        cfg.save()
        self.assertEqual([d["documento"] for d in self.c.get("/api/unidades/mis-unidades/").json()[0]["documentos"] if d["estado"] == "por_vencer"], ["licencia"])


class CentralDocumentosTests(TestCase):
    def setUp(self):
        self.m = Mundo()
        self.admin = usuario("admin@x.com", RolUsuario.ADMIN)
        self.m.op.apellidos = "Ramírez"
        self.m.op.licencia_vigencia = hoy() - timedelta(days=5)
        self.m.op.save()
        self.m.unidad.poliza_vigencia = hoy() + timedelta(days=7)
        self.m.unidad.tarjeta_circulacion_vigencia = hoy() + timedelta(days=500)
        self.m.unidad.save()

    def test_lists_expired_and_expiring_worst_first(self):
        r = api(self.admin).get("/api/central/documentos/")
        self.assertEqual(r.status_code, 200)
        d = r.json()["documentos"]
        self.assertEqual([(x["documento"], x["estado"]) for x in d], [("licencia", "vencido"), ("poliza", "por_vencer")])
        self.assertEqual(d[0]["sujeto"], "Op1 Ramírez")
        self.assertEqual(d[1]["sujeto"], "E1 (PL-1)")

    def test_filter_by_state(self):
        r = api(self.admin).get("/api/central/documentos/?estado=vigente").json()["documentos"]
        self.assertEqual([x["documento"] for x in r], ["tarjeta_circulacion"])

    def test_restricted_staff_get_first_name_only(self):
        sc = usuario("sc@x.com", RolUsuario.SERVICIO_CLIENTE)
        d = api(sc).get("/api/central/documentos/").json()["documentos"]
        self.assertEqual(d[0]["sujeto"], "Op1")

    def test_only_staff(self):
        self.assertEqual(api(self.m.op).get("/api/central/documentos/").status_code, 403)


class DocumentosSocioTests(TestCase):
    """A fleet owner sees the document health of its own operators and units, and nobody else's."""

    def setUp(self):
        self.m = Mundo()
        self.socio = usuario("socio@x.com", RolUsuario.SOCIO_FLOTILLA, organizacion=self.m.org)
        self.m.op.apellidos = "Ramírez"
        self.m.op.licencia_vigencia = hoy() - timedelta(days=5)
        self.m.op.save()
        self.m.unidad.poliza_vigencia = hoy() + timedelta(days=7)
        self.m.unidad.tarjeta_circulacion_vigencia = hoy() + timedelta(days=500)
        self.m.unidad.save()
        self.otra = Mundo("9")  # another fleet with its own expired license
        self.otra.op.licencia_vigencia = hoy() - timedelta(days=30)
        self.otra.op.save()

    def get(self, qs="", u=None):
        return api(u or self.socio).get("/api/unidades/documentos-socio/" + qs)

    def test_lists_only_its_own_problems_worst_first(self):
        r = self.get()
        self.assertEqual(r.status_code, 200)
        d = r.json()["documentos"]
        self.assertEqual([(x["documento"], x["estado"]) for x in d], [("licencia", "vencido"), ("poliza", "por_vencer")])
        self.assertEqual({x["sujeto"] for x in d}, {"Op1 Ramírez", "E1 (PL-1)"})

    def test_a_missing_date_is_listed_by_default(self):
        self.m.unidad.tarjeta_circulacion_vigencia = None
        self.m.unidad.save()
        self.assertIn(("tarjeta_circulacion", "sin_fecha"), [(x["documento"], x["estado"]) for x in self.get().json()["documentos"]])

    def test_filter_by_state(self):
        d = self.get("?estado=vigente").json()["documentos"]
        self.assertEqual([x["documento"] for x in d], ["tarjeta_circulacion"])

    def test_only_fleet_owners(self):
        self.assertEqual(self.get(u=self.m.op).status_code, 403)
        self.assertEqual(self.get(u=usuario("adm@x.com", RolUsuario.ADMIN)).status_code, 403)
        self.assertEqual(APIClient().get("/api/unidades/documentos-socio/").status_code, 401)

    def test_an_owner_without_an_organization_sees_nothing(self):
        sin = usuario("sin@x.com", RolUsuario.SOCIO_FLOTILLA)
        self.assertEqual(self.get(u=sin).json()["documentos"], [])
