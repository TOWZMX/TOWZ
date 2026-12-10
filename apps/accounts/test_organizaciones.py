from django.test import TestCase

from apps.accounts.models import Organizacion, RolUsuario, TipoEntidad
from apps.audit.models import AuditoriaLog
from apps.orders.test_flow import api, usuario


def org(nombre="Empresa X", tipo=TipoEntidad.EMPRESA, **kw):
    return Organizacion.objects.create(tipo_entidad=tipo, nombre_comercial=nombre, razon_social=nombre, rfc="ABC010101AB9", **kw)


class OrganizacionesTests(TestCase):
    def setUp(self):
        self.admin = usuario("ad@x.com", RolUsuario.ADMIN)
        self.empresa = org()
        self.flotilla = org("Flota", TipoEntidad.FLOTILLA)

    def test_list_has_portal_organizations_only(self):
        r = api(self.admin).get("/api/central/organizaciones/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([o["nombre"] for o in r.json()], ["Empresa X"])

    def test_domains_are_cleaned_and_saved_and_audited(self):
        r = api(self.admin).patch(f"/api/central/organizaciones/{self.empresa.pk}/",
                                  {"dominios_correo": [" Qualitas.com.mx ", "@qualitas.com.mx", "otra.mx", ""]}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["dominios_correo"], ["@qualitas.com.mx", "@otra.mx"])
        self.empresa.refresh_from_db()
        self.assertEqual(self.empresa.dominios_correo, ["@qualitas.com.mx", "@otra.mx"])
        self.assertEqual(AuditoriaLog.objects.filter(accion="organizacion_dominios_actualizados").count(), 1)

    def test_loose_entries_are_refused(self):
        for malo in ("@", ".com", "com", "@.com", "a b.com", "@x"):
            r = api(self.admin).patch(f"/api/central/organizaciones/{self.empresa.pk}/", {"dominios_correo": [malo]}, format="json")
            self.assertEqual(r.status_code, 400, malo)
        self.empresa.refresh_from_db()
        self.assertEqual(self.empresa.dominios_correo, [])

    def test_a_fleet_cannot_be_edited_here_and_a_list_can_be_emptied(self):
        self.assertEqual(api(self.admin).patch(f"/api/central/organizaciones/{self.flotilla.pk}/", {"dominios_correo": []}, format="json").status_code, 404)
        self.empresa.dominios_correo = ["@a.com"]
        self.empresa.save()
        r = api(self.admin).patch(f"/api/central/organizaciones/{self.empresa.pk}/", {"dominios_correo": []}, format="json")
        self.assertEqual((r.status_code, r.json()["dominios_correo"]), (200, []))

    def test_nobody_else_can_read_or_edit(self):
        for rol in (RolUsuario.CLIENTE, RolUsuario.OPERADOR, RolUsuario.SERVICIO_CLIENTE, RolUsuario.VIEWER_EMPRESA, RolUsuario.SOCIO_FLOTILLA):
            c = api(usuario(f"{rol}@x.com", rol))
            self.assertEqual(c.get("/api/central/organizaciones/").status_code, 403, rol)
            self.assertEqual(c.patch(f"/api/central/organizaciones/{self.empresa.pk}/", {"dominios_correo": ["@a.com"]}, format="json").status_code, 403, rol)

    def test_every_saved_domain_is_one_the_portal_accepts(self):
        from apps.orders.portal import DOMINIO_OK
        api(self.admin).patch(f"/api/central/organizaciones/{self.empresa.pk}/", {"dominios_correo": ["A.com", "b.org.mx"]}, format="json")
        self.empresa.refresh_from_db()
        self.assertTrue(self.empresa.dominios_correo and all(DOMINIO_OK.fullmatch(d) for d in self.empresa.dominios_correo))
