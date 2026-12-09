import uuid

from django.core import signing
from django.core.exceptions import ValidationError as DjangoValidationError
from django.conf import settings
from django.db import transaction
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.permissions import AllowAny
from rest_framework_simplejwt.views import TokenRefreshView
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.audit.service import registrar
from apps.catalogs.models import ConfiguracionGlobal

from . import emails, serializers as sz
from .access import puede_entrar
from .models import ROLES_STAFF, RolUsuario, SocialIdentity, Usuario
from .permissions import EsAdminOSuperior, EsStaff
from .social import VERIFICADORES, SocialError


class ThrottleLogin(AnonRateThrottle):
    scope = "login"


class ThrottleRegistro(AnonRateThrottle):
    scope = "registro"


class ThrottleCorreo(AnonRateThrottle):
    scope = "correo"


def error(code: str, http=status.HTTP_400_BAD_REQUEST):
    """Stable machine-readable error codes for the apps; they translate the text themselves."""
    return Response({"codigo": code}, status=http)


def revocar_sesiones(usuario):
    """Blacklist every refresh token of this person, so a password change or reset ends all earlier sessions."""
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

    for t in OutstandingToken.objects.filter(user=usuario):
        BlacklistedToken.objects.get_or_create(token=t)


def emitir_tokens(usuario):
    refresh = RefreshToken.for_user(usuario)
    refresh["rol"] = usuario.rol
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
        "usuario": sz.UsuarioPropioSerializer(usuario).data,
        "requiere_cambio_password": usuario.requiere_cambio_password,
    }


def serializer_de_lectura(actor):
    if actor.rol in (RolUsuario.ADMIN, RolUsuario.SUPERUSUARIO):
        return sz.UsuarioAdminSerializer
    return sz.UsuarioRestringidoSerializer


@extend_schema(request=sz.RegistroSerializer, responses={201: None})
class RegistroView(APIView):
    """Self sign-up creates a `cliente`. The response is the same whether or not the email already exists."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ThrottleRegistro]

    def post(self, request):
        s = sz.RegistroSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        correo = d["correo"].lower()
        existente = Usuario.objects.filter(correo=correo).first()
        if existente is None:
            u = Usuario.objects.create_user(
                correo, d["password"], nombre_pila=d["nombre_pila"], apellidos=d.get("apellidos", ""), telefono=d.get("telefono", ""),
            )
            emails.enviar_confirmacion(u)
        elif not existente.correo_verificado:
            emails.enviar_confirmacion(existente)
        return Response({"detalle": "Revisa tu correo para confirmar tu cuenta."}, status=status.HTTP_201_CREATED)


@extend_schema(request=sz.TokenSerializer, responses={200: None})
class ConfirmarCorreoView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ThrottleLogin]
    authentication_classes = []

    def post(self, request):
        s = sz.TokenSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            datos = emails.leer_token_confirmacion(s.validated_data["token"])
        except signing.SignatureExpired:
            return error("token_vencido")
        except signing.BadSignature:
            return error("token_invalido")
        u = Usuario.objects.filter(pk=datos["u"], correo=datos["c"]).first()
        if not u:
            return error("token_invalido")
        if not u.correo_verificado:
            u.correo_verificado = True
            u.save(update_fields=["correo_verificado"])
        return Response({"detalle": "Correo confirmado."})


@extend_schema(request=sz.CorreoSerializer, responses={200: None})
class ReenviarConfirmacionView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ThrottleCorreo]

    def post(self, request):
        s = sz.CorreoSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        u = Usuario.objects.filter(correo=s.validated_data["correo"].lower(), correo_verificado=False, activo=True).first()
        if u:
            emails.enviar_confirmacion(u)
        return Response({"detalle": "Si la cuenta existe y falta confirmarla, enviamos el correo."})


@extend_schema(request=sz.LoginSerializer, responses={200: None})
class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ThrottleLogin]

    def post(self, request):
        s = sz.LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        u = Usuario.objects.filter(correo=d["correo"].lower()).first()
        # Same answer for unknown email and wrong password.
        if u is None or not u.has_usable_password() or not u.check_password(d["password"]):
            return error("credenciales_invalidas", status.HTTP_401_UNAUTHORIZED)
        if not u.correo_verificado:
            return error("correo_no_verificado", status.HTTP_403_FORBIDDEN)
        ok, razon = puede_entrar(u, d["app"])
        if not ok:
            return error(razon, status.HTTP_403_FORBIDDEN)
        return Response(emitir_tokens(u))


@extend_schema(request=sz.SocialSerializer, responses={200: None})
class SocialLoginView(APIView):
    """Google or Facebook sign-in. The server verifies the token with the provider. An existing account with the
    same verified email is linked, so each person keeps one account across methods."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ThrottleLogin]

    def post(self, request, proveedor):
        if proveedor not in VERIFICADORES:
            return error("proveedor_invalido")
        cfg = ConfiguracionGlobal.actual()
        if not getattr(cfg, f"login_{proveedor}"):
            return error("proveedor_desactivado", status.HTTP_403_FORBIDDEN)
        s = sz.SocialSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            ident = VERIFICADORES[proveedor](s.validated_data["token"])
        except SocialError as e:
            return error(e.code, status.HTTP_401_UNAUTHORIZED)
        with transaction.atomic():
            vinculo = SocialIdentity.objects.select_related("usuario").filter(proveedor=ident.proveedor, subject=ident.subject).first()
            if vinculo:
                u = vinculo.usuario
            else:
                u = Usuario.objects.filter(correo=ident.correo.lower()).first()
                if u is None:
                    u = Usuario.objects.create_user(
                        ident.correo, None, nombre_pila=ident.nombre_pila, apellidos=ident.apellidos, correo_verificado=True,
                    )
                SocialIdentity.objects.create(usuario=u, proveedor=ident.proveedor, subject=ident.subject)
                if not u.correo_verificado:
                    u.correo_verificado = True  # the provider verified this same email
                    u.save(update_fields=["correo_verificado"])
        ok, razon = puede_entrar(u, s.validated_data["app"])
        if not ok:
            return error(razon, status.HTTP_403_FORBIDDEN)
        return Response(emitir_tokens(u))


