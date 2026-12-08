from .models import AuditoriaLog


def registrar(usuario, app_origen: str, accion: str, folio="", placa="", **detalle):
    """Append an audit entry. `usuario` may be None for system actions."""
    return AuditoriaLog.objects.create(
        usuario=usuario, usuario_rol=getattr(usuario, "rol", ""), app_origen=app_origen,
        accion=accion, folio_relacionado=folio, placa_consultada=placa, detalle=detalle,
    )
