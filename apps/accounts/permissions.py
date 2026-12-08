from rest_framework.permissions import BasePermission

from .models import ROLES_STAFF, RolUsuario


def rol_requerido(*roles):
    """Permission class factory: the user's role must be one of `roles`."""
    permitidos = {str(r) for r in roles}

    class _Rol(BasePermission):
        def has_permission(self, request, view):
            u = request.user
            return bool(u and u.is_authenticated and u.rol in permitidos)

    _Rol.__name__ = "Rol_" + "_".join(sorted(permitidos))
    return _Rol


EsStaff = rol_requerido(*ROLES_STAFF)
EsAdminOSuperior = rol_requerido(RolUsuario.ADMIN, RolUsuario.SUPERUSUARIO)
EsSuperusuario = rol_requerido(RolUsuario.SUPERUSUARIO)
