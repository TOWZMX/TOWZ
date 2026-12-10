import threading
from datetime import timedelta
from decimal import Decimal as D

from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Organizacion, RolUsuario, Usuario
from apps.audit.models import AuditoriaLog
from apps.billing.models import MovimientoCuentaCorriente
from apps.catalogs.models import ConfiguracionGlobal, MotivoCancelacion, UnidadTarifa
from apps.fleet.models import EstatusUnidad, UbicacionPing, UnidadFlotilla
from apps.orders.models import Orden

PW = "contraseña-larga-1"
# Plaza Fiesta San Agustín area, Monterrey. 0.009 degrees of latitude is about 1 km.
LAT, LNG = D("25.650000"), D("-100.350000")


def km(n):
    return LAT + D("0.009") * D(str(n))


def usuario(correo, rol, **kw):
    kw.setdefault("correo_verificado", True)
    kw.setdefault("nombre_pila", correo.split("@")[0].title())
    return Usuario.objects.create_user(correo, PW, rol=rol, **kw)


class Mundo:
    """A fleet owner with one operator and one type-A unit parked `distancia` km from the pickup."""

    def __init__(self, sufijo="1", distancia=1, tipo="A", org=None):
        self.org = org or Organizacion.objects.create(tipo_entidad="flotilla", nombre_comercial=f"Flota {sufijo}", razon_social="F", rfc="ABC010101AB1")
        self.op = usuario(f"op{sufijo}@x.com", RolUsuario.OPERADOR, organizacion=self.org)
        self.unidad = UnidadFlotilla.objects.create(
            organizacion=self.org, operador_actual=self.op, numero_economico=f"E{sufijo}", tipo_unidad_id=tipo,
            marca_modelo_anio="Kenworth 2020", placas=f"PL-{sufijo}", estatus_operativo=EstatusUnidad.DISPONIBLE,
            lat=km(distancia), lng=LNG, ultimo_ping_ts=timezone.now() - timedelta(hours=1))


HOST_PRUEBA = "api.towz.test"  # Django's URL validator rejects hosts without a dot, such as the default "testserver"


def cliente_api(correo="cli@x.com", **kw):
    u = usuario(correo, RolUsuario.CLIENTE, **kw)
    c = APIClient(SERVER_NAME=HOST_PRUEBA)
    c.force_authenticate(u)
    return u, c


def api(u):
    c = APIClient(SERVER_NAME=HOST_PRUEBA)
    c.force_authenticate(u)
    return c


def payload(**kw):
    p = {
        "tipo_unidad": "A", "distancia_km": "10", "metodo_pago": "efectivo",
        "origen_direccion": "Origen 1", "origen_lat": str(LAT), "origen_lng": str(LNG),
        "destino_direccion": "Destino 1", "destino_lat": str(km(10)), "destino_lng": str(LNG),
    }
    p.update(kw)
    return p


def pedir(c, **kw):
    if kw.get("metodo_pago") == "conekta_tarjeta":
        kw.setdefault("token_tarjeta", "tok_ok")  # the test gateway approves it and holds the amount
    r = c.post("/api/ordenes/", payload(**kw), format="json")
    assert r.status_code == 201, r.content
    return Orden.objects.get(pk=r.json()["id"])


def png_bytes(lado=40):
    import io

    from PIL import Image

    b = io.BytesIO()
    Image.new("RGB", (lado, lado), (200, 30, 30)).save(b, "PNG")
    return b.getvalue()


