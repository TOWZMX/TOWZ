"""Emails the stamped invoice (PDF and XML) to the client. Does nothing until an email provider is configured, and a
mail problem never undoes or delays an invoice."""
import logging

from django.conf import settings
from django.core.mail import EmailMessage

from apps.audit.service import registrar

from . import cfdi

log = logging.getLogger(__name__)


def correo_configurado() -> bool:
    return not settings.EMAIL_BACKEND.endswith("dummy.EmailBackend")


def enviar_factura(factura_id) -> bool:
    """Send the stamped invoice of `factura_id` to the client who asked for it. Returns True when it was sent."""
    from .models import EstatusTimbrado, FacturaCfdi

    try:
        if not correo_configurado():
            return False
        f = FacturaCfdi.objects.select_related("orden__cliente").get(pk=factura_id)
        cliente = f.orden.cliente
        if f.estatus_timbrado != EstatusTimbrado.TIMBRADA or not f.pac_referencia or cliente.sin_cuenta or not cliente.correo:
            return False
        proveedor = cfdi.obtener_proveedor()
        if proveedor is None:
            return False
        prueba = " (factura de prueba, sin valor fiscal)" if f.es_prueba else ""
        correo = EmailMessage(
            f"Tu factura de TOWZ {f.orden.folio_global or ''}".strip() + prueba,
            f"Hola {cliente.nombre_pila},\n\nAdjuntamos tu factura{prueba} del servicio {f.orden.folio_global or ''}.\n"
            f"Si necesitas ayuda, escribe a {getattr(settings, 'CORREO_FACTURACION', 'factura@towz.mx')}.\n\nTOWZ",
            None, [cliente.correo],
        )
        for tipo in ("pdf", "xml"):
            contenido, mime = proveedor.descargar(f.pac_referencia, tipo)
            correo.attach(f"factura-{f.uuid_sat or f.pk}.{tipo}", contenido, mime)
        correo.send()
        registrar(None, "sistema", "factura_enviada_por_correo", factura=str(f.pk), folio=f.orden.folio_global or "")
        return True
    except Exception:  # noqa: BLE001
        log.exception("no se pudo enviar la factura %s por correo", factura_id)
        return False


def enviar_al_confirmar(factura_id):
    """After the stamp is committed, on a background thread."""
    from django.db import transaction

    from apps.notifications.servicio import en_segundo_plano

    transaction.on_commit(lambda: en_segundo_plano(enviar_factura, factura_id))
