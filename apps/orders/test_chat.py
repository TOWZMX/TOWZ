from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import RolUsuario
from apps.archivos.models import Archivo
from apps.notifications import envio
from apps.notifications.models import DispositivoPush
from apps.orders.models import ChatMensaje, EstatusOrden, Orden

from .test_flow import Mundo, api, cliente_api, pedir, usuario


@override_settings(PUSH_PROVEEDOR="falso")
class ChatTests(TestCase):
    def setUp(self):
        envio._falso.enviados.clear()
        self.u, self.c = cliente_api()
        self.m = Mundo()
        self.o = pedir(self.c)
        self.op = api(self.m.op)
        DispositivoPush.objects.create(usuario=self.u, token="tok-cliente", plataforma="android", app="cliente")
        DispositivoPush.objects.create(usuario=self.m.op, token="tok-operador", plataforma="android", app="drive")

    def aceptar(self):
        self.assertEqual(self.op.post(f"/api/ordenes/{self.o.pk}/aceptar/", {"unidad": str(self.m.unidad.pk)}, format="json").status_code, 200)
        envio._falso.enviados.clear()

    def url(self):
        return f"/api/ordenes/{self.o.pk}/chat/"

    def test_no_chat_while_nobody_has_accepted(self):
        r = self.c.post(self.url(), {"texto": "hola"}, format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "chat_cerrado"))

    def test_both_sides_talk_and_see_the_same_conversation(self):
        self.aceptar()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.c.post(self.url(), {"texto": "  Estoy en la esquina  "}, format="json").status_code, 201)
        self.assertEqual([e["token"] for e in envio._falso.enviados], ["tok-operador"])  # the other side is told, with no text in the push
        envio._falso.enviados.clear()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.op.post(self.url(), {"texto": "Voy en camino"}, format="json").status_code, 201)
        self.assertEqual([e["token"] for e in envio._falso.enviados], ["tok-cliente"])
        for quien in (self.c, self.op):
            r = quien.get(self.url()).json()
            self.assertTrue(r["activo"])
            self.assertEqual([(m["de"], m["texto"]) for m in r["mensajes"]], [("cliente", "Estoy en la esquina"), ("conductor", "Voy en camino")])

    def test_only_the_new_messages_since_a_moment(self):
        self.aceptar()
        self.c.post(self.url(), {"texto": "uno"}, format="json")
        despues = self.c.get(self.url()).json()["mensajes"][0]["ts"]
        self.op.post(self.url(), {"texto": "dos"}, format="json")
        r = self.c.get(self.url() + "?despues=" + despues.replace("+", "%2B")).json()["mensajes"]
        self.assertEqual([m["texto"] for m in r], ["dos"])

    def test_strangers_can_neither_read_nor_write(self):
        self.aceptar()
        otro = api(usuario("otro@x.com", RolUsuario.CLIENTE))
        self.assertEqual(otro.get(self.url()).status_code, 403)
        self.assertEqual(otro.post(self.url(), {"texto": "hola"}, format="json").status_code, 403)
        self.assertEqual(api(usuario("adm@x.com", RolUsuario.ADMIN)).get(self.url()).status_code, 403)
        self.assertEqual(APIClient().get(self.url()).status_code, 401)

    def test_contact_numbers_are_refused(self):
        self.aceptar()
        for t in ("llamame al 81 1234 5678", "8112345678", "+52 (81) 1234-5678"):
            r = self.c.post(self.url(), {"texto": t}, format="json")
            self.assertEqual((r.status_code, r.json()["codigo"]), (400, "numero_de_contacto"), t)
        self.assertEqual(ChatMensaje.objects.count(), 0)
        self.assertEqual(self.c.post(self.url(), {"texto": "Estoy en el km 12 del libramiento"}, format="json").status_code, 201)

    def test_empty_or_too_long_is_refused(self):
        self.aceptar()
        self.assertEqual(self.c.post(self.url(), {"texto": "   "}, format="json").status_code, 400)
        self.assertEqual(self.c.post(self.url(), {"texto": "x" * 501}, format="json").status_code, 400)

    def foto(self, quien, proposito="chat", orden=True):
        a = Archivo.objects.create(subida_por=quien, orden=self.o if orden else None, proposito=proposito, clave="x", bytes=1, ancho=1, alto=1)
        return "http://testserver" + a.ruta()

    def test_a_photo_alone_is_a_valid_message_and_both_sides_see_it(self):
        self.aceptar()
        r = self.c.post(self.url(), {"foto_url": self.foto(self.u)}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["texto"], "")
        self.assertIn("/api/archivos/", r.json()["foto_url"])
        vistos = self.op.get(self.url()).json()["mensajes"]
        self.assertEqual(len(vistos), 1)
        self.assertEqual(vistos[0]["foto_url"], r.json()["foto_url"])

    def test_text_with_a_photo_and_plain_text_still_work(self):
        self.aceptar()
        self.assertEqual(self.op.post(self.url(), {"texto": "Mira", "foto_url": self.foto(self.m.op)}, format="json").status_code, 201)
        r = self.op.post(self.url(), {"texto": "Listo"}, format="json")
        self.assertNotIn("foto_url", r.json())

    def test_photos_must_be_chat_uploads_by_the_sender_for_this_order(self):
        self.aceptar()
        self.assertEqual(self.c.post(self.url(), {"foto_url": self.foto(self.u, proposito="contexto")}, format="json").status_code, 400)
        self.assertEqual(self.c.post(self.url(), {"foto_url": self.foto(self.m.op)}, format="json").status_code, 400)
        self.assertEqual(self.c.post(self.url(), {"foto_url": "https://example.com/a.jpg"}, format="json").status_code, 400)
        self.assertEqual(ChatMensaje.objects.count(), 0)

    def test_the_contact_number_rule_only_applies_to_the_text(self):
        self.aceptar()
        r = self.c.post(self.url(), {"texto": "llamame al 81 1234 5678", "foto_url": self.foto(self.u)}, format="json")
        self.assertEqual(r.json()["codigo"], "numero_de_contacto")

    def test_closed_after_the_service_ends_but_history_stays_readable(self):
        self.aceptar()
        self.c.post(self.url(), {"texto": "hola"}, format="json")
        Orden.objects.filter(pk=self.o.pk).update(estatus=EstatusOrden.COMPLETADA)
        r = self.c.post(self.url(), {"texto": "gracias"}, format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "chat_cerrado"))
        j = self.op.get(self.url()).json()
        self.assertEqual((j["activo"], len(j["mensajes"])), (False, 1))

    def test_too_many_messages_in_a_minute(self):
        self.aceptar()
        for i in range(20):
            self.assertEqual(self.c.post(self.url(), {"texto": f"m{i}"}, format="json").status_code, 201)
        self.assertEqual(self.c.post(self.url(), {"texto": "uno mas"}, format="json").status_code, 429)
