import re
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts import emails
from apps.accounts.models import Organizacion, RolUsuario, SocialIdentity, Usuario
from apps.accounts.social import IdentidadVerificada, SocialError
from apps.audit.models import AuditoriaLog
from apps.catalogs.models import ConfiguracionGlobal

PW = "contraseña-larga-1"


def crear(correo, rol=RolUsuario.CLIENTE, **kw):
    kw.setdefault("correo_verificado", True)
    kw.setdefault("nombre_pila", correo.split("@")[0].title())
    return Usuario.objects.create_user(correo, PW, rol=rol, **kw)


def token_en_correo(msg):
    return re.search(r"token=([^\s]+)", msg.body).group(1)


class Base(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()  # throttle counters live in the cache and must not leak between tests
        self.c = APIClient()

    def entrar(self, usuario, app="central"):
        r = self.c.post("/api/auth/login/", {"correo": usuario.correo, "password": PW, "app": app}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.c.credentials(HTTP_AUTHORIZATION="Bearer " + r.json()["access"])
        return r.json()


class RegistroTests(Base):
    def reg(self, correo="nuevo@x.com", pw=PW):
        return self.c.post("/api/auth/registro/", {"correo": correo, "password": pw, "nombre_pila": "Ana", "apellidos": "Pérez"}, format="json")

    def test_signup_confirm_login(self):
        self.assertEqual(self.reg().status_code, 201)
        u = Usuario.objects.get(correo="nuevo@x.com")
        self.assertEqual(u.rol, "cliente")
        self.assertFalse(u.correo_verificado)
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(u.password.startswith(("argon2", "pbkdf2", "bcrypt")))
        # cannot log in before confirming
        r = self.c.post("/api/auth/login/", {"correo": "nuevo@x.com", "password": PW, "app": "cliente"}, format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (403, "correo_no_verificado"))
        self.assertEqual(self.c.post("/api/auth/confirmar-correo/", {"token": token_en_correo(mail.outbox[0])}, format="json").status_code, 200)
        self.entrar(u, "cliente")

    def test_weak_password_rejected(self):
        self.assertEqual(self.reg(pw="12345678").status_code, 400)
        self.assertFalse(Usuario.objects.filter(correo="nuevo@x.com").exists())

    def test_existing_email_gets_same_answer_and_no_second_account(self):
        crear("dup@x.com")
        r = self.reg("dup@x.com")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Usuario.objects.filter(correo="dup@x.com").count(), 1)
        self.assertEqual(len(mail.outbox), 0)

    def test_cannot_pick_role_at_signup(self):
        self.c.post("/api/auth/registro/", {"correo": "x@x.com", "password": PW, "nombre_pila": "X", "rol": "superusuario"}, format="json")
        self.assertEqual(Usuario.objects.get(correo="x@x.com").rol, "cliente")

    def test_bad_and_expired_confirmation_tokens(self):
        self.assertEqual(self.c.post("/api/auth/confirmar-correo/", {"token": "basura"}, format="json").json()["codigo"], "token_invalido")
        u = crear("t@x.com", correo_verificado=False)
        tok = emails.token_confirmacion(u)
        with mock.patch("django.core.signing.time.time", return_value=__import__("time").time() + 4 * 24 * 3600):
            self.assertEqual(self.c.post("/api/auth/confirmar-correo/", {"token": tok}, format="json").json()["codigo"], "token_vencido")

    def test_resend_confirmation(self):
        crear("r@x.com", correo_verificado=False)
        self.c.post("/api/auth/reenviar-confirmacion/", {"correo": "r@x.com"}, format="json")
        self.c.post("/api/auth/reenviar-confirmacion/", {"correo": "nadie@x.com"}, format="json")
        self.assertEqual(len(mail.outbox), 1)


class LoginTests(Base):
    def login(self, correo, pw=PW, app="cliente"):
        return self.c.post("/api/auth/login/", {"correo": correo, "password": pw, "app": app}, format="json")

    def test_wrong_password_and_unknown_email_look_the_same(self):
        crear("a@x.com")
        r1, r2 = self.login("a@x.com", "mala"), self.login("zz@x.com")
        self.assertEqual((r1.status_code, r1.json()), (401, {"codigo": "credenciales_invalidas"}))
        self.assertEqual((r2.status_code, r2.json()), (401, {"codigo": "credenciales_invalidas"}))

    def test_email_is_case_insensitive(self):
        crear("a@x.com")
        self.assertEqual(self.login("A@X.COM").status_code, 200)

    def test_inactive_account(self):
        crear("a@x.com", activo=False)
        self.assertEqual(self.login("a@x.com").json()["codigo"], "cuenta_inactiva")

    def test_app_access_rules(self):
        crear("cli@x.com")
        crear("op@x.com", RolUsuario.OPERADOR)
        crear("pend@x.com", RolUsuario.OPERADOR, pendiente_validacion=True)
        crear("adm@x.com", RolUsuario.ADMIN)
        crear("gob@x.com", RolUsuario.VIEWER_GOBIERNO)
        crear("gob2@x.com", RolUsuario.VIEWER_GOBIERNO, acceso_portal_viewer=True)
        casos = [
            ("cli@x.com", "cliente", 200), ("cli@x.com", "drive", 403), ("cli@x.com", "central", 403),
            ("op@x.com", "drive", 200), ("pend@x.com", "drive", 403),
            ("adm@x.com", "central", 200), ("adm@x.com", "drive", 403),
            ("gob@x.com", "central", 403), ("gob2@x.com", "central", 200),
        ]
        for correo, app, esperado in casos:
            self.assertEqual(self.login(correo, app=app).status_code, esperado, (correo, app))
        self.assertEqual(self.login("pend@x.com", app="drive").json()["codigo"], "pendiente_validacion")

    def test_refresh_rotates_and_logout_blacklists(self):
        crear("a@x.com")
        tokens = self.login("a@x.com").json()
        r = self.c.post("/api/auth/refresh/", {"refresh": tokens["refresh"]}, format="json")
        self.assertEqual(r.status_code, 200)
        # the old refresh token no longer works after rotation
        self.assertEqual(self.c.post("/api/auth/refresh/", {"refresh": tokens["refresh"]}, format="json").status_code, 401)
        nuevo = r.json()["refresh"]
        self.c.credentials(HTTP_AUTHORIZATION="Bearer " + r.json()["access"])
        self.assertEqual(self.c.post("/api/auth/logout/", {"refresh": nuevo}, format="json").status_code, 204)
        self.assertEqual(self.c.post("/api/auth/refresh/", {"refresh": nuevo}, format="json").status_code, 401)

    def test_protected_endpoint_needs_token(self):
        self.assertEqual(self.c.get("/api/auth/me/").status_code, 401)

    def test_login_is_throttled(self):
        from django.core.cache import cache
        cache.clear()
        for _ in range(10):
            self.login("x@x.com", "mala")
        self.assertEqual(self.login("x@x.com", "mala").status_code, 429)
        cache.clear()


class PasswordTests(Base):
    def test_change_password(self):
        u = crear("a@x.com")
        self.entrar(u, "cliente")
        bad = self.c.post("/api/auth/cambiar-password/", {"password_actual": "mala", "password_nueva": "otra-contraseña-9"}, format="json")
        self.assertEqual(bad.status_code, 401)
        ok = self.c.post("/api/auth/cambiar-password/", {"password_actual": PW, "password_nueva": "otra-contraseña-9"}, format="json")
        self.assertEqual(ok.status_code, 200)
        u.refresh_from_db()
        self.assertTrue(u.check_password("otra-contraseña-9"))

    def test_forgot_and_reset(self):
        u = crear("a@x.com")
        self.assertEqual(self.c.post("/api/auth/olvide-password/", {"correo": "a@x.com"}, format="json").status_code, 200)
        self.assertEqual(self.c.post("/api/auth/olvide-password/", {"correo": "no@x.com"}, format="json").status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        tok = token_en_correo(mail.outbox[0])
        r = self.c.post("/api/auth/restablecer-password/", {"token": tok, "password_nueva": "nueva-contraseña-7"}, format="json")
        self.assertEqual(r.status_code, 200)
        u.refresh_from_db()
        self.assertTrue(u.check_password("nueva-contraseña-7"))
        # the same link cannot be used twice
        again = self.c.post("/api/auth/restablecer-password/", {"token": tok, "password_nueva": "tercera-contraseña-5"}, format="json")
        self.assertEqual(again.json()["codigo"], "token_invalido")

    def test_reset_rejects_weak_password(self):
        crear("a@x.com")
        self.c.post("/api/auth/olvide-password/", {"correo": "a@x.com"}, format="json")
        r = self.c.post("/api/auth/restablecer-password/", {"token": token_en_correo(mail.outbox[0]), "password_nueva": "123"}, format="json")
        self.assertEqual(r.status_code, 400)


def ident(proveedor="google", sub="g-1", correo="soc@x.com"):
    return IdentidadVerificada(proveedor, sub, correo, "Sofi", "Lopez")


class SocialTests(Base):
    def go(self, proveedor="google", verificador=None, app="cliente"):
        with mock.patch.dict("apps.accounts.views.VERIFICADORES", {proveedor: verificador}):
            return self.c.post(f"/api/auth/social/{proveedor}/", {"token": "t", "app": app}, format="json")

    def test_creates_account_verified_and_cliente(self):
        r = self.go(verificador=lambda t: ident())
        self.assertEqual(r.status_code, 200)
        u = Usuario.objects.get(correo="soc@x.com")
        self.assertEqual((u.rol, u.correo_verificado), ("cliente", True))
        self.assertFalse(u.has_usable_password())
        self.assertEqual(SocialIdentity.objects.count(), 1)

    def test_links_to_existing_account_by_email(self):
        existente = crear("soc@x.com", correo_verificado=False)
        self.go(verificador=lambda t: ident())
        self.assertEqual(Usuario.objects.count(), 1)
        existente.refresh_from_db()
        self.assertTrue(existente.correo_verificado)
        self.assertTrue(existente.check_password(PW))  # password login keeps working

    def test_second_method_same_person_one_account(self):
        self.go("google", lambda t: ident("google", "g-1"))
        self.go("facebook", lambda t: ident("facebook", "f-9"))
        self.assertEqual(Usuario.objects.count(), 1)
        self.assertEqual(SocialIdentity.objects.count(), 2)

    def test_repeat_login_does_not_duplicate(self):
        for _ in range(2):
            self.go(verificador=lambda t: ident())
        self.assertEqual(SocialIdentity.objects.count(), 1)

    def test_provider_error_is_reported(self):
        def mal(t):
            raise SocialError("token_invalido")
        r = self.go(verificador=mal)
        self.assertEqual((r.status_code, r.json()["codigo"]), (401, "token_invalido"))

    def test_switch_in_central_disables_provider(self):
        c = ConfiguracionGlobal.actual()
        c.login_facebook = False
        c.save()
        r = self.go("facebook", lambda t: ident("facebook", "f"))
        self.assertEqual((r.status_code, r.json()["codigo"]), (403, "proveedor_desactivado"))
        self.assertFalse(Usuario.objects.exists())

    def test_unknown_provider(self):
        self.assertEqual(self.c.post("/api/auth/social/twitter/", {"token": "t"}, format="json").status_code, 400)

    def test_not_configured_provider_fails_closed(self):
        r = self.c.post("/api/auth/social/google/", {"token": "t"}, format="json")
        self.assertEqual((r.status_code, r.json()["codigo"]), (401, "proveedor_no_configurado"))

    def test_social_cannot_open_central_for_a_plain_client(self):
        r = self.go(verificador=lambda t: ident(), app="central")
        self.assertEqual(r.status_code, 403)


class FacebookVerificationTests(TestCase):
    @override_settings(FACEBOOK_APP_ID="111", FACEBOOK_APP_SECRET="s")
    def test_token_from_another_app_is_rejected(self):
        from apps.accounts.social import verificar_facebook
        resp = mock.Mock()
        resp.json.return_value = {"data": {"is_valid": True, "app_id": "999", "user_id": "5"}}
        with mock.patch("apps.accounts.social.requests.get", return_value=resp):
            with self.assertRaises(SocialError) as cm:
                verificar_facebook("tok")
        self.assertEqual(cm.exception.code, "token_invalido")


class MeTests(Base):
    def test_update_own_profile_but_not_role(self):
        u = crear("a@x.com")
        self.entrar(u, "cliente")
        r = self.c.patch("/api/auth/me/", {"telefono": "8112345678", "rol": "superusuario", "permiso_facturacion": True}, format="json")
        self.assertEqual(r.status_code, 200)
        u.refresh_from_db()
        self.assertEqual((u.telefono, u.rol, u.permiso_facturacion), ("8112345678", "cliente", False))

    def test_account_deletion_erases_personal_data_keeps_row(self):
        u = crear("a@x.com", apellidos="Pérez", telefono="811", rfc_facturacion="ABC010101AB1")
        SocialIdentity.objects.create(usuario=u, proveedor="google", subject="g")
        self.entrar(u, "cliente")
        self.assertEqual(self.c.delete("/api/auth/me/", {"confirmacion": "no", "password": PW}, format="json").status_code, 400)
        self.assertEqual(self.c.delete("/api/auth/me/", {"confirmacion": "ELIMINAR", "password": "mala"}, format="json").status_code, 401)
        self.assertEqual(self.c.delete("/api/auth/me/", {"confirmacion": "ELIMINAR", "password": PW}, format="json").status_code, 204)
        u.refresh_from_db()
        self.assertEqual((u.apellidos, u.telefono, u.rfc_facturacion), ("", "", ""))
        self.assertNotIn("a@x.com", u.correo)
        self.assertFalse(u.activo)
        self.assertEqual(SocialIdentity.objects.count(), 0)
        self.assertEqual(self.c.post("/api/auth/login/", {"correo": "a@x.com", "password": PW, "app": "cliente"}, format="json").status_code, 401)

    def test_staff_cannot_self_delete(self):
        u = crear("adm@x.com", RolUsuario.ADMIN)
        self.entrar(u)
        self.assertEqual(self.c.delete("/api/auth/me/", {"confirmacion": "ELIMINAR", "password": PW}, format="json").status_code, 403)


class DirectoryTests(Base):
    def setUp(self):
        super().setUp()
        self.admin = crear("adm@x.com", RolUsuario.ADMIN)
        self.su = crear("su@x.com", RolUsuario.SUPERUSUARIO)
        self.sc = crear("sc@x.com", RolUsuario.SERVICIO_CLIENTE)
        self.cons = crear("cons@x.com", RolUsuario.CONSULTOR)
        self.op = crear("op@x.com", RolUsuario.OPERADOR, apellidos="Ramírez", telefono="8111111111", licencia_numero="L-9", clabe_operador="012345678901234567")

    def test_restricted_roles_see_first_name_only(self):
        for staff in (self.sc, self.cons):
            self.c = APIClient()
            self.entrar(staff)
            for r in (self.c.get("/api/usuarios/"), self.c.get(f"/api/usuarios/{self.op.pk}/")):
                self.assertEqual(r.status_code, 200)
                texto = r.content.decode()
                for secreto in ("Ramírez", "8111111111", "op@x.com", "L-9", "012345678901234567", "apellidos", "telefono", "correo", "clabe"):
                    self.assertNotIn(secreto, texto, f"{staff.rol} ve {secreto}")
                self.assertIn("Op", texto)

    def test_admin_sees_everything(self):
        self.entrar(self.admin)
        r = self.c.get(f"/api/usuarios/{self.op.pk}/").json()
        self.assertEqual((r["apellidos"], r["telefono"], r["clabe_operador"]), ("Ramírez", "8111111111", "012345678901234567"))

    def test_client_and_operator_cannot_read_directory(self):
        for u, app in ((crear("cli@x.com"), "cliente"), (self.op, "drive")):
            self.c = APIClient()
            self.entrar(u, app)
            self.assertEqual(self.c.get("/api/usuarios/").status_code, 403)

    def test_restricted_roles_cannot_write(self):
        self.entrar(self.sc)
        self.assertEqual(self.c.post("/api/usuarios/", {"correo": "n@x.com", "nombre_pila": "N", "rol": "cliente"}, format="json").status_code, 403)
        self.assertEqual(self.c.patch(f"/api/usuarios/{self.op.pk}/", {"activo": False}, format="json").status_code, 403)

    def test_admin_creates_lower_role_with_invitation(self):
        self.entrar(self.admin)
        r = self.c.post("/api/usuarios/", {"correo": "nuevo@x.com", "nombre_pila": "Nuevo", "rol": "consultor"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        u = Usuario.objects.get(correo="nuevo@x.com")
        self.assertFalse(u.has_usable_password())
        self.assertTrue(u.requiere_cambio_password)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/restablecer?token=", mail.outbox[0].body)
        self.assertTrue(AuditoriaLog.objects.filter(accion="usuario_creado", usuario=self.admin).exists())

    def test_the_response_says_whether_the_invitation_could_be_sent(self):
        self.entrar(self.admin)
        r = self.c.post("/api/usuarios/", {"correo": "uno@x.com", "nombre_pila": "Uno", "rol": "consultor"}, format="json")
        self.assertTrue(r.json()["invitacion_enviada"])
        with override_settings(EMAIL_BACKEND="django.core.mail.backends.dummy.EmailBackend"):
            r = self.c.post("/api/usuarios/", {"correo": "dos@x.com", "nombre_pila": "Dos", "rol": "consultor"}, format="json")
        self.assertEqual((r.status_code, r.json()["invitacion_enviada"]), (201, False))

    def test_list_can_be_limited_to_several_roles(self):
        self.entrar(self.admin)
        roles = {u["rol"] for u in self.c.get("/api/usuarios/?rol=servicio_cliente,consultor").json()}
        self.assertEqual(roles, {"servicio_cliente", "consultor"})

    def test_invited_user_sets_password_and_logs_in(self):
        self.entrar(self.admin)
        self.c.post("/api/usuarios/", {"correo": "nuevo@x.com", "nombre_pila": "Nuevo", "rol": "consultor"}, format="json")
        tok = token_en_correo(mail.outbox[0])
        c2 = APIClient()
        self.assertEqual(c2.post("/api/auth/restablecer-password/", {"token": tok, "password_nueva": "mi-contraseña-nueva-3"}, format="json").status_code, 200)
        self.assertEqual(c2.post("/api/auth/login/", {"correo": "nuevo@x.com", "password": "mi-contraseña-nueva-3", "app": "central"}, format="json").status_code, 200)

    def test_admin_cannot_create_admin_or_superuser(self):
        self.entrar(self.admin)
        for rol in ("admin", "superusuario"):
            r = self.c.post("/api/usuarios/", {"correo": f"{rol}@x.com", "nombre_pila": "X", "rol": rol}, format="json")
            self.assertEqual(r.status_code, 400, rol)
        self.assertFalse(Usuario.objects.filter(correo__in=["admin@x.com", "superusuario@x.com"]).exists())

    def test_superuser_can_create_admin_and_limit_is_enforced(self):
        self.entrar(self.su)
        self.assertEqual(self.c.post("/api/usuarios/", {"correo": "a2@x.com", "nombre_pila": "A", "rol": "admin"}, format="json").status_code, 201)
        self.assertEqual(self.c.post("/api/usuarios/", {"correo": "s2@x.com", "nombre_pila": "S", "rol": "superusuario"}, format="json").status_code, 201)
        r = self.c.post("/api/usuarios/", {"correo": "s3@x.com", "nombre_pila": "S", "rol": "superusuario"}, format="json")  # a third active superuser
        self.assertEqual(r.status_code, 400)

    def test_admin_cannot_touch_admin_or_superuser_accounts(self):
        self.entrar(self.admin)
        self.assertEqual(self.c.patch(f"/api/usuarios/{self.su.pk}/", {"activo": False}, format="json").status_code, 403)
        other = crear("adm2@x.com", RolUsuario.ADMIN)
        self.assertEqual(self.c.patch(f"/api/usuarios/{other.pk}/", {"nombre_pila": "Z"}, format="json").status_code, 403)

    def test_nobody_changes_their_own_role(self):
        self.entrar(self.su)
        r = self.c.patch(f"/api/usuarios/{self.su.pk}/", {"rol": "admin"}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_admin_approves_operator_and_change_is_audited(self):
        pend = crear("p@x.com", RolUsuario.OPERADOR, pendiente_validacion=True)
        self.entrar(self.admin)
        r = self.c.patch(f"/api/usuarios/{pend.pk}/", {"pendiente_validacion": False}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        pend.refresh_from_db()
        self.assertFalse(pend.pendiente_validacion)
        log = AuditoriaLog.objects.get(accion="usuario_modificado")
        self.assertEqual(log.detalle["antes"]["pendiente_validacion"], True)
        self.assertEqual(log.usuario_rol, "admin")

    def test_admin_cannot_promote_through_patch(self):
        self.entrar(self.admin)
        r = self.c.patch(f"/api/usuarios/{self.op.pk}/", {"rol": "admin"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.op.refresh_from_db()
        self.assertEqual(self.op.rol, "operador")

    def test_owner_created_operator_is_pending(self):
        org = Organizacion.objects.create(tipo_entidad="flotilla", nombre_comercial="F", razon_social="F", rfc="ABC010101AB1")
        socio = crear("socio@x.com", RolUsuario.SOCIO_FLOTILLA, organizacion=org)
        self.entrar(self.admin)
        r = self.c.post("/api/usuarios/", {"correo": "hijo@x.com", "nombre_pila": "H", "rol": "operador", "parent_socio": str(socio.pk), "organizacion": str(org.pk)}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(Usuario.objects.get(correo="hijo@x.com").pendiente_validacion)


class BootstrapSuperusuarioTests(TestCase):
    def run_cmd(self, **env):
        from django.core.management import call_command
        from io import StringIO

        out = StringIO()
        with mock.patch.dict("os.environ", env, clear=False):
            call_command("bootstrap_superusuario", stdout=out, stderr=out)
        return out.getvalue()

    def test_does_nothing_without_variables(self):
        self.run_cmd(BOOTSTRAP_SUPERUSER_EMAIL="", BOOTSTRAP_SUPERUSER_PASSWORD="")
        self.assertFalse(Usuario.objects.exists())

    def test_creates_the_first_superuser_who_can_open_central(self):
        self.run_cmd(BOOTSTRAP_SUPERUSER_EMAIL="Jefa@Towz.mx", BOOTSTRAP_SUPERUSER_PASSWORD="una-clave-larga-9")
        u = Usuario.objects.get()
        self.assertEqual((u.correo, u.rol, u.correo_verificado), ("jefa@towz.mx", "superusuario", True))
        r = APIClient().post("/api/auth/login/", {"correo": "jefa@towz.mx", "password": "una-clave-larga-9", "app": "central"}, format="json")
        self.assertEqual(r.status_code, 200)

    def test_is_idempotent_and_never_adds_a_second_one(self):
        self.run_cmd(BOOTSTRAP_SUPERUSER_EMAIL="a@towz.mx", BOOTSTRAP_SUPERUSER_PASSWORD="una-clave-larga-9")
        self.run_cmd(BOOTSTRAP_SUPERUSER_EMAIL="b@towz.mx", BOOTSTRAP_SUPERUSER_PASSWORD="otra-clave-larga-9")
        self.assertEqual(list(Usuario.objects.values_list("correo", flat=True)), ["a@towz.mx"])

    def test_weak_password_is_refused(self):
        out = self.run_cmd(BOOTSTRAP_SUPERUSER_EMAIL="a@towz.mx", BOOTSTRAP_SUPERUSER_PASSWORD="12345678")
        self.assertFalse(Usuario.objects.exists())
        self.assertIn("rechazada", out)
        self.assertNotIn("12345678", out)


class SesionesTests(Base):
    def login(self, u):
        return self.c.post("/api/auth/login/", {"correo": u.correo, "password": PW, "app": "cliente"}, format="json").json()

    def refresh_ok(self, tokens):
        return self.c.post("/api/auth/refresh/", {"refresh": tokens["refresh"]}, format="json").status_code == 200

    def test_changing_the_password_ends_every_earlier_session(self):
        u = crear("a@x.com")
        viejo, otro_dispositivo = self.login(u), self.login(u)
        self.c.credentials(HTTP_AUTHORIZATION="Bearer " + viejo["access"])
        r = self.c.post("/api/auth/cambiar-password/", {"password_actual": PW, "password_nueva": "otra-contraseña-9"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.c.credentials()
        self.assertFalse(self.refresh_ok(viejo))
        self.assertFalse(self.refresh_ok(otro_dispositivo))
        self.assertTrue(self.refresh_ok(r.json()))  # the session that changed it keeps working

    def test_password_reset_ends_every_earlier_session(self):
        u = crear("a@x.com")
        robado = self.login(u)
        self.c.post("/api/auth/olvide-password/", {"correo": "a@x.com"}, format="json")
        self.c.post("/api/auth/restablecer-password/", {"token": token_en_correo(mail.outbox[0]), "password_nueva": "nueva-contraseña-7"}, format="json")
        self.assertFalse(self.refresh_ok(robado))

    def test_deleting_the_account_ends_its_sessions(self):
        u = crear("a@x.com")
        t = self.login(u)
        self.c.credentials(HTTP_AUTHORIZATION="Bearer " + t["access"])
        self.assertEqual(self.c.delete("/api/auth/me/", {"confirmacion": "ELIMINAR", "password": PW}, format="json").status_code, 204)
        self.c.credentials()
        self.assertFalse(self.refresh_ok(t))
