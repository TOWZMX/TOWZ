from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import RolUsuario
from apps.audit.models import AuditoriaLog
from apps.catalogs.models import VehiculoMaestro
from apps.catalogs.vehiculos import anios_de, cargar, peso_de
from apps.orders.test_flow import api, usuario


class CargaTests(TestCase):
    def test_the_migration_loaded_both_catalogs(self):
        self.assertGreaterEqual(VehiculoMaestro.objects.filter(segmento="civil").count(), 860)
        self.assertGreaterEqual(VehiculoMaestro.objects.filter(segmento="industrial").count(), 220)
        datsun = VehiculoMaestro.objects.get(segmento="civil", marca="Datsun", modelo="Samurai")
        self.assertEqual((datsun.categoria, datsun.anios_disponibles), ("Auto", [1981, 1982, 1983, 1984]))
        kw = VehiculoMaestro.objects.get(segmento="industrial", marca="Kenworth", modelo="T880")
        self.assertEqual((kw.rodaje, float(kw.peso_ton)), ("Ruedas (6x4 / 8x4)", 9.8))

    def test_loading_again_adds_nothing_and_never_overwrites_edits(self):
        v = VehiculoMaestro.objects.get(segmento="civil", marca="Datsun", modelo="Samurai")
        v.activo = False
        v.save()
        antes = VehiculoMaestro.objects.count()
        self.assertEqual(cargar(), 0)
        self.assertEqual(VehiculoMaestro.objects.count(), antes)
        v.refresh_from_db()
        self.assertFalse(v.activo)

    def test_a_missing_row_comes_back_on_the_next_load(self):
        VehiculoMaestro.objects.filter(marca="Datsun", modelo="Samurai").delete()
        self.assertEqual(cargar(), 1)

    def test_parsers(self):
        self.assertEqual(anios_de("1981 – 1984"), [1981, 1982, 1983, 1984])
        self.assertEqual(anios_de("2005-2006"), [2005, 2006])
        self.assertEqual(anios_de("2010"), [2010])
        self.assertEqual(anios_de("Actual"), [])
        self.assertEqual((peso_de("8.8 t"), peso_de("12.5 t (Vacío)"), peso_de(""), peso_de("n/d")), (8.8, 12.5, None, None))


class LecturaTests(TestCase):
    def setUp(self):
        self.cli = api(usuario("c@x.com", RolUsuario.CLIENTE))
        self.staff = api(usuario("s@x.com", RolUsuario.SERVICIO_CLIENTE))

    def test_needs_a_signed_in_user(self):
        self.assertIn(APIClient().get("/api/catalogos/vehiculos/").status_code, (401, 403))

    def test_filters_by_segment_brand_and_text(self):
        civil = self.cli.get("/api/catalogos/vehiculos/?segmento=civil").json()
        self.assertTrue(civil and {v["segmento"] for v in civil} == {"civil"})
        self.assertEqual(self.cli.get("/api/catalogos/vehiculos/?segmento=otro").status_code, 400)
        kw = self.cli.get("/api/catalogos/vehiculos/?segmento=industrial&marca=kenworth").json()
        self.assertTrue(kw and {v["marca"] for v in kw} == {"Kenworth"})
        self.assertIn("T880", {v["modelo"] for v in self.cli.get("/api/catalogos/vehiculos/?q=t880").json()})
        fila = next(v for v in civil if v["modelo"] == "Samurai")
        self.assertEqual((fila["desde"], fila["hasta"], fila["peso_ton"]), (1981, 1984, None))

    def test_deactivated_rows_are_hidden_except_for_staff_who_ask(self):
        VehiculoMaestro.objects.filter(marca="Datsun", modelo="Samurai").update(activo=False)
        url = "/api/catalogos/vehiculos/?q=samurai"
        self.assertEqual(self.cli.get(url).json(), [])
        self.assertEqual(self.cli.get(url + "&todos=1").json(), [])  # a client cannot ask for them
        self.assertEqual([v["activo"] for v in self.staff.get(url + "&todos=1").json()], [False])


