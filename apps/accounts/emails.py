from django.conf import settings
from django.core import signing
from django.core.mail import send_mail

SAL_CONFIRMAR = "towz.confirmar-correo"
SAL_RESET = "towz.reset-password"
VIGENCIA_CONFIRMAR = 3 * 24 * 3600
VIGENCIA_RESET = 3600


def token_confirmacion(usuario) -> str:
    return signing.dumps({"u": str(usuario.pk), "c": usuario.correo}, salt=SAL_CONFIRMAR)


def leer_token_confirmacion(token: str) -> dict:
    return signing.loads(token, salt=SAL_CONFIRMAR, max_age=VIGENCIA_CONFIRMAR)


def token_reset(usuario) -> str:
    # The password hash is part of the payload, so the link dies as soon as the password changes.
    return signing.dumps({"u": str(usuario.pk), "h": usuario.password[-12:]}, salt=SAL_RESET)


def leer_token_reset(token: str) -> dict:
    return signing.loads(token, salt=SAL_RESET, max_age=VIGENCIA_RESET)


def enviar_confirmacion(usuario):
    if usuario.sin_cuenta:
        return
    enlace = f"{settings.URL_APP_CLIENTE}/confirmar?token={token_confirmacion(usuario)}"
    send_mail(
        "Confirma tu correo en TOWZ",
        f"Hola {usuario.nombre_pila},\n\nConfirma tu correo con este enlace (vence en 3 días):\n{enlace}\n\nSi no creaste una cuenta, ignora este mensaje.",
        None, [usuario.correo],
    )


def enviar_reset(usuario, invitacion: bool = False, app: str = "cliente"):
    if usuario.sin_cuenta:
        return
    base = {"cliente": settings.URL_APP_CLIENTE, "drive": settings.URL_APP_DRIVE, "central": settings.URL_APP_CENTRAL}[app]
    enlace = f"{base}/restablecer?token={token_reset(usuario)}"
    if invitacion:
        asunto, intro = "Tu cuenta de TOWZ está lista", "Se creó una cuenta para ti. Crea tu contraseña con este enlace (vence en 1 hora):"
    else:
        asunto, intro = "Restablece tu contraseña de TOWZ", "Restablece tu contraseña con este enlace (vence en 1 hora):"
    send_mail(asunto, f"Hola {usuario.nombre_pila},\n\n{intro}\n{enlace}\n\nSi no lo solicitaste, ignora este mensaje.", None, [usuario.correo])
