"""Verify Google and Facebook sign-in tokens on the server. Never trust data the app sends about the person."""
from dataclasses import dataclass

import requests
from django.conf import settings


class SocialError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass
class IdentidadVerificada:
    proveedor: str
    subject: str
    correo: str
    nombre_pila: str
    apellidos: str


def verificar_google(id_token: str) -> IdentidadVerificada:
    if not settings.GOOGLE_CLIENT_IDS:
        raise SocialError("proveedor_no_configurado")
    from google.auth.transport import requests as greq
    from google.oauth2 import id_token as gid

    try:
        info = gid.verify_oauth2_token(id_token, greq.Request(), audience=settings.GOOGLE_CLIENT_IDS)
    except ValueError:
        raise SocialError("token_invalido")
    if not info.get("email") or not info.get("email_verified"):
        raise SocialError("correo_no_verificado_por_proveedor")
    return IdentidadVerificada("google", info["sub"], info["email"], info.get("given_name") or info["email"].split("@")[0], info.get("family_name", ""))


def verificar_facebook(access_token: str) -> IdentidadVerificada:
    if not (settings.FACEBOOK_APP_ID and settings.FACEBOOK_APP_SECRET):
        raise SocialError("proveedor_no_configurado")
    base = "https://graph.facebook.com"
    try:
        dbg = requests.get(
            f"{base}/debug_token",
            params={"input_token": access_token, "access_token": f"{settings.FACEBOOK_APP_ID}|{settings.FACEBOOK_APP_SECRET}"},
            timeout=8,
        ).json().get("data", {})
        # The token must be valid and issued for OUR app, otherwise a token from any other app would log people in.
        if not dbg.get("is_valid") or str(dbg.get("app_id")) != str(settings.FACEBOOK_APP_ID):
            raise SocialError("token_invalido")
        me = requests.get(f"{base}/me", params={"fields": "id,first_name,last_name,email", "access_token": access_token}, timeout=8).json()
    except requests.RequestException:
        raise SocialError("proveedor_no_disponible")
    if not me.get("id") or str(me["id"]) != str(dbg.get("user_id")):
        raise SocialError("token_invalido")
    if not me.get("email"):
        raise SocialError("correo_no_proporcionado")
    return IdentidadVerificada("facebook", me["id"], me["email"], me.get("first_name") or me["email"].split("@")[0], me.get("last_name", ""))


VERIFICADORES = {"google": verificar_google, "facebook": verificar_facebook}


def configuracion_publica() -> dict:
    """What an app needs to draw the Google and Facebook buttons. Only public identifiers: never the Facebook secret.
    A provider counts as active when Central has it switched on AND its keys are set on the server."""
    from apps.catalogs.models import ConfiguracionGlobal

    cfg = ConfiguracionGlobal.actual()
    return {
        "google": {"activo": bool(cfg.login_google and settings.GOOGLE_CLIENT_IDS), "client_id": settings.GOOGLE_CLIENT_IDS[0] if settings.GOOGLE_CLIENT_IDS else ""},
        "facebook": {"activo": bool(cfg.login_facebook and settings.FACEBOOK_APP_ID and settings.FACEBOOK_APP_SECRET), "app_id": settings.FACEBOOK_APP_ID},
    }


def _vista():
    from drf_spectacular.utils import extend_schema
    from rest_framework.permissions import AllowAny
    from rest_framework.response import Response
    from rest_framework.views import APIView

    class ConfigSocialView(APIView):
        permission_classes = [AllowAny]
        authentication_classes = []

        @extend_schema(responses={200: None})
        def get(self, request):
            return Response(configuracion_publica())

    return ConfigSocialView
