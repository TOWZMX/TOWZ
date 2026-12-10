"""What gets notified, to whom, and with which words. Call `notificar(evento, usuarios, orden=…)` from the business code,
ideally inside `transaction.on_commit`. It never raises: a failed push must not break an order."""
import logging
import os
import sys
import threading

from django.conf import settings
from django.db import IntegrityError, connections, transaction

from . import envio
from .models import AvisoUnico, DispositivoPush, EnvioPush

log = logging.getLogger(__name__)

# evento -> (titulo, cuerpo). Order statuses use ESTATUS_CLIENTE below.
TEXTOS = {
    "chat_mensaje": ("Mensaje nuevo", "Tienes un mensaje en tu servicio. Ábrelo para leerlo."),
    "oferta_nueva": ("Nueva solicitud", "Hay un servicio cerca de ti. Ábrelo para aceptarlo."),
    "orden_aceptada": ("Tu grúa va en camino", "Un operador aceptó tu servicio."),
    "orden_cancelada_cliente": ("Servicio cancelado", "El cliente canceló el servicio."),
    "orden_cancelada_operador": ("Tu grúa canceló", "El operador ya no puede atender tu servicio. Estamos buscando otra unidad."),
    "busqueda_agotada": ("No encontramos unidad", "No hay grúas disponibles por ahora. Intenta de nuevo en unos minutos."),
    "pago_dispersado": ("Pago enviado", "Enviamos tu pago semanal por SPEI."),
    "pago_fallido": ("Pago pendiente", "No pudimos enviar tu pago semanal. Central lo revisará."),
    "efectivo_suspendido": ("Cobro en efectivo suspendido", "Tu saldo en efectivo pasó el límite. Deposita para volver a recibir servicios en efectivo."),
}

ESTATUS_CLIENTE = {
    "en_origen": ("Tu grúa llegó", "El operador está en el punto de recogida."),
    "maniobra": ("Maniobra en curso", "Estamos cargando tu vehículo."),
    "en_traslado": ("En camino al destino", "Tu vehículo va en traslado."),
    "descenso": ("Llegamos al destino", "Estamos descargando tu vehículo."),
    "completada": ("Servicio completado", "Gracias por usar TOWZ. Califica tu servicio."),
}


def textos(evento: str, estatus: str | None = None):
    if evento == "estatus_orden":
        return ESTATUS_CLIENTE.get(estatus or "")
    return TEXTOS.get(evento)


def notificar(evento: str, usuarios, orden=None, estatus: str | None = None, extra: dict | None = None) -> int:
    """Send `evento` to every active device of these people. Returns how many devices accepted it."""
    try:
        t = textos(evento, estatus)
        sender = envio.obtener_sender()
        if t is None or sender is None:
            return 0
        total = 0
        for u in {x.pk: x for x in usuarios}.values():
            tokens = list(DispositivoPush.objects.filter(usuario=u, activo=True).values_list("token", flat=True))
            registro = EnvioPush(usuario=u, evento=evento, orden_id=getattr(orden, "pk", None), titulo=t[0], cuerpo=t[1], dispositivos=len(tokens))
            if tokens:
                datos = {"evento": evento, **({"orden": str(orden.pk)} if orden is not None else {}), **({"estatus": estatus} if estatus else {}), **(extra or {})}
                resultados = sender.enviar(tokens, t[0], t[1], datos)
                registro.enviados = sum(1 for r in resultados if r.ok)
                malos = [r.token for r in resultados if r.invalido]
                registro.invalidos = len(malos)
                if malos:
                    DispositivoPush.objects.filter(token__in=malos).update(activo=False)
                total += registro.enviados
            registro.save()
        return total
    except Exception:  # noqa: BLE001 - by design: a push problem is logged, never raised into the order flow
        log.exception("push: fallo al notificar %s", evento)
        return 0


def al_confirmar(evento: str, usuarios, **kw):
    """Same as notificar, but only once the surrounding database transaction has committed."""
    transaction.on_commit(lambda: notificar(evento, usuarios, **kw))


def avisar_una_vez(evento: str, usuarios, orden) -> int:
    """Tell each person about this event of this order at most once, however many times it is called or how many runs overlap.
    Returns how many people were told now. Never raises."""
    try:
        nuevos = []
        for u in {x.pk: x for x in usuarios if x is not None}.values():
            try:
                with transaction.atomic():
                    AvisoUnico.objects.create(evento=evento, orden_id=orden.pk, usuario=u)
            except IntegrityError:
                continue  # already told (or another run just claimed it)
            nuevos.append(u)
        if nuevos:
            notificar(evento, nuevos, orden=orden)
        return len(nuevos)
    except Exception:  # noqa: BLE001
        log.exception("push: fallo al avisar una vez %s", evento)
        return 0


def _segundo_plano() -> bool:
    """Whether pushes run on a background thread, so a slow provider never delays the request that caused them.
    PUSH_SEGUNDO_PLANO (setting or environment) forces it; otherwise it is on, except in tests, which need to see the result."""
    v = getattr(settings, "PUSH_SEGUNDO_PLANO", None)
    if v is None:
        v = os.environ.get("PUSH_SEGUNDO_PLANO")
        if v is not None:
            return v.strip().lower() in ("1", "true", "yes", "si", "sí")
        return not (len(sys.argv) > 1 and sys.argv[1] == "test")
    return bool(v)


def en_segundo_plano(fn, *args):
    """Run `fn(*args)` without making the caller wait for it. A failure is logged and goes no further."""
    if not _segundo_plano():
        fn(*args)
        return

    def correr():
        try:
            fn(*args)
        except Exception:  # noqa: BLE001
            log.exception("push: fallo en segundo plano")
        finally:
            connections.close_all()  # the thread has its own connections

    threading.Thread(target=correr, daemon=True, name="push-segundo-plano").start()
