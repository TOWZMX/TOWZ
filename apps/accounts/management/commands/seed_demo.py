"""Demo data for rehearsals and screen recordings. Never runs unless DEMO_SEED=true and DEMO_PASSWORD is set."""
import os
from datetime import datetime, time, timedelta
from decimal import Decimal as D

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.accounts.models import Organizacion, RolUsuario, Usuario
from apps.billing.payouts import periodo_para
from apps.catalogs.models import ConfiguracionGlobal
from apps.fleet.models import EstatusUnidad, UnidadFlotilla
from apps.orders.models import EstatusOrden, ManiobraEvidencia, Orden
from apps.orders.pricing import calcular_reparto

CUENTAS = [
    # correo, rol, nombre, apellidos, telefono
    ("cliente@demo.towz", RolUsuario.CLIENTE, "Ana", "Demo", "8112345678"),
    ("socio@demo.towz", RolUsuario.SOCIO_FLOTILLA, "Sergio", "Dueño Demo", "8187654321"),
    ("operador@demo.towz", RolUsuario.OPERADOR, "Omar", "Operador Demo", "8111112222"),
    ("admin@demo.towz", RolUsuario.ADMIN, "Alma", "Admin Demo", "8133334444"),
    ("cabina@demo.towz", RolUsuario.SERVICIO_CLIENTE, "Carla", "Cabina Demo", "8155556666"),
]


# Fake CLABE (valid check digit) so the demo owner can be paid out. Not a real account.
CLABE_DEMO = "002010077777777771"
# Card trips of the last full week, so the weekly payout screen has something to show: (price, owner, TOWZ, API reserve, operator)
VIAJES_SEMANA_PASADA = [
    (D("900.00"), D("675.00"), D("207.00"), D("18.00"), D("270.00")),
    (D("1200.00"), D("900.00"), D("276.00"), D("24.00"), D("360.00")),
    (D("1500.00"), D("1125.00"), D("345.00"), D("30.00"), D("450.00")),
]

# Viewer portal demo (government and company). The company's employee uses its own domain so its orders do not mix with the
# government ones: the portal matches company orders by the client's email domain.
DOMINIO_EMPRESA = "@empresa-demo.towz"
CORREO_GOBIERNO, CORREO_EMPRESA, CORREO_EMPLEADO = "gobierno@demo.towz", "empresa@demo.towz", "compras@empresa-demo.towz"
FOTO_DEMO = "https://placehold.co/960x960/171717/FF6B00/png?text="
# Credit orders of the viewers: (total, plates, brand, model, color, official folio). Credit trips are not paid out weekly.
VIAJES_GOBIERNO = [
    (D("990.00"), "NLD-123-A", "Nissan", "Versa", "Blanco", "OFICIO-DEMO-001"),
    (D("1250.00"), "NLD-456-B", "Chevrolet", "Aveo", "Gris", "OFICIO-DEMO-002"),
    (D("890.00"), "NLD-789-C", "Volkswagen", "Vento", "Rojo", "OFICIO-DEMO-003"),
]
VIAJES_EMPRESA = [
    (D("1100.00"), "EMP-101-A", "Toyota", "Hilux", "Blanco", ""),
    (D("950.00"), "EMP-202-B", "Ford", "Transit", "Azul", ""),
]
DIAS_POLIZA_POR_VENCER = 10  # the demo unit's policy: inside the 30-day warning window, still allowed to go available

AVATAR_DEMO = "https://ui-avatars.com/api/?name=Demo+TOWZ&background=FF6B00&color=0a0a0a&size=256"


