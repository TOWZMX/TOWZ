import os
import time
from io import StringIO
from unittest import mock

from django.core.files.storage import storages
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase


def _dump_falso(contenido=b"PGDMP"):
    def run(cmd, **kw):
        with open(cmd[cmd.index("--file") + 1], "wb") as f:
            f.write(contenido)
        return mock.Mock(returncode=0, stderr="")
    return run


class RespaldoTests(SimpleTestCase):
    def _llamar(self, **kw):
        out = StringIO()
        call_command("respaldar_db", stdout=out, stderr=StringIO(), **kw)
        return out.getvalue()

    def test_sube_el_respaldo_y_borra_los_viejos(self):
        almacen = storages["archivos"]
        viejo = almacen.save("respaldos/viejo.dump", __import__("django.core.files.base", fromlist=["ContentFile"]).ContentFile(b"x"))
        hace_mes = time.time() - 40 * 86400
        os.utime(almacen.path(viejo), (hace_mes, hace_mes))
        with mock.patch.dict(os.environ, {"DATABASE_URL": "postgres://u:p@h/db"}), mock.patch("subprocess.run", side_effect=_dump_falso()):
            salida = self._llamar()
        self.assertIn("Respaldo guardado: respaldos/towz-", salida)
        self.assertIn("Respaldo viejo borrado", salida)
        self.assertFalse(almacen.exists(viejo))
        self.assertTrue(any(n.startswith("towz-") for n in almacen.listdir("respaldos")[1]))

    def test_sin_postgres_no_hace_nada(self):
        with mock.patch.dict(os.environ, {"DATABASE_URL": "sqlite:///x.db"}), self.assertRaises(CommandError):
            self._llamar()

    def test_si_pg_dump_falla_o_sale_vacio_no_sube_nada(self):
        with mock.patch.dict(os.environ, {"DATABASE_URL": "postgres://u:p@h/db"}):
            with mock.patch("subprocess.run", return_value=mock.Mock(returncode=1, stderr="boom")), self.assertRaises(CommandError):
                self._llamar()
            with mock.patch("subprocess.run", side_effect=_dump_falso(b"")), self.assertRaises(CommandError):
                self._llamar()
            with mock.patch("subprocess.run", side_effect=FileNotFoundError), self.assertRaises(CommandError):
                self._llamar()