def subir_foto(c, orden, proposito="evidencia"):
    """Upload a real (tiny) photo through the API and return its address."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    r = c.post("/api/archivos/", {"archivo": SimpleUploadedFile("f.png", png_bytes(), "image/png"), "proposito": proposito,
                                   "orden": str(orden.pk)}, format="multipart")
    assert r.status_code == 201, r.content
    return r.json()["url"]


def evidencia_ok(c, orden):
    f = subir_foto(c, orden)
    return {"vehiculo_segmento": "civil", "marca": "Nissan", "modelo": "Versa", "placas_vehiculo": "ABC123", "color": "Rojo",
            "foto_placa_url": f, "foto_frente_url": f, "foto_izquierdo_url": f, "foto_trasero_url": f, "foto_derecho_url": f}


class CotizarYCrearTests(TestCase):
    def setUp(self):
        self.u, self.c = cliente_api()

    def test_quote_gives_only_a_total(self):
        r = self.c.post("/api/ordenes/cotizar/", {"tipo_unidad": "A", "distancia_km": "30", "metodo_pago": "conekta_tarjeta"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.json()), {"total_final", "moneda"})

    def test_cash_quote_is_higher_by_the_cash_surcharge(self):
        a = self.c.post("/api/ordenes/cotizar/", {"tipo_unidad": "B", "distancia_km": "20", "metodo_pago": "conekta_tarjeta"}, format="json").json()["total_final"]
        b = self.c.post("/api/ordenes/cotizar/", {"tipo_unidad": "B", "distancia_km": "20", "metodo_pago": "efectivo"}, format="json").json()["total_final"]
        self.assertEqual(D(str(b)), (D(str(a)) * D("1.10")).quantize(D("0.01")))

    def test_distance_cannot_be_below_the_straight_line(self):
        corto = self.c.post("/api/ordenes/cotizar/", dict(tipo_unidad="A", distancia_km="1", metodo_pago="conekta_tarjeta",
                            origen_lat=str(LAT), origen_lng=str(LNG), destino_lat=str(km(30)), destino_lng=str(LNG)), format="json").json()
        honesto = self.c.post("/api/ordenes/cotizar/", dict(tipo_unidad="A", distancia_km="30", metodo_pago="conekta_tarjeta"), format="json").json()
        self.assertGreaterEqual(D(corto["total_final"]), D(honesto["total_final"]) * D("0.95"))

    def test_create_order_starts_searching_without_folio(self):
        o = pedir(self.c)
        self.assertEqual((o.estatus, o.folio_global, o.cliente), ("buscando", None, self.u))
        self.assertGreater(o.total_final, 0)
        self.assertEqual(o.historial.count(), 1)

    def test_client_response_hides_internal_columns(self):
        r = self.c.post("/api/ordenes/", payload(), format="json").json()
        for oculto in ("payout_socio_monto", "payout_towz_monto", "payout_api_monto", "desglose_precio", "subtotal_base", "porcentaje_extra_aplicado"):
            self.assertNotIn(oculto, r)
        self.assertIn("share_token", r)
        self.assertEqual(r["cliente_info"], {"nombre_pila": self.u.nombre_pila})

    def test_cash_can_be_switched_off(self):
        cfg = ConfiguracionGlobal.actual()
        cfg.efectivo_activo = False
        cfg.save()
        self.assertEqual(self.c.post("/api/ordenes/", payload(metodo_pago="efectivo"), format="json").status_code, 403)

    def test_org_payment_method_is_enforced(self):
        org = Organizacion.objects.create(tipo_entidad="aseguradora", nombre_comercial="Aseg", razon_social="A", rfc="ABC010101AB1", metodo_pago_autorizado="credito_ppd_transferencia")
        _, c = cliente_api("corp@x.com", organizacion=org)
        self.assertEqual(c.post("/api/ordenes/", payload(metodo_pago="efectivo"), format="json").status_code, 403)
        self.assertEqual(c.post("/api/ordenes/", payload(metodo_pago="credito_ppd"), format="json").status_code, 201)

    def test_only_clients_create_orders(self):
        m = Mundo()
        self.assertEqual(api(m.op).post("/api/ordenes/", payload(), format="json").status_code, 403)

    def test_missing_coordinates_rejected(self):
        p = payload()
        del p["origen_lat"]
        self.assertEqual(self.c.post("/api/ordenes/", p, format="json").status_code, 400)


class DespachoTests(TestCase):
    def setUp(self):
        self.u, self.c = cliente_api()

    def ofertas(self, op):
        return api(op).get("/api/ordenes/ofertas/").json()

    def test_nearby_unit_sees_the_offer(self):
        m = Mundo(distancia=1)
        o = pedir(self.c)
        r = self.ofertas(m.op)
        self.assertEqual([x["id"] for x in r], [str(o.pk)])
        self.assertEqual(r[0]["unidad"], str(m.unidad.pk))
        for oculto in ("payout_socio_monto", "share_token", "desglose_precio"):
            self.assertNotIn(oculto, r[0])

    def test_offer_shows_what_the_driver_would_earn(self):
        m = Mundo(distancia=1)
        org = m.unidad.organizacion
        org.payout_operador_tipo, org.payout_operador_valor = "porcentaje", 40
        org.save()
        pedir(self.c)
        r = self.ofertas(m.op)[0]
        socio = D(r["total_final"]) * D("0.75")  # default split: 75% to the owner
        self.assertEqual(D(r["payout_operador_estimado"]), (socio * D("0.40")).quantize(D("0.01")))

    def test_rings_expand_with_time(self):
        m = Mundo(distancia=5)
        o = pedir(self.c)
        self.assertEqual(self.ofertas(m.op), [])  # first ring is 2 km
        Orden.objects.filter(pk=o.pk).update(ts_solicitud=timezone.now() - timedelta(seconds=60))  # third ring, 6 km
        self.assertEqual(len(self.ofertas(m.op)), 1)

    def test_beyond_last_ring_never_offered(self):
        m = Mundo(distancia=20)
        o = pedir(self.c)
        Orden.objects.filter(pk=o.pk).update(ts_solicitud=timezone.now() - timedelta(minutes=9))
        self.assertEqual(self.ofertas(m.op), [])

    def test_ring_sizes_are_editable(self):
        cfg = ConfiguracionGlobal.actual()
        cfg.anillos_km = [10]
        cfg.save()
        m = Mundo(distancia=8)
        pedir(self.c)
        self.assertEqual(len(self.ofertas(m.op)), 1)

    def test_wrong_type_unavailable_or_pending_operator_not_offered(self):
        pedir(self.c)
        b = Mundo("b", 1, tipo="B")
        off = Mundo("o", 1)
        off.unidad.estatus_operativo = EstatusUnidad.DESCONECTADO
        off.unidad.save()
        pend = Mundo("p", 1)
        pend.op.pendiente_validacion = True
        pend.op.save()
        for w in (b, off, pend):
            self.assertEqual(self.ofertas(w.op), [], w.op.correo)

    def test_card_orders_are_offered_only_while_the_amount_is_held(self):
        m = Mundo()
        o = pedir(self.c, metodo_pago="conekta_tarjeta")
        self.assertEqual(o.estatus_pago, "preautorizado")
        self.assertEqual(len(self.ofertas(m.op)), 1)
        Orden.objects.filter(pk=o.pk).update(estatus_pago="sin_pago")
        self.assertEqual(self.ofertas(m.op), [])

    def test_suspended_fleet_gets_no_cash_orders_but_card_ones(self):
        m = Mundo()
        m.org.efectivo_suspendido = True
        m.org.save()
        pedir(self.c, metodo_pago="efectivo")
        self.assertEqual(self.ofertas(m.op), [])
        pedir(self.c, metodo_pago="conekta_tarjeta")
        self.assertEqual(len(self.ofertas(m.op)), 1)

    def test_nearest_first(self):
        near, far = Mundo("n", 1), Mundo("f", 1.5, org=None)
        pedir(self.c)
        self.assertLess(D(self.ofertas(near.op)[0]["distancia_a_origen_km"]), D(self.ofertas(far.op)[0]["distancia_a_origen_km"]))

    def test_central_alert_after_three_minutes(self):
        o = pedir(self.c)
        adm = usuario("adm@x.com", RolUsuario.ADMIN)
        get = lambda: api(adm).get(f"/api/ordenes/{o.pk}/").json()
        self.assertFalse(get()["alerta_central"])
        Orden.objects.filter(pk=o.pk).update(ts_solicitud=timezone.now() - timedelta(minutes=3, seconds=5))
        self.assertTrue(get()["alerta_central"])
        self.assertFalse(get()["busqueda_agotada"])
        Orden.objects.filter(pk=o.pk).update(ts_solicitud=timezone.now() - timedelta(minutes=11))
        self.assertTrue(get()["busqueda_agotada"])


class AceptarTests(TestCase):
    def setUp(self):
        self.u, self.c = cliente_api()
        self.m = Mundo()
        self.o = pedir(self.c)

    def aceptar(self, op, unidad, orden=None):
        return api(op).post(f"/api/ordenes/{(orden or self.o).pk}/aceptar/", {"unidad": str(unidad.pk)}, format="json")

    def test_handshake_assigns_folio_unit_and_split(self):
        r = self.aceptar(self.m.op, self.m.unidad)
        self.assertEqual(r.status_code, 200, r.content)
        self.o.refresh_from_db()
        self.m.unidad.refresh_from_db()
        self.assertRegex(self.o.folio_global, r"^TWZ-\d{6}-00001$")
        self.assertEqual((self.o.estatus, self.o.operador, self.o.organizacion_socio), ("asignada", self.m.op, self.m.org))
        self.assertEqual(self.m.unidad.estatus_operativo, "en_ruta_origen")
        self.assertEqual(self.o.payout_socio_monto + self.o.payout_towz_monto + self.o.payout_api_monto, self.o.total_final)
        self.assertEqual(self.o.historial.count(), 2)

    def test_operator_never_sees_client_phone_or_surname(self):
        self.u.apellidos, self.u.telefono = "Pérez", "8112223333"
        self.u.save()
        r = self.aceptar(self.m.op, self.m.unidad).content.decode()
        self.assertNotIn("Pérez", r)
        self.assertNotIn("8112223333", r)

    def test_second_operator_loses(self):
        other = Mundo("2", 1)
        self.assertEqual(self.aceptar(self.m.op, self.m.unidad).status_code, 200)
        r = self.aceptar(other.op, other.unidad)
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "orden_ya_tomada"))

    def test_out_of_range_rejected(self):
        far = Mundo("far", 15)
        r = self.aceptar(far.op, far.unidad)
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "fuera_de_rango"))

    def test_cannot_use_someone_elses_unit(self):
        other = Mundo("2", 1)
        self.assertEqual(self.aceptar(self.m.op, other.unidad).status_code, 403)

    def test_pending_operator_cannot_accept(self):
        self.m.op.pendiente_validacion = True
        self.m.op.save()
        self.assertEqual(self.aceptar(self.m.op, self.m.unidad).json()["codigo"], "operador_no_validado")

    def test_wrong_unit_type(self):
        b = Mundo("b", 1, tipo="B")
        self.assertEqual(self.aceptar(b.op, b.unidad).json()["codigo"], "tipo_de_unidad_incorrecto")

    def test_client_cannot_accept(self):
        self.assertEqual(self.c.post(f"/api/ordenes/{self.o.pk}/aceptar/", {"unidad": str(self.m.unidad.pk)}, format="json").status_code, 403)

    def test_government_client_gets_the_government_prefix(self):
        gob = Organizacion.objects.create(tipo_entidad="gobierno", nombre_comercial="Mun", razon_social="M", rfc="ABC010101AB1",
                                          municipio_jurisdiccion="Monterrey", metodo_pago_autorizado="credito_ppd_transferencia")
        _, cg = cliente_api("gob@x.com", organizacion=gob)
        og = pedir(cg, metodo_pago="credito_ppd")
        self.aceptar(self.m.op, self.m.unidad, og)
        og.refresh_from_db()
        self.assertTrue(og.folio_global.startswith("TWG-"))

    def test_folios_increase_through_the_day(self):
        self.aceptar(self.m.op, self.m.unidad)
        m2 = Mundo("2", 1)
        o2 = pedir(self.c)
        self.aceptar(m2.op, m2.unidad, o2)
        o2.refresh_from_db()
        self.assertTrue(o2.folio_global.endswith("-00002"))

    def test_central_manual_assignment_skips_the_ring(self):
        far = Mundo("far", 25)
        adm = usuario("adm@x.com", RolUsuario.ADMIN)
        r = api(adm).post(f"/api/ordenes/{self.o.pk}/asignar/", {"unidad": str(far.unidad.pk)}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.o.refresh_from_db()
        self.assertEqual(self.o.operador, far.op)
        self.assertTrue(AuditoriaLog.objects.filter(accion="orden_asignada_manual").exists())

    def test_manual_assignment_is_admin_only(self):
        sc = usuario("sc@x.com", RolUsuario.SERVICIO_CLIENTE)
        self.assertEqual(api(sc).post(f"/api/ordenes/{self.o.pk}/asignar/", {"unidad": str(self.m.unidad.pk)}, format="json").status_code, 403)


class CarreraTests(TransactionTestCase):
    """Two operators accept at the same instant: exactly one wins."""

    serialized_rollback = True

    def test_exactly_one_winner(self):
        _, c = cliente_api()
        mundos = [Mundo(str(i), 1) for i in range(4)]
        o = pedir(c)
        resultados = []

        def intento(m):
            try:
                r = api(m.op).post(f"/api/ordenes/{o.pk}/aceptar/", {"unidad": str(m.unidad.pk)}, format="json")
                resultados.append(r.status_code)
            finally:
                connection.close()

        hilos = [threading.Thread(target=intento, args=(m,)) for m in mundos]
        [h.start() for h in hilos]
        [h.join() for h in hilos]
        self.assertEqual(sorted(resultados), [200, 409, 409, 409])
        o.refresh_from_db()
        self.assertEqual(o.estatus, "asignada")
        self.assertEqual(Usuario.objects.filter(ordenes_como_operador=o).count(), 1)


class SoltarTests(TestCase):
    def test_release_returns_to_search_keeps_folio_and_skips_that_operator(self):
        _, c = cliente_api()
        m1, m2 = Mundo("1", 1), Mundo("2", 1)
        o = pedir(c)
        api(m1.op).post(f"/api/ordenes/{o.pk}/aceptar/", {"unidad": str(m1.unidad.pk)}, format="json")
        o.refresh_from_db()
        folio = o.folio_global
        r = api(m1.op).post(f"/api/ordenes/{o.pk}/soltar/")
        self.assertEqual(r.status_code, 200, r.content)
        o.refresh_from_db()
        m1.unidad.refresh_from_db()
        self.assertEqual((o.estatus, o.operador, o.payout_socio_monto), ("buscando", None, None))
        self.assertEqual(m1.unidad.estatus_operativo, "disponible")
        self.assertEqual(api(m1.op).get("/api/ordenes/ofertas/").json(), [])  # excluded
        self.assertEqual(len(api(m2.op).get("/api/ordenes/ofertas/").json()), 1)
        api(m2.op).post(f"/api/ordenes/{o.pk}/aceptar/", {"unidad": str(m2.unidad.pk)}, format="json")
        o.refresh_from_db()
        self.assertEqual((o.folio_global, o.operador), (folio, m2.op))

    def test_cannot_release_after_pickup_or_someone_elses(self):
        _, c = cliente_api()
        m1, m2 = Mundo("1", 1), Mundo("2", 1)
        o = pedir(c)
        api(m1.op).post(f"/api/ordenes/{o.pk}/aceptar/", {"unidad": str(m1.unidad.pk)}, format="json")
        self.assertEqual(api(m2.op).post(f"/api/ordenes/{o.pk}/soltar/").status_code, 403)
        for e in ("en_origen", "maniobra"):
            api(m1.op).post(f"/api/ordenes/{o.pk}/avanzar/", {"estatus": e}, format="json")
        self.assertEqual(api(m1.op).post(f"/api/ordenes/{o.pk}/soltar/").status_code, 409)


class AvanceTests(TestCase):
    def setUp(self):
        self.u, self.c = cliente_api()
        self.m = Mundo()
        self.o = pedir(self.c)
        self.op = api(self.m.op)
        self.op.post(f"/api/ordenes/{self.o.pk}/aceptar/", {"unidad": str(self.m.unidad.pk)}, format="json")

    def avanzar(self, estatus, **kw):
        return self.op.post(f"/api/ordenes/{self.o.pk}/avanzar/", {"estatus": estatus, **kw}, format="json")

    def recorrer_hasta(self, ultimo):
        for e in ("en_origen", "maniobra", "en_traslado", "descenso", "completada"):
            self.assertEqual(self.avanzar(e).status_code, 200, e)
            if e == ultimo:
                break

    def test_skipping_a_step_is_refused(self):
        self.assertEqual(self.avanzar("maniobra").json()["codigo"], "transicion_invalida")

    def test_other_operator_cannot_advance(self):
        other = Mundo("2", 1)
        r = api(other.op).post(f"/api/ordenes/{self.o.pk}/avanzar/", {"estatus": "en_origen"}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_cannot_complete_without_evidence(self):
        self.recorrer_hasta("descenso")
        self.assertEqual(self.avanzar("completada").json()["codigo"], "falta_evidencia")

    def test_evidence_only_after_loading_starts(self):
        r = self.op.put(f"/api/ordenes/{self.o.pk}/evidencia/", evidencia_ok(self.op, self.o), format="json")
        self.assertEqual(r.status_code, 409)

    def test_full_cash_trip_records_what_the_owner_owes(self):
        self.recorrer_hasta("descenso")
        self.assertEqual(self.op.put(f"/api/ordenes/{self.o.pk}/evidencia/", evidencia_ok(self.op, self.o), format="json").status_code, 200)
        self.assertEqual(self.avanzar("completada").status_code, 200)
        self.o.refresh_from_db()
        self.m.unidad.refresh_from_db()
        self.assertEqual((self.o.estatus, self.m.unidad.estatus_operativo), ("completada", "disponible"))
        self.assertIsNotNone(self.o.ts_fin)
        mov = MovimientoCuentaCorriente.objects.get(orden=self.o)
        self.assertEqual(mov.monto, self.o.payout_towz_monto + self.o.payout_api_monto)
        self.assertEqual(mov.organizacion, self.m.org)
        self.assertEqual(self.o.historial.count(), 7)  # buscando, asignada and the five steps

    def test_delivery_point_is_recorded(self):
        self.recorrer_hasta("en_traslado")
        self.avanzar("descenso", lat="25.7", lng="-100.3")
        self.o.refresh_from_db()
        self.assertEqual(self.o.punto_entrega_lat, D("25.7"))

    def test_exceeding_the_credit_limit_suspends_cash_for_that_fleet(self):
        cfg = ConfiguracionGlobal.actual()
        cfg.limite_credito_efectivo = D("1")
        cfg.save()
        self.recorrer_hasta("descenso")
        self.op.put(f"/api/ordenes/{self.o.pk}/evidencia/", evidencia_ok(self.op, self.o), format="json")
        self.avanzar("completada")
        self.m.org.refresh_from_db()
        self.assertTrue(self.m.org.efectivo_suspendido)
        self.assertTrue(AuditoriaLog.objects.filter(accion="efectivo_suspendido_por_limite").exists())
        # a new cash order is no longer offered to that fleet
        pedir(self.c)
        self.assertEqual(api(self.m.op).get("/api/ordenes/ofertas/").json(), [])

    def test_fleet_limit_overrides_the_global_one(self):
        self.m.org.limite_credito_efectivo = D("1000000")
        self.m.org.save()
        cfg = ConfiguracionGlobal.actual()
        cfg.limite_credito_efectivo = D("1")
        cfg.save()
        self.recorrer_hasta("descenso")
        self.op.put(f"/api/ordenes/{self.o.pk}/evidencia/", evidencia_ok(self.op, self.o), format="json")
        self.avanzar("completada")
        self.m.org.refresh_from_db()
        self.assertFalse(self.m.org.efectivo_suspendido)

    def test_card_trip_creates_no_cash_debt(self):
        o2 = pedir(self.c, metodo_pago="conekta_tarjeta")
        m2 = Mundo("2", 1)
        c2 = api(m2.op)
        c2.post(f"/api/ordenes/{o2.pk}/aceptar/", {"unidad": str(m2.unidad.pk)}, format="json")
        for e in ("en_origen", "maniobra", "en_traslado", "descenso"):
            c2.post(f"/api/ordenes/{o2.pk}/avanzar/", {"estatus": e}, format="json")
        c2.put(f"/api/ordenes/{o2.pk}/evidencia/", evidencia_ok(c2, o2), format="json")
        self.assertEqual(c2.post(f"/api/ordenes/{o2.pk}/avanzar/", {"estatus": "completada"}, format="json").status_code, 200)
        self.assertFalse(MovimientoCuentaCorriente.objects.filter(orden=o2).exists())

    def test_rating_once_after_completion(self):
        self.assertEqual(self.c.post(f"/api/ordenes/{self.o.pk}/calificar/", {"estrellas": 5}, format="json").status_code, 409)
        self.recorrer_hasta("descenso")
        self.op.put(f"/api/ordenes/{self.o.pk}/evidencia/", evidencia_ok(self.op, self.o), format="json")
        self.avanzar("completada")
        self.assertEqual(self.c.post(f"/api/ordenes/{self.o.pk}/calificar/", {"estrellas": 5, "comentario": "Excelente"}, format="json").status_code, 200)
        self.assertEqual(self.c.post(f"/api/ordenes/{self.o.pk}/calificar/", {"estrellas": 1}, format="json").json()["codigo"], "ya_calificada")
        self.assertEqual(self.c.post(f"/api/ordenes/{self.o.pk}/calificar/", {"estrellas": 9}, format="json").status_code, 409)


class CancelacionTests(TestCase):
    def setUp(self):
        self.u, self.c = cliente_api()
        self.m = Mundo()
        self.o = pedir(self.c)
        self.op = api(self.m.op)

    def asignar(self, hasta=None):
        self.op.post(f"/api/ordenes/{self.o.pk}/aceptar/", {"unidad": str(self.m.unidad.pk)}, format="json")
        orden = ["en_origen", "maniobra", "en_traslado", "descenso"]
        if hasta and hasta != "asignada":
            for e in orden[: orden.index(hasta) + 1]:
                self.op.post(f"/api/ordenes/{self.o.pk}/avanzar/", {"estatus": e}, format="json")

    def cancelar(self, cliente=None, **kw):
        return (cliente or self.c).post(f"/api/ordenes/{self.o.pk}/cancelar/", kw, format="json")

    def test_free_while_searching(self):
        r = self.cancelar()
        self.assertEqual(r.status_code, 200, r.content)
        self.o.refresh_from_db()
        self.assertEqual((self.o.estatus, self.o.cancelacion_cargo, self.o.cancelado_por), ("cancelada", 0, self.u))

    def test_before_pickup_fee_plus_distance_driven(self):
        self.asignar("asignada")
        t = timezone.now()
        for i, lat in enumerate((km(1), km(0.5), km(0))):  # drove 1 km towards the pickup
            UbicacionPing.objects.create(unidad=self.m.unidad, orden=self.o, lat=lat, lng=LNG, ts_dispositivo=t + timedelta(seconds=i))
        r = self.cancelar()
        self.assertEqual(r.status_code, 200, r.content)
        self.o.refresh_from_db()
        tarifa = UnidadTarifa.objects.get(clave="A")
        self.assertEqual(self.o.cancelacion_regla, "cargo_cancelacion_mas_recorrido")
        self.assertAlmostEqual(float(self.o.cancelacion_cargo), float(tarifa.cancelacion + tarifa.por_km * D("1.0")), delta=0.6)
        self.m.unidad.refresh_from_db()
        self.assertEqual(self.m.unidad.estatus_operativo, "disponible")

    def test_after_loading_the_client_cannot_cancel_from_the_app(self):
        self.asignar("en_traslado")
        r = self.cancelar()
        self.assertEqual((r.status_code, r.json()["codigo"]), (403, "ya_cargado_solo_operador_o_central"))

    def test_operator_cancels_after_pickup_full_charge(self):
        self.asignar("en_traslado")
        r = self.cancelar(self.op)
        self.assertEqual(r.status_code, 200, r.content)
        self.o.refresh_from_db()
        self.assertEqual((self.o.cancelacion_regla, self.o.cancelacion_cargo), ("cobro_completo_entrega_parcial", self.o.total_final))

    def test_operator_must_release_before_pickup_not_cancel(self):
        self.asignar("asignada")
        self.assertEqual(self.cancelar(self.op).json()["codigo"], "usa_soltar_antes_de_recoger")

    def test_central_can_cancel_anytime_and_it_is_audited(self):
        self.asignar("descenso")
        adm = usuario("adm@x.com", RolUsuario.ADMIN)
        self.assertEqual(self.cancelar(api(adm)).status_code, 200)
        self.assertTrue(AuditoriaLog.objects.filter(accion="orden_cancelada_por_central").exists())

    def test_other_client_cannot_cancel(self):
        _, c2 = cliente_api("otro@x.com")
        self.assertEqual(c2.post(f"/api/ordenes/{self.o.pk}/cancelar/", {}, format="json").status_code, 404)

    def test_reason_other_requires_text(self):
        otra = MotivoCancelacion.objects.get(texto="Otra")
        self.assertEqual(self.cancelar(motivo=otra.pk).status_code, 400)
        self.assertEqual(self.cancelar(motivo=otra.pk, razon="Cambié de planes").status_code, 200)

    def test_finished_order_cannot_be_cancelled(self):
        self.cancelar()
        self.assertEqual(self.cancelar().json()["codigo"], "orden_no_cancelable")


class VisibilidadTests(TestCase):
    def setUp(self):
        self.u, self.c = cliente_api()
        self.m = Mundo()
        self.o = pedir(self.c)
        api(self.m.op).post(f"/api/ordenes/{self.o.pk}/aceptar/", {"unidad": str(self.m.unidad.pk)}, format="json")
        self.url = f"/api/ordenes/{self.o.pk}/"

    def test_clients_only_see_their_own_orders(self):
        _, otro = cliente_api("otro@x.com")
        self.assertEqual(otro.get(self.url).status_code, 404)
        self.assertEqual(otro.get("/api/ordenes/").json(), [])
        self.assertEqual(len(self.c.get("/api/ordenes/").json()), 1)

    def test_admin_sees_the_full_split(self):
        adm = usuario("adm@x.com", RolUsuario.ADMIN)
        r = api(adm).get(self.url).json()
        for k in ("payout_socio_monto", "payout_towz_monto", "payout_api_monto", "desglose_precio", "total_final"):
            self.assertIn(k, r)

    def test_restricted_staff_get_no_money_and_no_personal_data(self):
        self.u.apellidos, self.u.telefono = "Pérez", "8112223333"
        self.u.save()
        for rol in (RolUsuario.SERVICIO_CLIENTE, RolUsuario.CONSULTOR):
            r = api(usuario(f"{rol}@x.com", rol)).get(self.url)
            texto = r.content.decode()
            for prohibido in ("total_final", "payout", "subtotal", "desglose", "Pérez", "8112223333", "share_token", "correo"):
                self.assertNotIn(prohibido, texto, f"{rol} ve {prohibido}")
            self.assertIn("placas", texto)

    def test_owner_sees_own_share_not_towz_share(self):
        socio = usuario("socio@x.com", RolUsuario.SOCIO_FLOTILLA, organizacion=self.m.org)
        r = api(socio).get(self.url).json()
        self.assertIn("payout_socio_monto", r)
        self.assertNotIn("payout_towz_monto", r)
        self.assertNotIn("payout_api_monto", r)

    def test_other_fleet_cannot_see_the_order(self):
        otra = Mundo("2", 1)
        socio = usuario("socio2@x.com", RolUsuario.SOCIO_FLOTILLA, organizacion=otra.org)
        self.assertEqual(api(socio).get(self.url).status_code, 404)
        self.assertEqual(api(otra.op).get(self.url).status_code, 404)

    def test_operator_sees_own_pay_but_not_company_split(self):
        r = api(self.m.op).get(self.url).json()
        self.assertIn("payout_operador_monto", r)
        self.assertNotIn("payout_towz_monto", r)

    def test_public_tracking(self):
        self.u.apellidos, self.u.telefono = "Pérez", "8112223333"
        self.u.save()
        self.m.op.apellidos, self.m.op.telefono = "Ramírez", "8119998888"
        self.m.op.save()
        r = APIClient().get(f"/api/rastreo/{self.o.share_token}/")
        self.assertEqual(r.status_code, 200)
        texto = r.content.decode()
        for prohibido in ("Pérez", "8112223333", "Ramírez", "8119998888", "total", "payout", "correo"):
            self.assertNotIn(prohibido, texto)
        self.assertEqual(r.json()["unidad"]["placas"], "PL-1")
        self.assertEqual(APIClient().get("/api/rastreo/no-existe/").status_code, 404)
        self.assertEqual(APIClient().get(f"/api/rastreo/{self.o.folio_global}/").status_code, 404)  # the folio is not the key


class UnidadesTests(TestCase):
    def setUp(self):
        self.m = Mundo()
        self.op = api(self.m.op)

    def lote(self, pings, unidad=None):
        return self.op.post("/api/unidades/ubicacion/", {"unidad": str(unidad or self.m.unidad.pk), "pings": pings}, format="json")

    def ping(self, lat, seg, **kw):
        return {"lat": str(lat), "lng": str(LNG), "ts": (timezone.now() - timedelta(seconds=seg)).isoformat(), **kw}

    def test_offline_batch_updates_position_with_the_newest_fix(self):
        r = self.lote([self.ping(km(3), 10), self.ping(km(2), 30), self.ping(km(1), 50)])
        self.assertEqual((r.status_code, r.json()["recibidos"]), (201, 3))
        self.m.unidad.refresh_from_db()
        self.assertAlmostEqual(float(self.m.unidad.lat), float(km(3)), places=5)  # newest by device time, not by arrival
        self.assertEqual(UbicacionPing.objects.count(), 3)

    def test_late_old_batch_does_not_move_the_unit_backwards(self):
        self.lote([self.ping(km(3), 5)])
        self.lote([self.ping(km(9), 600)])
        self.m.unidad.refresh_from_db()
        self.assertAlmostEqual(float(self.m.unidad.lat), float(km(3)), places=5)

    def test_pings_attach_to_the_active_order(self):
        _, c = cliente_api()
        o = pedir(c)
        self.op.post(f"/api/ordenes/{o.pk}/aceptar/", {"unidad": str(self.m.unidad.pk)}, format="json")
        self.lote([self.ping(km(1), 5)])
        self.assertEqual(o.pings.count(), 1)

    def test_future_timestamps_and_foreign_units_rejected(self):
        self.assertEqual(self.lote([self.ping(km(1), -3600)]).status_code, 400)
        otra = Mundo("2", 1)
        self.assertEqual(self.lote([self.ping(km(1), 5)], otra.unidad.pk).status_code, 403)

    def test_bad_coordinates_rejected(self):
        self.assertEqual(self.lote([self.ping("95.0", 5)]).status_code, 400)

    def test_go_offline_and_online(self):
        r = self.op.post("/api/unidades/estatus/", {"unidad": str(self.m.unidad.pk), "estatus_operativo": "desconectado"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.m.unidad.refresh_from_db()
        self.assertEqual(self.m.unidad.estatus_operativo, "desconectado")
        self.assertEqual(self.op.get("/api/ordenes/ofertas/").json(), [])

    def test_cannot_change_status_during_a_service(self):
        _, c = cliente_api()
        o = pedir(c)
        self.op.post(f"/api/ordenes/{o.pk}/aceptar/", {"unidad": str(self.m.unidad.pk)}, format="json")
        r = self.op.post("/api/unidades/estatus/", {"unidad": str(self.m.unidad.pk), "estatus_operativo": "desconectado"}, format="json")
        self.assertEqual(r.json()["codigo"], "unidad_en_servicio")

    def test_my_units(self):
        self.assertEqual([u["placas"] for u in self.op.get("/api/unidades/mis-unidades/").json()], ["PL-1"])

    def test_clients_cannot_post_locations(self):
        _, c = cliente_api()
        self.assertEqual(c.post("/api/unidades/ubicacion/", {"unidad": str(self.m.unidad.pk), "pings": [self.ping(km(1), 5)]}, format="json").status_code, 403)
