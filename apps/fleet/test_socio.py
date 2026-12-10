from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import RolUsuario
from apps.orders.test_flow import Mundo, api, usuario
from apps.billing.test_payouts import orden

from datetime import date


class PortalSocioTests(TestCase):
    def setUp(self):
        self.m = Mundo()
        self.socio = usuario("socio@x.com", RolUsuario.SOCIO_FLOTILLA, organizacion=self.m.org)
        self.otra = Mundo("9")

    def get(self, ruta, u=None):
        return api(u or self.socio).get("/api/socio/" + ruta)

    def test_only_fleet_owners_get_in(self):
        for u in (self.m.op, usuario("a@x.com", RolUsuario.ADMIN)):
            self.assertEqual(self.get("unidades/", u).status_code, 403)
        self.assertEqual(APIClient().get("/api/socio/unidades/").status_code, 401)

    def test_organization(self):
        j = self.get("organizacion/").json()
        self.assertEqual((j["id"], j["nombre_comercial"]), (str(self.m.org.pk), self.m.org.nombre_comercial))

    def test_units_are_its_own_with_position_and_document_warnings(self):
        self.m.unidad.lat, self.m.unidad.lng = "25.674000", "-100.309200"
        self.m.unidad.poliza_vigencia = timezone.localdate() + timedelta(days=5)
        self.m.unidad.save()
        j = self.get("unidades/").json()
        self.assertEqual([u["numero_economico"] for u in j], ["E1"])
        self.assertEqual((j[0]["lat"], j[0]["operador_actual_id"], j[0]["tipo_unidad_clave"]), (25.674, str(self.m.op.pk), "A"))
        self.assertEqual([d["documento"] for d in j[0]["documentos"] if d["estado"] == "por_vencer"], ["poliza"])

    def test_operators_are_its_own_and_include_the_owner(self):
        ids = {o["id"] for o in self.get("operadores/").json()}
        self.assertEqual(ids, {str(self.m.op.pk), str(self.socio.pk)})

    def test_orders_are_its_own_with_the_money_of_the_owner(self):
        o = orden(self.m, date.today(), total="900.00", socio="675.00")
        orden(self.otra, date.today())
        j = self.get("ordenes/").json()
        self.assertEqual([x["id"] for x in j], [str(o.pk)])
        self.assertEqual((j[0]["total_final"], j[0]["payout_socio_monto"], j[0]["estatus"]), (900.0, 675.0, "completada"))

    def test_orders_can_be_narrowed_to_units(self):
        orden(self.m, date.today())
        self.assertEqual(self.get(f"ordenes/?unidades={self.otra.unidad.pk}").json(), [])

    def test_an_owner_without_an_organization_sees_nothing(self):
        sin = usuario("sin@x.com", RolUsuario.SOCIO_FLOTILLA)
        self.assertEqual(self.get("organizacion/", sin).status_code, 404)
        self.assertEqual([self.get(r, sin).json() for r in ("unidades/", "operadores/", "ordenes/")], [[], [], []])
