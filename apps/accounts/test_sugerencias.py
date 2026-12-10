from django.test import TestCase

from apps.accounts.models import RolUsuario, Sugerencia
from apps.audit.models import AuditoriaLog
from apps.orders.test_flow import api, usuario


class SugerenciasTests(TestCase):
    def setUp(self):
        self.cliente = usuario("cli@x.com", RolUsuario.CLIENTE, nombre_pila="Ana", apellidos="Pérez")
        self.su = usuario("su@x.com", RolUsuario.SUPERUSUARIO)
        self.admin = usuario("ad@x.com", RolUsuario.ADMIN)

    def test_any_signed_in_user_can_send_one(self):
        r = api(self.cliente).post("/api/sugerencias/", {"texto": "  Agreguen pago con OXXO  "}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Sugerencia.objects.get().texto, "Agreguen pago con OXXO")

    def test_anonymous_cannot_send(self):
        from rest_framework.test import APIClient
        self.assertEqual(APIClient().post("/api/sugerencias/", {"texto": "x"}, format="json").status_code, 401)

    def test_empty_and_too_long_are_refused(self):
        c = api(self.cliente)
        self.assertEqual(c.post("/api/sugerencias/", {"texto": "   "}, format="json").status_code, 400)
        self.assertEqual(c.post("/api/sugerencias/", {"texto": "x" * 2001}, format="json").status_code, 400)

    def test_only_superusers_read(self):
        api(self.cliente).post("/api/sugerencias/", {"texto": "Hola"}, format="json")
        for u in (self.cliente, self.admin):
            self.assertEqual(api(u).get("/api/sugerencias/").status_code, 403)
        r = api(self.su).get("/api/sugerencias/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["no_leidas"], 1)
        fila = r.json()["resultados"][0]
        self.assertEqual(fila["usuario"]["correo"], "cli@x.com")
        self.assertEqual(fila["texto"], "Hola")

    def test_mark_as_read_is_superuser_only_and_audited(self):
        api(self.cliente).post("/api/sugerencias/", {"texto": "Hola"}, format="json")
        sid = Sugerencia.objects.get().pk
        self.assertEqual(api(self.admin).post(f"/api/sugerencias/{sid}/leida/").status_code, 403)
        r = api(self.su).post(f"/api/sugerencias/{sid}/leida/")
        self.assertTrue(r.json()["leida"])
        self.assertEqual(AuditoriaLog.objects.filter(accion="sugerencia_leida").count(), 1)
        api(self.su).post(f"/api/sugerencias/{sid}/leida/")  # again: no second audit entry
        self.assertEqual(AuditoriaLog.objects.filter(accion="sugerencia_leida").count(), 1)
        self.assertEqual(api(self.su).get("/api/sugerencias/?leida=false").json()["total"], 0)
