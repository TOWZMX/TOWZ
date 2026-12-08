"""Who may sign in to which app, and which roles may create or change which roles."""
from .models import ROLES_STAFF, RolUsuario

APPS = ("cliente", "drive", "central")

# Roles an admin may create or assign. Never admin or superusuario.
ROLES_QUE_ADMIN_PUEDE_ASIGNAR = {
    RolUsuario.SERVICIO_CLIENTE, RolUsuario.CONSULTOR, RolUsuario.VIEWER_GOBIERNO, RolUsuario.VIEWER_EMPRESA,
    RolUsuario.SOCIO_FLOTILLA, RolUsuario.OPERADOR, RolUsuario.CLIENTE,
}
# Roles whose personal data is hidden from servicio_cliente and consultor.
ROLES_CON_VISTA_RESTRINGIDA = {RolUsuario.SERVICIO_CLIENTE, RolUsuario.CONSULTOR}


def roles_asignables(rol_actor: str) -> set:
    if rol_actor == RolUsuario.SUPERUSUARIO:
        return set(RolUsuario.values)
    if rol_actor == RolUsuario.ADMIN:
        return {r.value for r in ROLES_QUE_ADMIN_PUEDE_ASIGNAR}
    return set()


def puede_entrar(usuario, app: str):
    """Return (ok, reason_code)."""
    if not usuario.activo or usuario.sin_cuenta:
        return False, "cuenta_inactiva"
    if app == "cliente":
        return (usuario.acceso_app_cliente, "sin_acceso_app")
    if app == "drive":
        if usuario.rol not in (RolUsuario.SOCIO_FLOTILLA, RolUsuario.OPERADOR):
            return False, "sin_acceso_app"
        if usuario.pendiente_validacion:
            return False, "pendiente_validacion"
        return True, ""
    if app == "central":
        if usuario.rol in ROLES_STAFF:
            return True, ""
        if usuario.rol in (RolUsuario.VIEWER_GOBIERNO, RolUsuario.VIEWER_EMPRESA) and usuario.acceso_portal_viewer:
            return True, ""
        return False, "sin_acceso_app"
    return False, "app_invalida"
