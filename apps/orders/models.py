import secrets

from django.db import models, transaction
from django.utils import timezone

from apps.core.models import UUIDModel


class CanalOrigen(models.TextChoices):
    APP_CLIENTE = "app_cliente"
    CENTRAL_CABINA = "central_cabina"
    PORTAL_GOBIERNO = "portal_gobierno"


class CategoriaServicio(models.TextChoices):
    TRASLADO = "traslado"
    AUXILIO_VIAL = "auxilio_vial"


class EstatusOrden(models.TextChoices):
    BUSCANDO = "buscando"
    ASIGNADA = "asignada"
    EN_ORIGEN = "en_origen"
    MANIOBRA = "maniobra"
    EN_TRASLADO = "en_traslado"
    DESCENSO = "descenso"
    COMPLETADA = "completada"
    LIQUIDADA = "liquidada"
    CANCELADA = "cancelada"


class MetodoPago(models.TextChoices):
    CONEKTA_TARJETA = "conekta_tarjeta"
    PAYPAL = "paypal"
    EFECTIVO = "efectivo"
    CREDITO_PPD = "credito_ppd"


class PayoutEstatus(models.TextChoices):
    PENDIENTE = "pendiente"
    PROGRAMADO = "programado"
    DISPERSADO = "dispersado"


class CancelacionRegla(models.TextChoices):
    CARGO_MAS_RECORRIDO = "cargo_cancelacion_mas_recorrido"
    COBRO_COMPLETO_PARCIAL = "cobro_completo_entrega_parcial"


class EstatusPago(models.TextChoices):
    SIN_PAGO = "sin_pago"
    PREAUTORIZADO = "preautorizado"
    CAPTURADO = "capturado"
    LIBERADO = "liberado"
    REEMBOLSADO = "reembolsado"
    FALLIDO = "fallido"


def nuevo_share_token():
    return secrets.token_urlsafe(24)


class FolioContador(models.Model):
    """One row per calendar day (Monterrey time). The counter is shared by all prefixes."""

    fecha = models.DateField(primary_key=True)
    ultimo = models.PositiveIntegerField(default=0)


def siguiente_folio(tipo: str, ahora=None) -> str:
    """Return PREFIJO-AAMMDD-XXXXX, atomic across concurrent requests.

    `tipo` is "particular", "central" or "gobierno"; the prefix text comes from ConfiguracionGlobal.
    Call it inside the handshake transaction.
    """
    from apps.catalogs.models import ConfiguracionGlobal

    cfg = ConfiguracionGlobal.actual()
    prefijos = {
        "particular": cfg.folio_prefijo_particular,
        "central": cfg.folio_prefijo_central,
        "gobierno": cfg.folio_prefijo_gobierno,
    }
    if tipo not in prefijos:
        raise ValueError(f"Tipo de folio inválido: {tipo}")
    ahora = timezone.localtime(ahora or timezone.now())
    fecha = ahora.date()
    with transaction.atomic():
        FolioContador.objects.get_or_create(fecha=fecha)
        contador = FolioContador.objects.select_for_update().get(fecha=fecha)
        if contador.ultimo >= 99999:
            raise OverflowError("Se agotaron los folios del día.")
        contador.ultimo += 1
        contador.save(update_fields=["ultimo"])
    return f"{prefijos[tipo]}-{fecha:%y%m%d}-{contador.ultimo:05d}"


