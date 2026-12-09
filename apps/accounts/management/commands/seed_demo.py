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
from apps.orders.models import EstatusOrden, Orden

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
                          estatus_operativo=EstatusUnidad.DISPONIBLE, lat=o["lat"], lng=o["lng"], ultimo_ping_ts=timezone.now()))
        if not org.clabe_interbancaria:
            org.clabe_interbancaria = CLABE_DEMO
            org.save(update_fields=["clabe_interbancaria"])
        n = self.sembrar_semana_pasada(org, cuentas[RolUsuario.CLIENTE], operador)
        self.stdout.write(f"Viajes con tarjeta de la semana pasada: {n} (para la pantalla de pagos).")
        self.stdout.write("Demo listo: " + ", ".join(c[0] for c in CUENTAS) + " (misma contraseña: la de DEMO_PASSWORD).")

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