class RefrescarView(TokenRefreshView):
    """Token refresh with the same limit as sign-in, so refresh tokens cannot be guessed at speed."""

    throttle_classes = [ThrottleLogin]


@extend_schema(request=sz.TokenSerializer, responses={204: None})
class LogoutView(APIView):
    def post(self, request):
        s = sz.TokenSerializer(data={"token": request.data.get("refresh", "")})
        s.is_valid(raise_exception=True)
        try:
            RefreshToken(s.validated_data["token"]).blacklist()
        except TokenError:
            pass
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    @extend_schema(responses=sz.UsuarioPropioSerializer)
    def get(self, request):
        return Response(sz.UsuarioPropioSerializer(request.user).data)

    @extend_schema(request=sz.UsuarioPropioSerializer, responses=sz.UsuarioPropioSerializer)
    def patch(self, request):
        s = sz.UsuarioPropioSerializer(request.user, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)

    @extend_schema(request=sz.EliminarCuentaSerializer, responses={204: None})
    def delete(self, request):
        """Right to erasure (LFPDPPP / ARCO): personal data is removed or anonymized; dissociated operational records stay."""
        s = sz.EliminarCuentaSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        u = request.user
        if s.validated_data["confirmacion"] != "ELIMINAR":
            return error("confirmacion_invalida")
        if u.has_usable_password() and not u.check_password(s.validated_data.get("password", "")):
            return error("credenciales_invalidas", status.HTTP_401_UNAUTHORIZED)
        if u.rol in ROLES_STAFF:
            return error("cuenta_de_personal_no_se_elimina_aqui", status.HTTP_403_FORBIDDEN)
        with transaction.atomic():
            revocar_sesiones(u)
            u.identidades_sociales.all().delete()
            u.nombre_pila, u.apellidos, u.telefono, u.avatar_url, u.rfc_facturacion = "Usuario eliminado", "", "", "", ""
            u.clabe_operador, u.licencia_numero = "", ""
            u.correo = f"eliminado-{uuid.uuid4().hex}@eliminado.invalid"
            u.set_unusable_password()
            u.activo = False
            u.save()
        registrar(None, "sistema", "cuenta_eliminada", usuario_id=str(u.pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(request=sz.CambiarPasswordSerializer, responses={200: None})
class CambiarPasswordView(APIView):
    def post(self, request):
        s = sz.CambiarPasswordSerializer(data=request.data, context={"request": request})
        s.is_valid(raise_exception=True)
        u = request.user
        if not u.check_password(s.validated_data["password_actual"]):
            return error("credenciales_invalidas", status.HTTP_401_UNAUTHORIZED)
        u.set_password(s.validated_data["password_nueva"])
        u.requiere_cambio_password = False
        u.save()
        revocar_sesiones(u)
        return Response(emitir_tokens(u))


@extend_schema(request=sz.CorreoSerializer, responses={200: None})
class OlvidePasswordView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ThrottleCorreo]

    def post(self, request):
        s = sz.CorreoSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        u = Usuario.objects.filter(correo=s.validated_data["correo"].lower(), activo=True).first()
        if u:
            emails.enviar_reset(u, app=request.data.get("app") if request.data.get("app") in ("cliente", "drive", "central") else "cliente")
        return Response({"detalle": "Si la cuenta existe, enviamos un enlace para restablecer la contraseña."})


@extend_schema(request=sz.RestablecerSerializer, responses={200: None})
class RestablecerPasswordView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ThrottleLogin]

    def post(self, request):
        s = sz.RestablecerSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            datos = emails.leer_token_reset(s.validated_data["token"])
        except signing.SignatureExpired:
            return error("token_vencido")
        except signing.BadSignature:
            return error("token_invalido")
        u = Usuario.objects.filter(pk=datos["u"], activo=True).first()
        if not u or u.password[-12:] != datos["h"]:
            return error("token_invalido")
        try:
            sz.validate_password(s.validated_data["password_nueva"], u)
        except DjangoValidationError as e:
            raise ValidationError({"password_nueva": list(e.messages)})
        u.set_password(s.validated_data["password_nueva"])
        u.correo_verificado = True  # they received the link at this address
        u.requiere_cambio_password = False
        u.save()
        revocar_sesiones(u)
        return Response({"detalle": "Contraseña actualizada."})


