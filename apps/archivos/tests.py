import io

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.models import RolUsuario
from apps.archivos.models import Archivo
from apps.catalogs.models import ConfiguracionGlobal
from apps.orders.test_flow import Mundo, api, cliente_api, evidencia_ok, pedir, png_bytes, subir_foto, usuario


def subir(c, datos, nombre="f.png", tipo="image/png", **campos):
    return c.post("/api/archivos/", {"archivo": SimpleUploadedFile(nombre, datos, tipo), **campos}, format="multipart")


class Base(TestCase):
    def setUp(self):
        self.u, self.c = cliente_api()
        self.m = Mundo()
        self.o = pedir(self.c)
        self.op = api(self.m.op)
        self.op.post(f"/api/ordenes/{self.o.pk}/aceptar/", {"unidad": str(self.m.unidad.pk)}, format="json")
        self.o.refresh_from_db()


class Subida(Base):
    def test_operator_uploads_evidence_photo_and_it_can_be_viewed_without_login(self):
        r = subir(self.op, png_bytes(), proposito="evidencia", orden=str(self.o.pk))
        self.assertEqual(r.status_code, 201, r.content)
        url = r.json()["url"]
        self.assertIn("/api/archivos/", url)
        v = APIClient().get(url.split("api.towz.test")[1])
        self.assertEqual((v.status_code, v["Content-Type"]), (200, "image/jpeg"))
        self.assertTrue(b"".join(v.streaming_content).startswith(b"\xff\xd8"))

    def test_wrong_token_is_a_404(self):
        a = Archivo.objects.get(pk=subir(self.op, png_bytes(), proposito="evidencia", orden=str(self.o.pk)).json()["id"])
        self.assertEqual(APIClient().get(f"/api/archivos/{a.id}/{'x' * 32}/").status_code, 404)
        self.assertEqual(APIClient().get(f"/api/archivos/{a.id}/").status_code, 404)

    def test_requires_login(self):
        self.assertIn(subir(APIClient(), png_bytes(), proposito="contexto").status_code, (401, 403))

    def test_image_is_reencoded_resized_and_stripped_of_metadata(self):
        grande = io.BytesIO()
        img = Image.new("RGB", (3000, 1500), (10, 200, 10))
        exif = Image.Exif()
        exif[0x010F] = "SecretCamera"
        img.save(grande, "JPEG", exif=exif)
        r = subir(self.op, grande.getvalue(), "g.jpg", "image/jpeg", proposito="evidencia", orden=str(self.o.pk))
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()["ancho"], r.json()["alto"]), (1600, 800))
        a = Archivo.objects.get(pk=r.json()["id"])
        from django.core.files.storage import storages

        with storages["archivos"].open(a.clave, "rb") as f:
            salida = Image.open(f)
            self.assertEqual(len(salida.getexif()), 0)

    def test_size_limit_is_an_editable_setting(self):
        ConfiguracionGlobal.objects.update(foto_max_mb=0)
        r = subir(self.op, png_bytes(), proposito="evidencia", orden=str(self.o.pk))
        self.assertEqual((r.status_code, r.json()["codigo"]), (413, "archivo_demasiado_grande"))

    def test_not_an_image_is_refused(self):
        for datos, nombre in ((b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "a.svg"), (b"hola", "a.png"),
                              (b"GIF89a" + b"\x00" * 40, "a.gif")):
            r = subir(self.op, datos, nombre, proposito="evidencia", orden=str(self.o.pk))
            self.assertEqual(r.status_code, 400, nombre)
        self.assertEqual(Archivo.objects.count(), 0)

    def test_storage_not_configured_outside_debug(self):
        with self.settings(ARCHIVOS_DISPONIBLES=False):
            r = subir(self.op, png_bytes(), proposito="evidencia", orden=str(self.o.pk))
        self.assertEqual((r.status_code, r.json()["codigo"]), (503, "almacenamiento_no_configurado"))


