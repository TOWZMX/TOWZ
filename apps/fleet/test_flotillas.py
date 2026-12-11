from django.test import TestCase

from apps.accounts.models import Organizacion, RolUsuario
from apps.audit.models import AuditoriaLog
from apps.fleet.models import UnidadFlotilla
from apps.orders.models import EstatusOrden

from apps.orders.test_flow import Mundo, api, cliente_api, pedir, usuario


class FlotillasCentralTests(TestCase):
    def setUp(self):
        self.m = Mundo("1")
        self.admin = usuario("adm@x.com", RolUsuario.ADMIN)
        self.a = api(self.admin)
        self.nuevo = usuario("nuevo@x.com", RolUsuario.OPERADOR, organizacion=self.m.org)

    def crear_url(self, org=None):
        return f"/api/central/flotillas/{(org or self.m.org).pk}/unidades/"

    def datos(self, **kw):
        return {"numero_economico": "E9", "placas": " ab-123 ", "tipo_unidad": "A", "marca_modelo_anio": "Ford F-450 2022", **kw}

    def test_list_shows_units_and_operators_of_each_fleet(self):
        r = self.a.get("/api/central/flotillas/")
        self.assertEqual(r.status_code, 200)
        f = next(x for x in r.json() if x["id"] == str(self.m.org.pk))
        self.assertEqual(len(f["unidades"]), 1)
        self.assertEqual({o["id"] for o in f["operadores"]}, {str(self.m.op.pk), str(self.nuevo.pk)})
        asignado = next(o for o in f["operadores"] if o["id"] == str(self.m.op.pk))
        self.assertEqual(asignado["unidad_id"], str(self.m.unidad.pk))

    def test_restricted_staff_read_but_cannot_write_and_see_first_names_only(self):
        c = api(usuario("sc@x.com", RolUsuario.SERVICIO_CLIENTE))
        f = next(x for x in c.get("/api/central/flotillas/").json() if x["id"] == str(self.m.org.pk))
        self.assertTrue(all(o["correo"] is None and o["telefono"] is None for o in f["operadores"]))
        self.assertEqual(c.post(self.crear_url(), self.datos(), format="json").status_code, 403)
        self.assertEqual(c.patch(f"/api/central/flotillas/unidades/{self.m.unidad.pk}/", {"activo": False}, format="json").status_code, 403)
        _, cli = cliente_api()
        self.assertEqual(cli.get("/api/central/flotillas/").status_code, 403)

    def test_create_unit_normalizes_plates_and_writes_the_audit_log(self):
        r = self.a.post(self.crear_url(), self.datos(operador=str(self.nuevo.pk), poliza_vigencia="2027-05-01"), format="json")
        self.assertEqual(r.status_code, 201, r.content)
        u = UnidadFlotilla.objects.get(pk=r.json()["id"])
        self.assertEqual((u.placas, u.operador_actual_id, str(u.poliza_vigencia)), ("AB-123", self.nuevo.pk, "2027-05-01"))
        self.assertTrue(AuditoriaLog.objects.filter(accion="unidad_creada", placa_consultada="AB-123").exists())

    def test_repeated_plates_numbers_unknown_types_and_wrong_operators_are_refused(self):
        self.assertEqual(self.a.post(self.crear_url(), self.datos(placas="pl-1"), format="json").json()["codigo"], "placas_repetidas")
        self.assertEqual(self.a.post(self.crear_url(), self.datos(numero_economico="E1"), format="json").json()["codigo"], "numero_economico_repetido")
        self.assertEqual(self.a.post(self.crear_url(), self.datos(tipo_unidad="ZZ"), format="json").status_code, 400)
        otra = Mundo("2")
        self.assertEqual(self.a.post(self.crear_url(), self.datos(operador=str(otra.op.pk)), format="json").json()["codigo"], "operador_no_valido")
        self.assertEqual(self.a.post(self.crear_url(), self.datos(operador=str(self.m.op.pk)), format="json").json()["codigo"], "operador_ya_asignado")
        self.assertEqual(UnidadFlotilla.objects.count(), 2)  # the two units of the two Mundo() fleets

    def test_edit_assigns_and_unassigns_an_operator(self):
        u = self.m.unidad
        url = f"/api/central/flotillas/unidades/{u.pk}/"
        self.assertEqual(self.a.patch(url, {"operador": None}, format="json").status_code, 200)
        u.refresh_from_db()
        self.assertIsNone(u.operador_actual_id)
        r = self.a.patch(url, {"operador": str(self.nuevo.pk), "marca_modelo_anio": "Kenworth 2023"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        u.refresh_from_db()
        self.assertEqual((u.operador_actual_id, u.marca_modelo_anio), (self.nuevo.pk, "Kenworth 2023"))
        self.assertTrue(AuditoriaLog.objects.filter(accion="unidad_modificada", placa_consultada="PL-1").exists())

    def test_an_operator_works_on_one_unit_only(self):
        otra = self.a.post(self.crear_url(), self.datos(), format="json").json()["id"]
        r = self.a.patch(f"/api/central/flotillas/unidades/{otra}/", {"operador": str(self.m.op.pk)}, format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "operador_ya_asignado"))

    def test_a_unit_in_service_cannot_change_operator_or_be_switched_off(self):
        _, c = cliente_api()
        o = pedir(c)
        o.unidad, o.operador, o.estatus, o.folio_global = self.m.unidad, self.m.op, EstatusOrden.EN_TRASLADO, "TWZ-261211-90001"
        o.save()
        url = f"/api/central/flotillas/unidades/{self.m.unidad.pk}/"
        for cuerpo in ({"operador": str(self.nuevo.pk)}, {"operador": None}, {"activo": False}):
            r = self.a.patch(url, cuerpo, format="json")
            self.assertEqual((r.status_code, r.json()["codigo"]), (409, "unidad_en_servicio"), cuerpo)
        self.assertEqual(self.a.patch(url, {"marca_modelo_anio": "Nueva"}, format="json").status_code, 200)

    def test_unknown_fleet_or_unit_is_404_and_switching_off_works_when_idle(self):
        self.assertEqual(self.a.post("/api/central/flotillas/00000000-0000-0000-0000-000000000000/unidades/", self.datos(), format="json").status_code, 404)
        self.assertEqual(self.a.patch("/api/central/flotillas/unidades/00000000-0000-0000-0000-000000000000/", {}, format="json").status_code, 404)
        r = self.a.patch(f"/api/central/flotillas/unidades/{self.m.unidad.pk}/", {"activo": False}, format="json")
        self.assertEqual((r.status_code, r.json()["activo"]), (200, False))