@extend_schema_view(list=extend_schema(operation_id="usuarios_listar"), retrieve=extend_schema(operation_id="usuarios_detalle"))
class UsuarioViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """Directory in Central. Staff read it (restricted roles get first name only); admin and superusuario write it."""

    queryset = Usuario.objects.select_related("organizacion").order_by("nombre_pila", "creado_en")
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        return [(EsStaff if self.action in ("list", "retrieve") else EsAdminOSuperior)()]

    def get_queryset(self):
        qs = super().get_queryset()
        if getattr(self, "swagger_fake_view", False):  # building the API reference: there is no signed-in user
            return qs.none()
        rol = self.request.query_params.get("rol")
        return qs.filter(rol__in=[r for r in rol.split(",") if r]) if rol else qs

    def get_serializer_class(self):
        if getattr(self, "swagger_fake_view", False):  # building the API reference: there is no signed-in user
            return sz.UsuarioAdminSerializer
        if self.action == "create":
            return sz.UsuarioCrearSerializer
        if self.action == "partial_update":
            return sz.UsuarioActualizarSerializer
        return serializer_de_lectura(self.request.user)

    def create(self, request, *args, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                u = Usuario(**s.validated_data, correo_verificado=True, requiere_cambio_password=True)
                u.set_unusable_password()
                u.pendiente_validacion = u.parent_socio_id is not None
                u.save()
        except DjangoValidationError as e:
            raise ValidationError({"rol": e.messages})
        emails.enviar_reset(u, invitacion=True, app="central" if u.rol in ROLES_STAFF else "cliente")
        registrar(request.user, "central", "usuario_creado", usuario_id=str(u.pk), rol=u.rol)
        # Without an email provider the invitation goes nowhere: say so, so Central does not promise a link that never arrives.
        enviado = not settings.EMAIL_BACKEND.endswith("dummy.EmailBackend")
        return Response({**sz.UsuarioAdminSerializer(u).data, "invitacion_enviada": enviado}, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        u = self.get_object()
        actor = request.user
        # Only a superusuario may touch admin or superusuario accounts, and nobody changes their own role.
        if u.rol in (RolUsuario.ADMIN, RolUsuario.SUPERUSUARIO) and actor.rol != RolUsuario.SUPERUSUARIO:
            return error("sin_permiso", status.HTTP_403_FORBIDDEN)
        if u.pk == actor.pk and any(k in request.data for k in ("rol", "activo")):
            return error("no_puedes_cambiar_tu_propio_rol_o_estado", status.HTTP_403_FORBIDDEN)
        antes = {"rol": u.rol, "activo": u.activo, "pendiente_validacion": u.pendiente_validacion}
        s = self.get_serializer(u, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                s.save()
        except DjangoValidationError as e:
            raise ValidationError({"rol": e.messages})
        despues = {"rol": u.rol, "activo": u.activo, "pendiente_validacion": u.pendiente_validacion}
        if antes != despues:
            registrar(actor, "central", "usuario_modificado", usuario_id=str(u.pk), antes=antes, despues=despues)
        return Response(s.data)