class Orden(UUIDModel):
    """Table 4. One service request. The id exists from the request; folio_global only from the handshake."""

    folio_global = models.CharField(max_length=20, unique=True, null=True, blank=True)
    # Random token for the public tracking link /rastreo/:share_token. Never the folio.
    share_token = models.CharField(max_length=40, unique=True, default=nuevo_share_token, editable=False)
    canal_origen = models.CharField(max_length=20, choices=CanalOrigen.choices)
    categoria_servicio = models.CharField(max_length=15, choices=CategoriaServicio.choices, default=CategoriaServicio.TRASLADO)
    tipo_unidad = models.ForeignKey("catalogs.UnidadTarifa", on_delete=models.PROTECT, related_name="ordenes")
    auxilio_concepto = models.ForeignKey(
        "catalogs.ConceptoAuxilioVial", null=True, blank=True, on_delete=models.PROTECT, related_name="ordenes"
    )
    cliente = models.ForeignKey("accounts.Usuario", on_delete=models.PROTECT, related_name="ordenes_como_cliente")
    organizacion_cliente = models.ForeignKey(
        "accounts.Organizacion", null=True, blank=True, on_delete=models.PROTECT, related_name="ordenes_como_cliente"
    )
    operador = models.ForeignKey(
        "accounts.Usuario", null=True, blank=True, on_delete=models.PROTECT, related_name="ordenes_como_operador"
    )
    unidad = models.ForeignKey("fleet.UnidadFlotilla", null=True, blank=True, on_delete=models.PROTECT, related_name="ordenes")
    # Fleet that earns the money for this order (snapshot at the handshake).
    organizacion_socio = models.ForeignKey(
        "accounts.Organizacion", null=True, blank=True, on_delete=models.PROTECT, related_name="ordenes_como_socio"
    )
    folio_oficio = models.CharField(max_length=60, blank=True)  # government orders
    # Operators who released this order before pickup. Dispatch skips them when it re-broadcasts.
    operadores_excluidos = models.JSONField(default=list, blank=True)

    origen_direccion = models.CharField(max_length=300)
    origen_lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    origen_lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    destino_direccion = models.CharField(max_length=300)
    destino_lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    destino_lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    destino_tipo = models.CharField(max_length=40, blank=True)
    destino_detalle = models.CharField(max_length=300, blank=True)
    distancia_estimada_km = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    # Lists of [lat, lng]. Drawn grey (travelled) and yellow (remaining).
    ruta_recorrida = models.JSONField(default=list, blank=True)
    ruta_restante = models.JSONField(default=list, blank=True)
    punto_entrega_lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    punto_entrega_lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    foto_contexto_cliente_url = models.URLField(blank=True)

    estatus = models.CharField(max_length=15, choices=EstatusOrden.choices, default=EstatusOrden.BUSCANDO)

    # Price (Q1). All money is Decimal; the client only sees total_final.
    subtotal_base = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    porcentaje_extra_aplicado = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    sobrecargo_efectivo_monto = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    total_final = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    # Internal breakdown (which windows, holiday, weekend applied). Never shown to the client.
    desglose_precio = models.JSONField(default=dict, blank=True)

    metodo_pago = models.CharField(max_length=20, choices=MetodoPago.choices, blank=True)
    estatus_pago = models.CharField(max_length=15, choices=EstatusPago.choices, default=EstatusPago.SIN_PAGO)
    conekta_order_id = models.CharField(max_length=80, blank=True)
    monto_capturado = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    monto_reembolsado = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    # A chargeback or dispute is open on the card payment: the trip stays out of the weekly payout until Central reviews it.
    en_disputa = models.BooleanField(default=False)
    # Credit orders: set when the organization has paid the full total. Only then does the owner's share enter a payout.
    credito_pagado_en = models.DateTimeField(null=True, blank=True)
    # What to do with the held card amount ({"accion": "capturar"|"liberar", "monto": "..."}), until Conekta confirms it.
    pago_pendiente = models.JSONField(null=True, blank=True)
    pago_error = models.CharField(max_length=100, blank=True)

    # Split snapshot: percentages can change later, so each order keeps its own amounts.
    payout_socio_monto = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    payout_towz_monto = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    payout_api_monto = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    payout_operador_monto = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    payout_estatus = models.CharField(max_length=15, choices=PayoutEstatus.choices, blank=True)
    # The weekly owner payout that included this order (card trips only; cash trips are settled through the cash account).
    pago_socio = models.ForeignKey("billing.PagoSocio", null=True, blank=True, on_delete=models.PROTECT, related_name="ordenes")

    cancelacion_motivo = models.ForeignKey("catalogs.MotivoCancelacion", null=True, blank=True, on_delete=models.SET_NULL)
    cancelacion_razon = models.CharField(max_length=300, blank=True)
    cancelacion_regla = models.CharField(max_length=40, choices=CancelacionRegla.choices, blank=True)
    cancelacion_cargo = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    cancelado_por = models.ForeignKey(
        "accounts.Usuario", null=True, blank=True, on_delete=models.SET_NULL, related_name="ordenes_canceladas"
    )

    calificacion_estrellas = models.PositiveSmallIntegerField(null=True, blank=True)
    calificacion_comentario = models.CharField(max_length=500, blank=True)

    ts_solicitud = models.DateTimeField(default=timezone.now)
    ts_aceptacion = models.DateTimeField(null=True, blank=True)
    ts_inicio_maniobra = models.DateTimeField(null=True, blank=True)
    ts_fin = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name_plural = "órdenes"
        indexes = [
            models.Index(fields=["estatus", "-ts_solicitud"]),
            models.Index(fields=["cliente", "-ts_solicitud"]),
            models.Index(fields=["operador", "-ts_solicitud"]),
            models.Index(fields=["organizacion_socio", "-ts_solicitud"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(calificacion_estrellas__isnull=True) | models.Q(calificacion_estrellas__range=(1, 5)),
                name="orden_calificacion_1_a_5",
            ),
            # Once someone accepts, the order must have a folio and an operator.
            models.CheckConstraint(
                condition=models.Q(estatus__in=["buscando", "cancelada"])
                | (models.Q(folio_global__isnull=False) & models.Q(operador__isnull=False)),
                name="orden_asignada_requiere_folio_y_operador",
            ),
        ]

    def __str__(self):
        return self.folio_global or f"orden {str(self.id)[:8]}"


class OrdenEstatusHistorial(models.Model):
    """Every status change, so Central's timeline and the disputes have a trace."""

    id = models.BigAutoField(primary_key=True)
    orden = models.ForeignKey(Orden, on_delete=models.CASCADE, related_name="historial")
    estatus = models.CharField(max_length=15, choices=EstatusOrden.choices)
    usuario = models.ForeignKey("accounts.Usuario", null=True, blank=True, on_delete=models.SET_NULL)
    lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    ts = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["ts"]
        indexes = [models.Index(fields=["orden", "ts"])]


class VehiculoSegmento(models.TextChoices):
    CIVIL = "civil"
    INDUSTRIAL = "industrial"


class ReporteEstatus(models.TextChoices):
    CONCLUSO = "concluso"
    INCONCLUSO = "inconcluso"


class ManiobraEvidencia(models.Model):
    """Table 5. Photo and signature evidence, one per order."""

    orden = models.OneToOneField(Orden, primary_key=True, on_delete=models.CASCADE, related_name="evidencia")
    vehiculo_segmento = models.CharField(max_length=12, choices=VehiculoSegmento.choices)
    es_gubernamental = models.BooleanField(default=False)
    numero_economico_oficial = models.CharField(max_length=40, blank=True)
    marca = models.CharField(max_length=60)
    modelo = models.CharField(max_length=80)
    categoria = models.CharField(max_length=60, blank=True)
    anio = models.PositiveSmallIntegerField(null=True, blank=True)
    placas_vehiculo = models.CharField(max_length=15)
    color = models.CharField(max_length=40)
    razones_maniobra = models.JSONField(default=list)
    agente_transito_presente = models.BooleanField(default=False)
    agente_nombre = models.CharField(max_length=120, blank=True)
    agente_placa = models.CharField(max_length=30, blank=True)
    foto_placa_url = models.URLField()
    foto_frente_url = models.URLField()
    foto_izquierdo_url = models.URLField()
    foto_trasero_url = models.URLField()
    foto_derecho_url = models.URLField()
    fotos_adicionales_urls = models.JSONField(default=list, blank=True)
    firma_cliente_url = models.URLField(blank=True)
    reporte_estatus = models.CharField(max_length=12, choices=ReporteEstatus.choices, default=ReporteEstatus.CONCLUSO)
    reporte_notas = models.TextField(blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "maniobras y evidencia"
        indexes = [models.Index(fields=["placas_vehiculo"])]


class EmisorRol(models.TextChoices):
    CLIENTE = "cliente"
    OPERADOR = "operador"
    SISTEMA = "sistema"
    CENTRAL = "central"


class ChatMensaje(UUIDModel):
    """Table 10. Chat between client and operator, stored on the server. The pair is the order's client and operator."""

    orden = models.ForeignKey(Orden, on_delete=models.CASCADE, related_name="mensajes")
    emisor_rol = models.CharField(max_length=10, choices=EmisorRol.choices)
    emisor = models.ForeignKey("accounts.Usuario", null=True, blank=True, on_delete=models.SET_NULL)
    texto = models.TextField(blank=True)
    foto_url = models.URLField(blank=True)
    leido = models.BooleanField(default=False)
    ts = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["ts"]
        indexes = [models.Index(fields=["orden", "ts"])]
        constraints = [
            models.CheckConstraint(condition=~models.Q(texto="") | ~models.Q(foto_url=""), name="chat_texto_o_foto"),
        ]