class Command(BaseCommand):
    help = (
        "Create demo accounts (client, fleet owner, operator, admin, call center), one fleet and one unit parked near Monterrey's center. "
        "Needs DEMO_SEED=true and DEMO_PASSWORD (a strong password). Safe to run again. Do NOT use in production."
    )

    def add_arguments(self, p):
        p.add_argument("--lat", type=float, default=25.6740)
        p.add_argument("--lng", type=float, default=-100.3092)

    def handle(self, *args, **o):
        if os.environ.get("DEMO_SEED", "").lower() != "true":
            raise CommandError("seed_demo solo corre con DEMO_SEED=true (datos de demostración, nunca en producción).")
        password = os.environ.get("DEMO_PASSWORD", "")
        try:
            validate_password(password)
        except ValidationError as e:
            raise CommandError("DEMO_PASSWORD no es válida: " + " ".join(e.messages))
        org, _ = Organizacion.objects.get_or_create(
            nombre_comercial="Grúas Demo MTY", defaults=dict(tipo_entidad="flotilla", razon_social="Grúas Demo SA de CV", rfc="GDM010101AB1"))
        cuentas = {}
        for correo, rol, nombre, apellidos, tel in CUENTAS:
            u = Usuario.objects.filter(correo=correo).first()
            if u is None:
                extra = {}
                if rol in (RolUsuario.SOCIO_FLOTILLA, RolUsuario.OPERADOR):
                    extra["organizacion"] = org
                u = Usuario.objects.create_user(correo, password, rol=rol, nombre_pila=nombre, apellidos=apellidos, telefono=tel,
                                                correo_verificado=True, **extra)
            else:
                u.set_password(password)
                u.correo_verificado = True
                u.save()
            cuentas[rol] = u
        # El socio decide cuánto gana su conductor: 40% de la parte del socio
        if org.payout_operador_tipo != "porcentaje":
            org.payout_operador_tipo, org.payout_operador_valor = "porcentaje", 40
            org.save()
        # Drive exige foto de perfil en el primer inicio; la cuenta de demostración ya la trae
        for rol in (RolUsuario.OPERADOR, RolUsuario.SOCIO_FLOTILLA):
            cuentas[rol].avatar_url = AVATAR_DEMO
            cuentas[rol].save(update_fields=["avatar_url"])
        operador = cuentas[RolUsuario.OPERADOR]
        if operador.parent_socio_id != cuentas[RolUsuario.SOCIO_FLOTILLA].pk or not operador.es_operador_activo:
            operador.parent_socio = cuentas[RolUsuario.SOCIO_FLOTILLA]
            operador.es_operador_activo = True
            operador.save()
        UnidadFlotilla.objects.update_or_create(
            organizacion=org, numero_economico="D01",
            defaults=dict(operador_actual=operador, tipo_unidad_id="A", marca_modelo_anio="Kenworth T270 2021", placas="TOW-001",
                          estatus_operativo=EstatusUnidad.DISPONIBLE, lat=o["lat"], lng=o["lng"], ultimo_ping_ts=timezone.now(),
                          poliza_vigencia=timezone.localdate() + timedelta(days=DIAS_POLIZA_POR_VENCER),
                          tarjeta_circulacion_vigencia=timezone.localdate() + timedelta(days=365)))
        if operador.licencia_vigencia is None or operador.licencia_vigencia < timezone.localdate() + timedelta(days=90):
            operador.licencia_numero = operador.licencia_numero or "NL-DEMO-0001"
            operador.licencia_vigencia = timezone.localdate() + timedelta(days=365)
            operador.save(update_fields=["licencia_numero", "licencia_vigencia"])
        if not org.clabe_interbancaria:
            org.clabe_interbancaria = CLABE_DEMO
            org.save(update_fields=["clabe_interbancaria"])
        n = self.sembrar_semana_pasada(org, cuentas[RolUsuario.CLIENTE], operador)
        self.stdout.write(f"Viajes con tarjeta de la semana pasada: {n} (para la pantalla de pagos).")
        self.sembrar_portal(password, org, cuentas[RolUsuario.CLIENTE], operador)
        self.stdout.write("Demo listo: " + ", ".join(c[0] for c in CUENTAS + [(CORREO_GOBIERNO,), (CORREO_EMPRESA,)]) + " (misma contraseña: la de DEMO_PASSWORD).")

    def sembrar_semana_pasada(self, org, cliente, operador) -> int:
        """Completed card trips inside the last full payout week. Safe to run again: each has a fixed folio."""
        inicio, _ = periodo_para(timezone.localdate(), ConfiguracionGlobal.actual().payout_dia_semana)
        unidad = UnidadFlotilla.objects.get(organizacion=org, numero_economico="D01")
        creados = 0
        for i, (total, socio, towz, api, op) in enumerate(VIAJES_SEMANA_PASADA, start=1):
            dia = inicio + timedelta(days=i)
            _, nuevo = Orden.objects.get_or_create(
                folio_global=f"TWD-{inicio:%y%m%d}-{i:05d}",
                defaults=dict(
                    cliente=cliente, operador=operador, unidad=unidad, organizacion_socio=org, tipo_unidad_id="A", estatus=EstatusOrden.COMPLETADA,
                    origen_direccion="Macroplaza, Monterrey", origen_lat=D("25.6700"), origen_lng=D("-100.3090"),
                    destino_direccion="Parque Fundidora, Monterrey", destino_lat=D("25.6780"), destino_lng=D("-100.2840"),
                    distancia_estimada_km=D("5.5"), subtotal_base=total, total_final=total, metodo_pago="conekta_tarjeta",
                    estatus_pago="capturado", monto_capturado=total, payout_socio_monto=socio, payout_towz_monto=towz,
                    payout_api_monto=api, payout_operador_monto=op, payout_estatus="pendiente",
                    ts_fin=timezone.make_aware(datetime.combine(dia, time(12, 0)))))
            creados += int(nuevo)
        return creados

    def sembrar_portal(self, password, org_socio, cliente, operador):
        """Government and company viewers, their organizations and a few completed credit orders, so the portal is not empty."""
        gob, _ = Organizacion.objects.get_or_create(
            nombre_comercial="Municipio Demo", defaults=dict(
                tipo_entidad="gobierno", razon_social="Municipio Demo de Monterrey", rfc="MDM010101AB2"))
        emp, _ = Organizacion.objects.get_or_create(
            nombre_comercial="Empresa Demo", defaults=dict(
                tipo_entidad="empresa", razon_social="Empresa Demo SA de CV", rfc="EDE010101AB3"))
        for org, campos in ((gob, dict(municipio_jurisdiccion="Monterrey", requiere_folio_oficio=True, metodo_pago_autorizado="credito_ppd_transferencia")),
                            (emp, dict(dominios_correo=[DOMINIO_EMPRESA], metodo_pago_autorizado="credito_ppd_transferencia"))):
            for k, v in campos.items():
                setattr(org, k, v)
            org.save()
        visores = {}
        for correo, rol, nombre, apellidos, org in ((CORREO_GOBIERNO, RolUsuario.VIEWER_GOBIERNO, "Gabriela", "Gobierno Demo", gob),
                                                    (CORREO_EMPRESA, RolUsuario.VIEWER_EMPRESA, "Emilio", "Empresa Demo", emp)):
            u = Usuario.objects.filter(correo=correo).first()
            if u is None:
                u = Usuario.objects.create_user(correo, password, rol=rol, nombre_pila=nombre, apellidos=apellidos, correo_verificado=True,
                                                organizacion=org, acceso_portal_viewer=True)
            else:
                u.set_password(password)
                u.correo_verificado, u.organizacion, u.acceso_portal_viewer, u.activo = True, org, True, True
                u.save()
            visores[rol] = u
        empleado = Usuario.objects.filter(correo=CORREO_EMPLEADO).first()
        if empleado is None:
            empleado = Usuario.objects.create_user(CORREO_EMPLEADO, password, rol=RolUsuario.CLIENTE, nombre_pila="Eva", apellidos="Compras Demo",
                                                   telefono="8199990000", correo_verificado=True, organizacion=emp)
        else:
            empleado.set_password(password)
            empleado.save()
        n = self._viajes_credito(org_socio, operador, cliente, gob, VIAJES_GOBIERNO, "TWG", "portal_gobierno", True)
        n += self._viajes_credito(org_socio, operador, empleado, emp, VIAJES_EMPRESA, "TWE", "app_cliente", False)
        self.stdout.write(f"Portal de visores: {n} órdenes a crédito nuevas ({CORREO_GOBIERNO}, {CORREO_EMPRESA}).")

    def _viajes_credito(self, org_socio, operador, cliente, org_cliente, viajes, prefijo, canal, gubernamental) -> int:
        """Completed credit trips. They have the owner's split saved, but enter the weekly payout only once Central records the
        organization's full payment (and never the owner's cash account, which is for cash trips)."""
        hoy = timezone.localdate()
        lunes = hoy - timedelta(days=hoy.weekday())  # folios hang from the week, so running the seed again does not duplicate them
        unidad = UnidadFlotilla.objects.get(organizacion=org_socio, numero_economico="D01")
        creados = 0
        for i, (total, placas, marca, modelo, color, oficio) in enumerate(viajes, start=1):
            dia = hoy - timedelta(days=i)
            fin = timezone.make_aware(datetime.combine(dia, time(11, 0)))
            orden, nuevo = Orden.objects.get_or_create(
                folio_global=f"{prefijo}-{lunes:%y%m%d}-{i:05d}",
                defaults=dict(
                    cliente=cliente, operador=operador, unidad=unidad, organizacion_socio=org_socio, organizacion_cliente=org_cliente,
                    tipo_unidad_id="A", estatus=EstatusOrden.COMPLETADA, canal_origen=canal, folio_oficio=oficio,
                    origen_direccion="Av. Constitución 500, Monterrey", origen_lat=D("25.6710"), origen_lng=D("-100.3100"),
                    destino_direccion="Corralón Municipal, Monterrey", destino_lat=D("25.6900"), destino_lng=D("-100.2900"),
                    distancia_estimada_km=D("4.2"), subtotal_base=total, total_final=total, metodo_pago="credito_ppd", ts_fin=fin))
            if orden.payout_socio_monto is None:  # also fixes orders seeded before the split existed
                r = calcular_reparto(total, None, getattr(org_socio, "payout_operador_tipo", ""), getattr(org_socio, "payout_operador_valor", None))
                Orden.objects.filter(pk=orden.pk).update(payout_socio_monto=r.socio, payout_towz_monto=r.towz, payout_api_monto=r.api,
                                                         payout_operador_monto=r.operador, payout_estatus="pendiente")
            if nuevo:
                Orden.objects.filter(pk=orden.pk).update(ts_solicitud=fin - timedelta(minutes=50), ts_aceptacion=fin - timedelta(minutes=40),
                                                         ts_inicio_maniobra=fin - timedelta(minutes=25))
                ManiobraEvidencia.objects.create(
                    orden=orden, vehiculo_segmento="civil", es_gubernamental=gubernamental, marca=marca, modelo=modelo, anio=2020, placas_vehiculo=placas,
                    color=color, razones_maniobra=["averia"], foto_placa_url=FOTO_DEMO + "Placa", foto_frente_url=FOTO_DEMO + "Frente",
                    foto_izquierdo_url=FOTO_DEMO + "Izquierdo", foto_trasero_url=FOTO_DEMO + "Trasero", foto_derecho_url=FOTO_DEMO + "Derecho",
                    reporte_notas="Servicio de demostración.")
                creados += 1
        return creados
