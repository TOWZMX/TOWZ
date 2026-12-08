from django.core.management.base import BaseCommand

from apps.payments.service import procesar_todos_los_pendientes


class Command(BaseCommand):
    help = "Retry card captures and releases that could not be completed (run every few minutes)."

    def handle(self, *args, **opts):
        ok, fallidos = procesar_todos_los_pendientes()
        self.stdout.write(f"completados: {ok}, siguen pendientes: {fallidos}")
