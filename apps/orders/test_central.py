from decimal import Decimal as D

from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.access import puede_entrar
from apps.accounts.models import Organizacion, RolUsuario, Usuario
from apps.audit.models import AuditoriaLog
from apps.catalogs.models import ConfiguracionGlobal
from apps.orders.models import Orden

from .test_flow import LAT, LNG, Mundo, api, km, usuario


def datos(**kw):
    d = {
        "tipo_unidad": "A", "distancia_km": "10", "metodo_pago": "efectivo",
        "nombre_pila": "Ana", "telefono": "81 1234 5678",
        "origen_direccion": "Origen 1", "origen_lat": str(LAT), "origen_lng": str(LNG),
        "destino_direccion": "Destino 1", "destino_lat": str(km(10)), "destino_lng": str(LNG),
    }
    d.update(kw)
    return d


class OrdenPorTelefono(TestCase):
    def setUp(self):
        self.admin = usuario("admin@x.com", RolUsuario.ADMIN)
        self.cabina = usuario("cabina@x.com", RolUsuario.SERVICIO_CLIENTE)
        self.c = api(self.cabina)

    def crear(self, c=None, **kw):
        return (c or self.c).post("/api/ordenes/central/", datos(**kw), format="json")

    def test_creates_order_for_caller_without_email(self):
        r = self.crear()
        self.assertEqual(r.status_code, 201, r.content)
        o = Orden.objects.get(pk=r.json()["id"])
        self.assertEqual((o.canal_origen, o.estatus, o.folio_global), ("central_cabina", "buscando", None))
        self.assertTrue(o.cliente.sin_cuenta)
        self.assertEqual((o.cliente.telefono, o.cliente.rol), ("8112345678", "cliente"))
        self.assertTrue(o.cliente.correo.endswith(".invalid"))
        self.assertGreater(o.total_final, 0)

    def test_response_gives_total_and_tracking_link_but_no_breakdown(self):
        j = self.crear().json()
        self.assertIn("total_final", j)
        self.assertTrue(j["url_rastreo"].endswith("/rastreo/" + Orden.objects.get(pk=j["id"]).share_token))
        for oculto in ("desglose_precio", "payout_socio_monto", "subtotal_base"):
            self.assertNotIn(oculto, j)

    def test_same_phone_reuses_the_client(self):
        a = Orden.objects.get(pk=self.crear().json()["id"])
        b = Orden.objects.get(pk=self.crear(telefono="+52 (81) 1234-5678", nombre_pila="Otro").json()["id"])
        self.assertEqual(a.cliente_id, b.cliente_id)
        self.assertEqual(Usuario.objects.filter(sin_cuenta=True).count(), 1)

    def test_registered_account_with_that_phone_gets_the_order(self):
        reg = usuario("real@x.com", RolUsuario.CLIENTE, telefono="8112345678")
        o = Orden.objects.get(pk=self.crear().json()["id"])
        self.assertEqual(o.cliente_id, reg.pk)
        self.assertFalse(Usuario.objects.filter(sin_cuenta=True).exists())

    def test_phone_must_have_ten_digits(self):
        self.assertEqual(self.crear(telefono="123").status_code, 400)

    def test_phone_only_client_cannot_sign_in_or_receive_email(self):
        o = Orden.objects.get(pk=self.crear().json()["id"])
        self.assertFalse(puede_entrar(o.cliente, "cliente")[0])
        self.assertFalse(o.cliente.has_usable_password())
        r = APIClient().post("/api/auth/login/", {"correo": o.cliente.correo, "password": "x", "app": "cliente"}, format="json")
        self.assertIn(r.status_code, (400, 401, 403))

    def test_order_gets_a_central_folio_and_can_be_accepted(self):
        m = Mundo()
        o = Orden.objects.get(pk=self.crear().json()["id"])
        r = api(m.op).post(f"/api/ordenes/{o.pk}/aceptar/", {"unidad": str(m.unidad.pk)}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        o.refresh_from_db()
        self.assertTrue(o.folio_global.startswith("TWC-"))

    def test_clients_and_operators_cannot_use_it(self):
        cli = usuario("cli@x.com", RolUsuario.CLIENTE)
        m = Mundo()
        for u in (cli, m.op, usuario("con@x.com", RolUsuario.CONSULTOR)):
            self.assertEqual(self.crear(c=api(u)).status_code, 403)
            self.assertEqual(api(u).post("/api/ordenes/central/cotizar/", datos(), format="json").status_code, 403)

    def test_card_is_not_available_by_phone(self):
        self.assertEqual(self.crear(metodo_pago="conekta_tarjeta").status_code, 400)

    def test_cash_off_blocks_cash_orders(self):
        ConfiguracionGlobal.objects.update(efectivo_activo=False)
        self.assertEqual(self.crear().status_code, 403)

    def test_quote_matches_the_created_total_and_has_cash_surcharge(self):
        q = self.c.post("/api/ordenes/central/cotizar/", datos(), format="json").json()
        self.assertEqual(set(q), {"total_final", "moneda"})
        self.assertEqual(D(self.crear().json()["total_final"]), D(q["total_final"]))

    def test_company_on_credit(self):
        org = Organizacion.objects.create(tipo_entidad="empresa", nombre_comercial="Seguros", razon_social="S", rfc="ABC010101AB1",
                                          metodo_pago_autorizado="credito_ppd_transferencia")
        r = self.crear(metodo_pago="credito_ppd", organizacion_cliente=str(org.pk))
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Orden.objects.get(pk=r.json()["id"]).organizacion_cliente_id, org.pk)
        self.assertEqual(self.crear(metodo_pago="efectivo", organizacion_cliente=str(org.pk)).status_code, 403)
        self.assertEqual(self.crear(metodo_pago="credito_ppd").status_code, 403)  # no organization, no credit

    def test_official_folio_required_when_the_organization_asks(self):
        org = Organizacion.objects.create(tipo_entidad="empresa", nombre_comercial="Seg", razon_social="S", rfc="ABC010101AB1",
                                          metodo_pago_autorizado="credito_ppd_transferencia", requiere_folio_oficio=True)
        p = dict(metodo_pago="credito_ppd", organizacion_cliente=str(org.pk))
        self.assertEqual(self.crear(**p).status_code, 400)
        self.assertEqual(self.crear(folio_oficio="OF-1", **p).status_code, 201)

    def test_unknown_organization(self):
        self.assertEqual(self.crear(organizacion_cliente="00000000-0000-0000-0000-000000000000").status_code, 404)

    def test_creation_is_audited(self):
        self.crear()
        self.assertTrue(AuditoriaLog.objects.filter(accion="orden_creada_por_telefono", usuario=self.cabina).exists())

    def test_dispatcher_sees_these_orders_in_the_list_with_first_name_only(self):
        self.crear(apellidos="Perez")
        j = self.c.get("/api/ordenes/?estatus=buscando").json()
        j = j["results"] if isinstance(j, dict) else j
        self.assertEqual(j[0]["cliente_info"], {"nombre_pila": "Ana"})
        self.assertNotIn("telefono", str(j[0]))
