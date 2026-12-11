"""Nightly database backup: pg_dump (custom format, compressed) uploaded to the private files bucket under respaldos/.

Run it as a Railway cron service (see docs/production.md). Needs pg_dump in the image (the Dockerfile installs the Postgres client)
and DATABASE_URL. Copies older than --conservar-dias (default 14) are deleted. The dump holds personal data: the bucket stays private.
"""
import os
import subprocess
import tempfile
from datetime import timedelta

from django.core.files import File
from django.core.files.storage import storages
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

CARPETA = "respaldos"


class Command(BaseCommand):
    help = "Back up the database to the files bucket and prune old copies."

    def add_arguments(self, parser):
        parser.add_argument("--conservar-dias", type=int, default=14)

    def handle(self, *args, **opts):
        url = os.environ.get("DATABASE_URL", "")
        if not url or url.startswith("sqlite"):
            raise CommandError("Falta DATABASE_URL de PostgreSQL: no hay nada que respaldar.")
        almacen = storages["archivos"]
        ahora = timezone.now()
        nombre = f"{CARPETA}/towz-{ahora:%Y%m%d-%H%M%S}.dump"
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "respaldo.dump")
            try:
                r = subprocess.run(["pg_dump", "--format=custom", "--no-owner", "--file", ruta, url], capture_output=True, text=True, timeout=1800)
            except FileNotFoundError as e:
                raise CommandError("pg_dump no está instalado en esta imagen.") from e
            if r.returncode != 0:
                raise CommandError(f"pg_dump falló: {r.stderr.strip()[:300]}")
            tam = os.path.getsize(ruta)
            if tam == 0:
                raise CommandError("El respaldo salió vacío; no se subió.")
            with open(ruta, "rb") as f:
                guardado = almacen.save(nombre, File(f))
        self.stdout.write(f"Respaldo guardado: {guardado} ({tam} bytes)")
        self._podar(almacen, ahora - timedelta(days=opts["conservar_dias"]))

    def _podar(self, almacen, limite):
        try:
            _, archivos = almacen.listdir(CARPETA)
        except (FileNotFoundError, NotImplementedError):
            return
        for nombre in archivos:
            ruta = f"{CARPETA}/{nombre}"
            try:
                if almacen.get_modified_time(ruta) < limite:
                    almacen.delete(ruta)
                    self.stdout.write(f"Respaldo viejo borrado: {ruta}")
            except Exception as e:  # one stubborn file must not stop the rest
                self.stderr.write(f"No se pudo revisar {ruta}: {e}")
