"""Tell operators about the orders their ring has reached.

An order is announced to the operators near it when it is created. As the rings widen (every few seconds, see the Panel), more
operators are reached: this command finds them and sends the push. Each operator is told once per order.

    python manage.py avisar_ofertas              one pass (for a scheduled job)
    python manage.py avisar_ofertas --bucle      keep running, one pass every --cada seconds (a worker service)
"""
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.catalogs.models import ConfiguracionGlobal
from apps.orders import services


class Command(BaseCommand):
    help = "Avisa por push a los operadores que el anillo de cada orden en búsqueda ya alcanzó."

    def add_arguments(self, parser):
        parser.add_argument("--bucle", action="store_true", help="No terminar: repetir cada --cada segundos.")
        parser.add_argument("--cada", type=int, default=0, help="Segundos entre pasadas con --bucle (por omisión, la mitad de lo que dura un anillo, entre 5 y 30).")

    def handle(self, *args, **o):
        if not o["bucle"]:
            self.stdout.write(f"Operadores avisados: {services.avisar_ofertas_pendientes()}")
            return
        self.stdout.write("Avisando ofertas en bucle. Ctrl+C para terminar.")
        try:
            while True:
                close_old_connections()
                try:
                    espera = o["cada"] or min(max(ConfiguracionGlobal.actual().segundos_por_anillo // 2, 5), 30)
                    n = services.avisar_ofertas_pendientes()
                    if n:
                        self.stdout.write(f"Operadores avisados: {n}")
                except Exception as e:  # noqa: BLE001 - a bad pass must not stop the worker
                    espera = o["cada"] or 15
                    self.stderr.write(f"Pasada fallida: {e}")
                time.sleep(espera)
        except KeyboardInterrupt:
            self.stdout.write("Fin.")
