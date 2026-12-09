from decimal import Decimal as D

from django.test import TestCase

from apps.accounts.models import RolUsuario
from apps.billing.models import MovimientoCuentaCorriente, TipoMovimiento
from apps.orders.test_flow import Mundo, api, usuario


class CentralLecturaTests(TestCase):
    def setUp(self):
        self.m = Mundo()
        self.admin = usuario("admin@x.com", RolUsuario.ADMIN)

    def test_central_sees_every_unit_with_position(self):
        r = api(self.admin).get("/api/central/unidades/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()), 1)
        u = r.json()[0]
        self.assertEqual(u["numero_economico"], "E1")
        self.assertEqual(u["organizacion"], "Flota 1")
        self.assertIsNotNone(u["lat"])

    def test_cash_account_shows_balance_and_limit(self):
        MovimientoCuentaCorriente.objects.create(organizacion=self.m.org, tipo=TipoMovimiento.COBRO_EFECTIVO, monto=D("500.00"))
        r = api(self.admin).get("/api/central/cuentas-efectivo/")
        self.assertEqual(r.status_code, 200)
        fila = r.json()[0]
        self.assertEqual(fila["saldo"], "500.00")
        self.assertFalse(fila["efectivo_suspendido"])
        self.assertEqual(len(fila["movimientos"]), 1)

    def test_only_central_staff_can_read(self):
        for rol in (RolUsuario.CLIENTE, RolUsuario.OPERADOR, RolUsuario.SOCIO_FLOTILLA):
            u = usuario(f"{rol}@x.com", rol)
            self.assertEqual(api(u).get("/api/central/unidades/").status_code, 403)
            self.assertEqual(api(u).get("/api/central/cuentas-efectivo/").status_code, 403)
        self.assertEqual(api(usuario("sc@x.com", RolUsuario.SERVICIO_CLIENTE)).get("/api/central/unidades/").status_code, 200)

    def test_requires_login(self):
        from rest_framework.test import APIClient
        self.assertEqual(APIClient().get("/api/central/unidades/").status_code, 401)
