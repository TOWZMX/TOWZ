"""One entry point for everything that must run on a schedule, so Railway needs only two cron services:

    python manage.py tareas_programadas --frecuencia frecuente   # every 5 minutes
    python manage.py tareas_programadas --frecuencia diaria      # once a day, early morning (Monterrey)

frecuente: retry card captures/releases that failed, and tell the operators each search ring has newly reached.
diaria:    weekly owner payouts (a payout is unique per owner and week, so daily is safe) and, from the 1st to the 5th of the
           month, the monthly global invoice (only when an invoicing provider is configured; running again is safe).

Every task runs on its own: one failing never stops the others, and the exit code is 1 if any failed, so the cron
service shows red in Railway.
"""
import logging
import sys

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

log = logging.getLogger(__name__)


def _pagos_pendientes():
    from apps.payments.service import procesar_todos_los_pendientes

    ok, fallidos = procesar_todos_los_pendientes()
    return f"completados {ok}, pendientes {fallidos}"


def _avisar_ofertas():
    from apps.orders import services

    return f"operadores avisados {services.avisar_ofertas_pendientes()}"


def _pagos_semanales():
    from apps.billing import payouts

    r = payouts.generar()
    creados = [o for o in r.organizaciones if o.resultado == "creado"]
    return f"semana {r.periodo_inicio} a {r.periodo_fin}: {len(creados)} pagos creados de {len(r.organizaciones)} socios"


def _factura_global():
    from apps.billing import facturas_globales

    hoy = timezone.localdate()
    if hoy.day > 5:
        return "fuera de la ventana (dias 1 a 5)"
    if not getattr(settings, "CFDI_PROVEEDOR", ""):
        return "sin proveedor de facturas configurado"
    r = facturas_globales.generar(hoy=hoy)
    return f"mes {r.mes}: " + (", ".join(f"forma {g.forma_pago} {g.resultado}" for g in r.grupos) or "nada que facturar")


TAREAS = {
    "frecuente": [("pagos_pendientes", _pagos_pendientes), ("avisar_ofertas", _avisar_ofertas)],
    "diaria": [("pagos_semanales", _pagos_semanales), ("factura_global", _factura_global)],
}


class Command(BaseCommand):
    help = "Runs the scheduled tasks of one frequency (see the module docstring)."

    def add_arguments(self, parser):
        parser.add_argument("--frecuencia", choices=sorted(TAREAS), required=True)

    def handle(self, *args, frecuencia, **opts):
        fallos = 0
        for nombre, tarea in TAREAS[frecuencia]:
            try:
                self.stdout.write(f"{nombre}: {tarea()}")
            except Exception as e:  # noqa: BLE001 - one task must not stop the others
                fallos += 1
                log.exception("tarea programada %s fallo", nombre)
                self.stderr.write(f"{nombre}: FALLO ({type(e).__name__})")
        if fallos:
            sys.exit(1)
