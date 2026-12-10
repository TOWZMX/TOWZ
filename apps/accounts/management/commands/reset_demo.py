"""Put the demo back to its starting point for a rehearsal or a recording. Needs DEMO_SEED=true. Never run in production."""
import os

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from apps.accounts.models import Organizacion, RolUsuario, Usuario
from apps.audit.service import registrar
from apps.billing.models import ComplementoPago, FacturaCfdi, MovimientoCuentaCorriente, PagoCredito, PagoSocio
from apps.orders.models import Orden

from .seed_demo import DOMINIO_EMPRESA


class Command(BaseCommand):
    help = (
        "Delete the demo's orders, payouts and cash movements, switch cash back on and load the demo data again "
        "(accounts, the unit, last week's card trips, the viewer portal's orders). Organizations and accounts stay, the seed refreshes them. Phone-only clients created from Central are removed when they have no orders left. "
        "Needs DEMO_SEED=true, DEMO_PASSWORD and --confirmar. The audit trail is never touched."
    )

    def add_arguments(self, p):
        p.add_argument("--confirmar", action="store_true", help="Required: this deletes data.")

    def handle(self, *args, **o):
        if os.environ.get("DEMO_SEED", "").lower() != "true":
            raise CommandError("reset_demo solo corre con DEMO_SEED=true (datos de demostración, nunca en producción).")
        if not o["confirmar"]:
            raise CommandError("Esto borra órdenes, pagos y movimientos de efectivo de la demostración. Repite con --confirmar.")
        org = Organizacion.objects.filter(nombre_comercial="Grúas Demo MTY").first()
        demo = Usuario.objects.filter(Q(correo__endswith="@demo.towz") | Q(correo__endswith=DOMINIO_EMPRESA))
        orgs_visores = Organizacion.objects.filter(nombre_comercial__in=["Municipio Demo", "Empresa Demo"])
        with transaction.atomic():
            base = Q(cliente__in=demo) | Q(cliente__sin_cuenta=True) | Q(organizacion_cliente__in=orgs_visores)
            ordenes = Orden.objects.filter(Q(organizacion_socio=org) | base) if org else Orden.objects.filter(base)
            ids = list(ordenes.values_list("pk", flat=True))
            ComplementoPago.objects.filter(factura__orden_id__in=ids).delete()  # they protect their invoice
            PagoCredito.objects.filter(orden_id__in=ids).delete()  # and these protect their order
            FacturaCfdi.objects.filter(orden_id__in=ids).delete()
            movs = MovimientoCuentaCorriente.objects.filter(Q(orden_id__in=ids) | Q(organizacion=org)) if org else MovimientoCuentaCorriente.objects.filter(orden_id__in=ids)
            n_mov = movs.count()
            movs.delete()
            n_ord = len(ids)
            ordenes.delete()  # history, evidence and chat go with them
            pagos = PagoSocio.objects.filter(organizacion=org) if org else PagoSocio.objects.none()
            n_pagos = pagos.count()
            pagos.delete()
            n_sin = Usuario.objects.filter(sin_cuenta=True, rol=RolUsuario.CLIENTE).exclude(pk__in=Orden.objects.values("cliente_id")).delete()[0]
            if org:
                org.efectivo_suspendido = False
                org.save(update_fields=["efectivo_suspendido"])
            registrar(None, "sistema", "demo_reiniciada", ordenes=n_ord, pagos=n_pagos, movimientos=n_mov, clientes_sin_cuenta=n_sin)
        call_command("seed_demo", stdout=self.stdout)
        self.stdout.write(f"Demo reiniciada: {n_ord} órdenes, {n_pagos} pagos, {n_mov} movimientos de efectivo y {n_sin} clientes sin cuenta borrados.")
