from django.core.management.base import BaseCommand

from apps.catalogs.vehiculos import cargar


class Command(BaseCommand):
    help = "Adds any missing rows of the vehicle catalog from the CSVs in apps/catalogs/data. Never overwrites existing rows."

    def handle(self, *args, **opts):
        self.stdout.write(f"Vehículos agregados: {cargar()}")