class EscrituraTests(TestCase):
    def setUp(self):
        self.adm = api(usuario("a@x.com", RolUsuario.ADMIN))
        self.sup = api(usuario("sup@x.com", RolUsuario.SUPERUSUARIO))
        self.cs = api(usuario("cs@x.com", RolUsuario.SERVICIO_CLIENTE))
        self.cli = api(usuario("c@x.com", RolUsuario.CLIENTE))
        self.nuevo = {"segmento": "civil", "marca": "Zeekr", "modelo": "001", "categoria": "Auto", "desde": 2023, "hasta": 2025}

    def test_admin_and_superuser_add_others_cannot(self):
        r = self.adm.post("/api/central/vehiculos/", self.nuevo, format="json")
        self.assertEqual((r.status_code, r.json()["anios"]), (201, [2023, 2024, 2025]))
        self.assertTrue(AuditoriaLog.objects.filter(accion="vehiculo_agregado").exists())
        for c in (self.cs, self.cli):
            self.assertEqual(c.post("/api/central/vehiculos/", {**self.nuevo, "modelo": "002"}, format="json").status_code, 403)
        self.assertEqual(self.sup.post("/api/central/vehiculos/", {**self.nuevo, "modelo": "003"}, format="json").status_code, 201)

    def test_duplicates_and_bad_data_are_refused(self):
        self.assertEqual(self.adm.post("/api/central/vehiculos/", self.nuevo, format="json").status_code, 201)
        self.assertEqual(self.adm.post("/api/central/vehiculos/", {**self.nuevo, "marca": "ZEEKR", "modelo": "001"}, format="json").status_code, 409)
        for malo in ({**self.nuevo, "segmento": "x"}, {**self.nuevo, "marca": "  "}, {**self.nuevo, "desde": 2030, "hasta": 2020},
                     {**self.nuevo, "modelo": "9", "peso_ton": "-1"}):
            self.assertEqual(self.adm.post("/api/central/vehiculos/", malo, format="json").status_code, 400, malo)

    def test_deactivate_and_edit(self):
        v = VehiculoMaestro.objects.get(segmento="industrial", marca="Kenworth", modelo="T880")
        r = self.adm.patch(f"/api/central/vehiculos/{v.pk}/", {"activo": False, "peso_ton": "10.50"}, format="json")
        self.assertEqual((r.status_code, r.json()["activo"], r.json()["peso_ton"]), (200, False, "10.50"))
        self.assertNotIn("T880", {x["modelo"] for x in self.cli.get("/api/catalogos/vehiculos/?q=t880").json()})
        self.assertEqual(self.adm.patch(f"/api/central/vehiculos/{v.pk}/", {"activo": "no"}, format="json").status_code, 400)
        self.assertEqual(self.adm.patch(f"/api/central/vehiculos/{v.pk}/", {"modelo": " "}, format="json").status_code, 400)
        self.assertEqual(self.cs.patch(f"/api/central/vehiculos/{v.pk}/", {"activo": True}, format="json").status_code, 403)
        self.assertEqual(self.adm.patch("/api/central/vehiculos/00000000-0000-0000-0000-000000000000/", {"activo": True}, format="json").status_code, 404)

    def test_import_adds_skips_and_reports(self):
        filas = [self.nuevo, {**self.nuevo}, {"segmento": "industrial", "marca": "Zoomlion", "modelo": "ZT1", "categoria": "Grúa", "rodaje": "Orugas", "peso_ton": "12.5"},
                 {"segmento": "civil", "marca": "", "modelo": "X"}, "no es una fila",
                 {"segmento": "civil", "marca": "Datsun", "modelo": "Samurai", "categoria": "Auto"}]
        r = self.adm.post("/api/central/vehiculos/importar/", {"filas": filas}, format="json").json()
        self.assertEqual((r["agregados"], r["omitidos"], [e["fila"] for e in r["errores"]]), (2, 2, [4, 5]))
        self.assertEqual(self.adm.post("/api/central/vehiculos/importar/", {"filas": []}, format="json").status_code, 400)
        self.assertEqual(self.cli.post("/api/central/vehiculos/importar/", {"filas": filas}, format="json").status_code, 403)