class Permisos(Base):
    def test_only_the_assigned_operator_uploads_evidence(self):
        otro = Mundo("2", 1)
        self.assertEqual(subir(api(otro.op), png_bytes(), proposito="evidencia", orden=str(self.o.pk)).status_code, 403)
        self.assertEqual(subir(self.c, png_bytes(), proposito="evidencia", orden=str(self.o.pk)).status_code, 403)

    def test_evidence_needs_an_order(self):
        self.assertEqual(subir(self.op, png_bytes(), proposito="evidencia").status_code, 403)

    def test_client_uploads_context_photo_before_ordering(self):
        self.assertEqual(subir(self.c, png_bytes(), proposito="contexto").status_code, 201)
        self.assertEqual(subir(self.op, png_bytes(), proposito="contexto").status_code, 403)

    def test_chat_photo_only_for_the_two_parties(self):
        self.assertEqual(subir(self.c, png_bytes(), proposito="chat", orden=str(self.o.pk)).status_code, 201)
        self.assertEqual(subir(self.op, png_bytes(), proposito="chat", orden=str(self.o.pk)).status_code, 201)
        _, extrano = cliente_api("otro@x.com")
        self.assertEqual(subir(extrano, png_bytes(), proposito="chat", orden=str(self.o.pk)).status_code, 403)

    def test_unknown_order(self):
        r = subir(self.op, png_bytes(), proposito="evidencia", orden="00000000-0000-0000-0000-000000000000")
        self.assertEqual(r.status_code, 404)


class EvidenciaSoloConNuestrasFotos(Base):
    def avanzar(self):
        for e in ("en_origen", "maniobra", "en_traslado"):
            self.op.post(f"/api/ordenes/{self.o.pk}/avanzar/", {"estatus": e}, format="json")

    def poner(self, **cambios):
        d = evidencia_ok(self.op, self.o)
        d.update(cambios)
        return self.op.put(f"/api/ordenes/{self.o.pk}/evidencia/", d, format="json")

    def test_accepts_own_uploads(self):
        self.avanzar()
        r = self.poner()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn("/api/archivos/", r.json()["foto_placa_url"])

    def test_rejects_outside_links(self):
        self.avanzar()
        r = self.poner(foto_placa_url="https://evil.example/x.jpg")
        self.assertEqual(r.status_code, 400)
        self.assertIn("foto_placa_url", r.json())

    def test_rejects_a_photo_uploaded_for_another_purpose_or_by_someone_else(self):
        self.avanzar()
        contexto = subir_foto(self.c, self.o, "chat")
        self.assertEqual(self.poner(foto_frente_url=contexto).status_code, 400)
        otro = Mundo("2", 1)
        ajena = Archivo.objects.create(subida_por=otro.op, proposito="evidencia", clave="x", bytes=1, ancho=1, alto=1)
        self.assertEqual(self.poner(foto_frente_url="http://api.towz.test" + ajena.ruta()).status_code, 400)

    def test_rejects_a_photo_of_another_order(self):
        self.avanzar()
        otra = Archivo.objects.create(subida_por=self.m.op, orden=pedir(self.c), proposito="evidencia", clave="x", bytes=1, ancho=1, alto=1)
        self.assertEqual(self.poner(foto_frente_url="http://api.towz.test" + otra.ruta()).status_code, 400)

    def test_url_is_rewritten_to_our_own_host(self):
        self.avanzar()
        mala = evidencia_ok(self.op, self.o)["foto_placa_url"].replace("http://api.towz.test", "https://evil.example")
        r = self.poner(foto_placa_url=mala)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["foto_placa_url"].startswith("http://api.towz.test/"))

    def test_signature_must_be_a_signature_upload(self):
        self.avanzar()
        firma = subir_foto(self.op, self.o, "firma")
        self.assertEqual(self.poner(firma_cliente_url=firma).status_code, 200)
        self.assertEqual(self.poner(firma_cliente_url=subir_foto(self.op, self.o, "evidencia")).status_code, 400)

    def test_additional_photos_checked_too(self):
        self.avanzar()
        self.assertEqual(self.poner(fotos_adicionales_urls=["https://evil.example/a.jpg"]).status_code, 400)
        self.assertEqual(self.poner(fotos_adicionales_urls=[subir_foto(self.op, self.o)]).status_code, 200)


class FotoContextoAlPedir(Base):
    def test_context_photo_must_be_own_upload(self):
        from apps.orders.test_flow import payload

        mala = self.c.post("/api/ordenes/", payload(foto_contexto_cliente_url="https://evil.example/a.jpg"), format="json")
        self.assertEqual(mala.status_code, 400)
        buena = subir(self.c, png_bytes(), proposito="contexto").json()["url"]
        r = self.c.post("/api/ordenes/", payload(foto_contexto_cliente_url=buena), format="json")
        self.assertEqual(r.status_code, 201, r.content)
