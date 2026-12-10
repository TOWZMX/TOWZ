from datetime import datetime
from decimal import Decimal as D

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import RolUsuario
from apps.audit.models import AuditoriaLog
from apps.catalogs.models import ConfiguracionGlobal, DiaFestivo, EntradaAgenda, UnidadTarifa, VentanaRecargo
from apps.orders.pricing import calcular_precio
from apps.orders.test_flow import api, usuario


class PanelBase(TestCase):
    def setUp(self):
        self.sup = api(usuario("sup@x.com", RolUsuario.SUPERUSUARIO))
        self.adm = api(usuario("adm@x.com", RolUsuario.ADMIN))


class CostosTests(PanelBase):
    def test_everyone_in_central_reads_but_only_the_superuser_changes(self):
        r = self.adm.get("/api/central/costos/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.json()["A"]), {"banderazo", "por_km", "cargo_minimo", "cancelacion", "maniobra_especial", "hora_espera"})
        self.assertEqual(self.adm.put("/api/central/costos/", {"A": {"por_km": "40"}}, format="json").status_code, 403)
        self.assertEqual(api(usuario("c@x.com", RolUsuario.CLIENTE)).get("/api/central/costos/").status_code, 403)

    def test_a_change_shows_in_the_next_price(self):
        antes = calcular_precio(UnidadTarifa.objects.get(clave="A"), 10, datetime(2026, 12, 9, 11, 0, tzinfo=timezone.get_current_timezone())).total_final
        r = self.sup.put("/api/central/costos/", {"A": {"por_km": "100.00", "cargo_minimo": "0"}}, format="json")
        self.assertEqual((r.status_code, r.json()["A"]["por_km"]), (200, "100.00"))
        despues = calcular_precio(UnidadTarifa.objects.get(clave="A"), 10, datetime(2026, 12, 9, 11, 0, tzinfo=timezone.get_current_timezone())).total_final
        self.assertGreater(despues, antes)
        self.assertTrue(AuditoriaLog.objects.filter(accion="tarifa_modificada").exists())

    def test_bad_values_change_nothing(self):
        antes = self.sup.get("/api/central/costos/").json()
        for cuerpo in ({"A": {"por_km": "-1"}}, {"Z": {"por_km": "1"}}, {"A": {"por_km": "abc"}}, {}, {"A": {"por_km": "5"}, "B": {"banderazo": "-5"}}):
            self.assertEqual(self.sup.put("/api/central/costos/", cuerpo, format="json").status_code, 400, cuerpo)
        self.assertEqual(self.sup.get("/api/central/costos/").json(), antes)


class CondicionesTests(PanelBase):
    def test_read_shape_and_defaults(self):
        j = self.adm.get("/api/central/condiciones/").json()
        self.assertEqual(set(j), {"ventanas", "fin_semana", "festivo", "recargo_efectivo_pct", "payout_dia_semana"})
        self.assertEqual(set(j["fin_semana"]), {"activo", "pct", "inicio", "fin"})
        self.assertTrue(all(set(v) == {"id", "tipo", "desde", "hasta", "pct", "activo"} for v in j["ventanas"]))

    def test_weekend_holiday_and_cash_surcharges_are_editable(self):
        cuerpo = {"fin_semana": {"activo": True, "pct": "15", "inicio": "18:00", "fin": "06:00"}, "festivo": {"activo": False, "pct": "30"}, "recargo_efectivo_pct": "12.5"}
        r = self.sup.put("/api/central/condiciones/", cuerpo, format="json")
        self.assertEqual(r.status_code, 200)
        c = ConfiguracionGlobal.actual()
        self.assertEqual((c.fin_semana_pct, str(c.fin_semana_inicio), c.festivo_activo, c.festivo_pct, c.recargo_efectivo_pct), (D("15"), "18:00:00", False, D("30"), D("12.5")))
        self.assertTrue(AuditoriaLog.objects.filter(accion="condiciones_modificadas").exists())

    def test_windows_are_created_changed_and_removed(self):
        ventanas = self.adm.get("/api/central/condiciones/").json()["ventanas"]
        conservada = dict(ventanas[0], pct="33", activo=False)
        nueva = {"tipo": "pico", "desde": "12:00", "hasta": "14:00", "pct": "10", "activo": True}
        r = self.sup.put("/api/central/condiciones/", {"ventanas": [conservada, nueva]}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(VentanaRecargo.objects.count(), 2)
        v = VentanaRecargo.objects.get(pk=conservada["id"])
        self.assertEqual((v.pct_maximo, v.activo), (D("33"), False))
        self.assertTrue(VentanaRecargo.objects.filter(desde="12:00", hasta="14:00", pct_maximo=D("10")).exists())

    def test_a_new_window_shows_in_the_price(self):
        self.sup.put("/api/central/condiciones/", {"ventanas": [{"tipo": "pico", "desde": "10:00", "hasta": "12:00", "pct": "50", "activo": True}],
                                                  "fin_semana": {"activo": False, "pct": "0", "inicio": "17:00", "fin": "05:00"}}, format="json")
        tarifa = UnidadTarifa.objects.get(clave="A")
        martes_11 = datetime(2026, 12, 8, 11, 0, tzinfo=timezone.get_current_timezone())  # midpoint of the window
        martes_15 = datetime(2026, 12, 8, 15, 0, tzinfo=timezone.get_current_timezone())
        self.assertEqual(calcular_precio(tarifa, 5, martes_11).porcentaje_extra, D("50.00"))
        self.assertEqual(calcular_precio(tarifa, 5, martes_15).porcentaje_extra, D("0.00"))

    def test_invalid_input_is_refused_and_nothing_changes(self):
        antes = self.adm.get("/api/central/condiciones/").json()
        malos = [
            {"ventanas": [{"tipo": "pico", "desde": "10:00", "hasta": "10:00", "pct": "10", "activo": True}]},
            {"ventanas": [{"tipo": "otro", "desde": "10:00", "hasta": "11:00", "pct": "10", "activo": True}]},
            {"ventanas": [{"tipo": "pico", "desde": "10:00", "hasta": "11:00", "pct": "-5", "activo": True}]},
            {"ventanas": [{"tipo": "pico", "desde": "10:00", "hasta": "11:00", "pct": "500", "activo": True}]},
            {"fin_semana": {"activo": True, "pct": "10"}},
            {"recargo_efectivo_pct": "abc"},
        ]
        for m in malos:
            self.assertEqual(self.sup.put("/api/central/condiciones/", m, format="json").status_code, 400, m)
        self.assertEqual(self.adm.get("/api/central/condiciones/").json(), antes)

    def test_an_unknown_window_id_is_refused(self):
        r = self.sup.put("/api/central/condiciones/", {"ventanas": [{"id": "11111111-1111-1111-1111-111111111111", "tipo": "pico", "desde": "10:00", "hasta": "11:00", "pct": "5", "activo": True}]}, format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (404, "ventana_no_existe"))

    def test_only_the_superuser_changes_it(self):
        self.assertEqual(self.adm.put("/api/central/condiciones/", {"recargo_efectivo_pct": "1"}, format="json").status_code, 403)


class FestivosTests(PanelBase):
    def test_add_list_duplicate_and_delete(self):
        r = self.sup.post("/api/central/festivos/", {"fecha": "2027-03-15", "conmemoracion": "Prueba"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertIn("2027-03-15", [f["fecha"] for f in self.adm.get("/api/central/festivos/").json()])
        r2 = self.sup.post("/api/central/festivos/", {"fecha": "2027-03-15", "conmemoracion": "Otra"}, format="json")
        self.assertEqual((r2.status_code, r2.json()["codigo"]), (409, "fecha_ya_registrada"))
        self.assertEqual(self.sup.delete(f"/api/central/festivos/{r.json()['id']}/").status_code, 204)
        self.assertFalse(DiaFestivo.objects.filter(fecha="2027-03-15").exists())
        self.assertEqual(self.sup.delete(f"/api/central/festivos/{r.json()['id']}/").status_code, 404)

    def test_a_holiday_raises_the_price_that_day(self):
        self.sup.post("/api/central/festivos/", {"fecha": "2026-12-09", "conmemoracion": "Prueba"}, format="json")
        self.sup.put("/api/central/condiciones/", {"ventanas": [], "festivo": {"activo": True, "pct": "25"}}, format="json")
        p = calcular_precio(UnidadTarifa.objects.get(clave="A"), 5, datetime(2026, 12, 9, 11, 0, tzinfo=timezone.get_current_timezone()))
        self.assertEqual(p.porcentaje_extra, D("25.00"))

    def test_bad_input_and_permissions(self):
        self.assertEqual(self.sup.post("/api/central/festivos/", {"fecha": "no", "conmemoracion": "x"}, format="json").status_code, 400)
        self.assertEqual(self.sup.post("/api/central/festivos/", {"fecha": "2026-12-26"}, format="json").status_code, 400)
        self.assertEqual(self.adm.post("/api/central/festivos/", {"fecha": "2026-12-26", "conmemoracion": "x"}, format="json").status_code, 403)
        f = DiaFestivo.objects.first() or DiaFestivo.objects.create(fecha="2026-01-01", conmemoracion="Año Nuevo")
        self.assertEqual(self.adm.delete(f"/api/central/festivos/{f.pk}/").status_code, 403)


class AgendaTests(PanelBase):
    def setUp(self):
        super().setUp()
        self.cabina = api(usuario("cab@x.com", RolUsuario.SERVICIO_CLIENTE))

    def test_add_and_list_each_kind_with_its_own_fields(self):
        r = self.adm.post("/api/central/agenda/proveedores/", {"nombre": "Grúas López", "contacto": "8112345678", "extra": {"Unidad": "G-1", "Placas": "ABC123", "Tipo": "b", "CLABE": "002010077777777771"}}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["extra"]["Tipo"], "B")
        self.adm.post("/api/central/agenda/aseguradoras/", {"nombre": "Seguros Norte", "contacto": "8100000000", "extra": {"RFC": "abc010101ab1", "Empresa": "Seguros Norte SA"}}, format="json")
        self.assertEqual([e["nombre"] for e in self.cabina.get("/api/central/agenda/proveedores/").json()], ["Grúas López"])
        self.assertEqual(self.cabina.get("/api/central/agenda/aseguradoras/").json()[0]["extra"]["RFC"], "ABC010101AB1")
        self.assertEqual(self.cabina.get("/api/central/agenda/municipios/").json(), [])

    def test_invalid_entries_are_refused(self):
        casos = [
            ("proveedores", {"nombre": "A", "contacto": "1", "extra": {"CLABE": "123"}}, "clabe_invalida"),
            ("proveedores", {"nombre": "A", "contacto": "1", "extra": {"Tipo": "Z"}}, "tipo_de_grua_invalido"),
            ("proveedores", {"nombre": "A", "contacto": "1", "extra": {"RFC": "ABC010101AB1"}}, "campo_no_permitido"),
            ("aseguradoras", {"nombre": "A", "contacto": "1", "extra": {"RFC": "mal"}}, "rfc_invalido"),
            ("municipios", {"nombre": "  ", "contacto": "1"}, "datos_invalidos"),
            ("municipios", {"nombre": "A", "contacto": ""}, "datos_invalidos"),
            ("municipios", {"nombre": "A", "contacto": "1", "extra": "texto"}, "extra_invalido"),
        ]
        for tipo, cuerpo, codigo in casos:
            r = self.adm.post(f"/api/central/agenda/{tipo}/", cuerpo, format="json")
            self.assertEqual((r.status_code, r.json()["codigo"]), (400, codigo), cuerpo)
        self.assertEqual(EntradaAgenda.objects.count(), 0)

    def test_duplicates_unknown_kinds_and_permissions(self):
        self.adm.post("/api/central/agenda/corralones/", {"nombre": "Corralón Centro", "contacto": "1"}, format="json")
        r = self.adm.post("/api/central/agenda/corralones/", {"nombre": "corralón centro", "contacto": "2"}, format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "ya_existe"))
        self.assertEqual(self.adm.get("/api/central/agenda/otros/").status_code, 404)
        self.assertEqual(self.cabina.post("/api/central/agenda/corralones/", {"nombre": "X", "contacto": "1"}, format="json").status_code, 403)
        self.assertEqual(api(usuario("cli@x.com", RolUsuario.CLIENTE)).get("/api/central/agenda/corralones/").status_code, 403)

    def test_bulk_import_adds_new_skips_existing_and_reports_bad_rows(self):
        self.adm.post("/api/central/agenda/agencias/", {"nombre": "Auto Norte", "contacto": "1"}, format="json")
        filas = [{"nombre": "Auto Norte", "contacto": "9"}, {"nombre": "Auto Sur", "contacto": "2", "extra": {"Marca": "Nissan", "Dirección": "Av. 1"}},
                 {"nombre": "auto sur", "contacto": "3"}, {"nombre": "", "contacto": "4"}, {"nombre": "Auto Este", "contacto": "5", "extra": {"CLABE": "1"}}]
        r = self.adm.post("/api/central/agenda/agencias/importar/", {"filas": filas}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.json()["agregadas"], r.json()["omitidas"]), (1, 2))
        self.assertEqual([(e["fila"], e["codigo"]) for e in r.json()["errores"]], [(4, "datos_invalidos"), (5, "campo_no_permitido")])
        self.assertEqual(EntradaAgenda.objects.filter(tipo="agencias").count(), 2)
        self.assertEqual(self.adm.post("/api/central/agenda/agencias/importar/", {"filas": []}, format="json").status_code, 400)
        self.assertEqual(self.cabina.post("/api/central/agenda/agencias/importar/", {"filas": filas}, format="json").status_code, 403)
        self.assertTrue(AuditoriaLog.objects.filter(accion="agenda_importacion").exists())


class LogsTests(PanelBase):
    def test_superuser_reads_the_trail_newest_first_and_can_filter(self):
        self.sup.post("/api/central/festivos/", {"fecha": "2027-05-05", "conmemoracion": "Prueba"}, format="json")
        self.sup.put("/api/central/costos/", {"A": {"por_km": "41"}}, format="json")
        filas = self.sup.get("/api/central/logs/").json()
        self.assertEqual([f["accion"] for f in filas[:2]], ["tarifa_modificada", "festivo_agregado"])
        self.assertEqual((filas[0]["usuario"], filas[0]["rol"], filas[0]["app"]), ("sup@x.com", "superusuario", "central"))
        solo = self.sup.get("/api/central/logs/?q=festivo").json()
        self.assertTrue(solo and all("festivo" in f["accion"] for f in solo))
        self.assertEqual(len(self.sup.get("/api/central/logs/?limit=1").json()), 1)
        self.assertEqual(len(self.sup.get("/api/central/logs/?limit=abc").json()), len(filas))

    def test_nobody_else_reads_it(self):
        for c in (self.adm, api(usuario("c@x.com", RolUsuario.CLIENTE)), api(usuario("s@x.com", RolUsuario.SERVICIO_CLIENTE))):
            self.assertEqual(c.get("/api/central/logs/").status_code, 403)
