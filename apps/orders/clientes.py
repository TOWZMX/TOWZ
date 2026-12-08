"""Finding or creating the client of a phone order."""
from apps.accounts.models import RolUsuario, Usuario


def buscar_o_crear(telefono: str, nombre_pila: str, apellidos: str = "") -> Usuario:
    """Reuse the client who already has this phone so their history stays in one place.

    A registered, email-verified account wins over a phone-only record. Otherwise a phone-only client
    is created. The caller is not asked for a code, so the order is visible in that person's app if the
    number belongs to a registered account (see docs/orders.md, assumptions).
    """
    candidatos = Usuario.objects.filter(rol=RolUsuario.CLIENTE, telefono=telefono, activo=True)
    registrado = candidatos.filter(sin_cuenta=False, correo_verificado=True).order_by("creado_en", "id").first()
    if registrado:
        return registrado
    existente = candidatos.filter(sin_cuenta=True).order_by("creado_en", "id").first()
    if existente:
        return existente
    return Usuario.objects.create_cliente_telefonico(nombre_pila, telefono, apellidos)
