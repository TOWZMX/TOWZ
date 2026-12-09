from django.db import models

from apps.core.models import UUIDModel


class EstatusUnidad(models.TextChoices):
    DESCONECTADO = "desconectado"
    DISPONIBLE = "disponible"
    EN_RUTA_ORIGEN = "en_ruta_origen"
    EN_MANIOBRA = "en_maniobra"
    EN_RUTA_DESTINO = "en_ruta_destino"
    PAUSA_COMBUSTIBLE = "pausa_combustible"
    PAUSA_TECNICA = "pausa_tecnica"
    FALLA = "falla"


class UnidadFlotilla(UUIDModel):
    """Table 3. A tow truck owned by a fleet organization."""

    organizacion = models.ForeignKey("accounts.Organizacion", on_delete=models.PROTECT, related_name="unidades")
    operador_actual = models.ForeignKey(
        "accounts.Usuario", null=True, blank=True, on_delete=models.SET_NULL, related_name="unidades_actuales"
    )
    numero_economico = models.CharField(max_length=30)
    tipo_unidad = models.ForeignKey("catalogs.UnidadTarifa", on_delete=models.PROTECT, related_name="unidades")
    marca_modelo_anio = models.CharField(max_length=120)
    placas = models.CharField(max_length=15, unique=True)
    foto_url = models.URLField(blank=True)
    poliza_seguro_url = models.URLField(blank=True)
    # Expiry dates of the unit's documents. Empty means "not on file yet" (see ConfiguracionDocumentos.exigir_fecha).
    poliza_vigencia = models.DateField(null=True, blank=True)
    tarjeta_circulacion_vigencia = models.DateField(null=True, blank=True)
    estatus_operativo = models.CharField(max_length=20, choices=EstatusUnidad.choices, default=EstatusUnidad.DESCONECTADO)
    # Last known position, for fast map reads. The full trail is UbicacionPing.
    lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    velocidad_kmh = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    ultimo_ping_ts = models.DateTimeField(null=True, blank=True)
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "unidades de flotilla"
        constraints = [
            models.UniqueConstraint(fields=["organizacion", "numero_economico"], name="unidad_numero_economico_por_org"),
        ]
        indexes = [models.Index(fields=["estatus_operativo", "activo"])]

    def __str__(self):
        return f"{self.numero_economico} ({self.placas})"


class UbicacionPing(models.Model):
    """GPS trail. Kept permanently (manager answer Q14), so it is append-only and indexed by time."""

    id = models.BigAutoField(primary_key=True)
    unidad = models.ForeignKey(UnidadFlotilla, on_delete=models.CASCADE, related_name="pings")
    orden = models.ForeignKey("orders.Orden", null=True, blank=True, on_delete=models.SET_NULL, related_name="pings")
    lat = models.DecimalField(max_digits=9, decimal_places=6)
    lng = models.DecimalField(max_digits=9, decimal_places=6)
    velocidad_kmh = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    # Device time (offline queues send late), and server receive time.
    ts_dispositivo = models.DateTimeField()
    ts_servidor = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["unidad", "-ts_dispositivo"]),
            models.Index(fields=["orden", "ts_dispositivo"]),
        ]


class ConfiguracionDocumentos(models.Model):
    """Single row: how strictly expired licenses and unit documents block an operator. Editable in Django admin.

    Kept apart from ConfiguracionGlobal so the rules can change without touching the pricing settings.
    """

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    # Master switch. Off: documents are listed and warned about, but nobody is blocked.
    bloqueo_activo = models.BooleanField(default=True)
    # Days before the expiry date from which Drive shows a warning (and Central lists the document).
    aviso_dias = models.PositiveSmallIntegerField(default=30)
    # On: a missing expiry date also blocks. Off: a missing date only produces a "sin fecha" note.
    exigir_fecha = models.BooleanField(default=False)
    # Which documents are checked.
    revisar_licencia = models.BooleanField(default=True)
    revisar_poliza = models.BooleanField(default=True)
    revisar_tarjeta_circulacion = models.BooleanField(default=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "configuración de documentos"
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="config_documentos_una_sola_fila")]

    def save(self, *args, **kwargs):
        self.id = 1
        super().save(*args, **kwargs)

    @classmethod
    def actual(cls):
        obj, _ = cls.objects.get_or_create(id=1)
        return obj
