from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import UUIDModel


class Segmento(models.TextChoices):
    CIVIL = "civil"
    INDUSTRIAL = "industrial"


def default_anillos():
    return [2, 4, 6, 8, 10, 12]


class UnidadTarifa(models.Model):
    """Table 7. Unit types and their tariffs (A, B, C, D, F, T...). All editable in Central."""

    clave = models.CharField(max_length=5, primary_key=True)
    nombre_corto = models.CharField(max_length=60)
    descripcion = models.CharField(max_length=250, blank=True)
    icono = models.CharField(max_length=60, blank=True)
    banderazo = models.DecimalField(max_digits=10, decimal_places=2)
    por_km = models.DecimalField(max_digits=10, decimal_places=2)
    cargo_minimo = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    cancelacion = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    maniobra_especial = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    hora_espera = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    segmento_vinculado = models.CharField(max_length=12, choices=Segmento.choices, default=Segmento.CIVIL)
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "catálogo de unidades y tarifas"
        ordering = ["clave"]

    def __str__(self):
        return self.clave


class VehiculoMaestro(UUIDModel):
    """Table 6. Vehicle catalog used to fill the evidence form."""

    segmento = models.CharField(max_length=12, choices=Segmento.choices)
    marca = models.CharField(max_length=60)
    modelo = models.CharField(max_length=80)
    categoria = models.CharField(max_length=60, blank=True)
    anios_disponibles = models.JSONField(default=list)  # expanded list of years
    rodaje = models.CharField(max_length=40, blank=True)
    peso_ton = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "catálogo de vehículos"
        indexes = [models.Index(fields=["segmento", "marca", "modelo"])]


class ConceptoAuxilioVial(UUIDModel):
    """Table 8. Roadside assistance items."""

    concepto = models.CharField(max_length=120)
    costo_base = models.DecimalField(max_digits=10, decimal_places=2)
    aplica_condiciones = models.BooleanField(default=False)  # surcharges apply
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "catálogo de auxilio vial"


class DiaFestivo(UUIDModel):
    """Table 9. Holiday calendar. A holiday adds the fixed holiday surcharge for 24 hours."""

    fecha = models.DateField(unique=True)
    conmemoracion = models.CharField(max_length=150)
    ambito = models.CharField(max_length=40, default="Nuevo León")
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["fecha"]


class RazonManiobra(models.Model):
    """Reasons for the maneuver, multi-select in the evidence form. Editable in Central."""

    id = models.AutoField(primary_key=True)
    texto = models.CharField(max_length=150, unique=True)
    posicion = models.PositiveSmallIntegerField(default=0)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["posicion"]


class MotivoCancelacion(models.Model):
    """Cancellation reasons shown in the apps (manager Q7). Seven defaults, the last is free text."""

    id = models.AutoField(primary_key=True)
    texto = models.CharField(max_length=150)
    posicion = models.PositiveSmallIntegerField(default=0)
    pide_texto_libre = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["posicion"]


class TipoVentana(models.TextChoices):
    PICO = "pico"
    NOCTURNO = "nocturno"


class VentanaRecargo(UUIDModel):
    """Peak-hour and night windows. Percentages across active windows are added (Q4)."""

    tipo = models.CharField(max_length=10, choices=TipoVentana.choices)
    desde = models.TimeField()
    hasta = models.TimeField()  # may be earlier than `desde` (crosses midnight)
    pct_maximo = models.DecimalField(max_digits=5, decimal_places=2)  # peak of the smooth curve
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "ventanas de recargo"


class ConfiguracionGlobal(models.Model):
    """Single-row table with every global setting the superuser edits in Central's Control Panel."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)

    # Split over the final price (Q1). Must add up to 100.
    split_socio_pct = models.DecimalField(max_digits=5, decimal_places=2, default=75)
    split_towz_pct = models.DecimalField(max_digits=5, decimal_places=2, default=23)
    split_api_pct = models.DecimalField(max_digits=5, decimal_places=2, default=2)

    # Surcharges (Q4)
    recargo_efectivo_pct = models.DecimalField(max_digits=5, decimal_places=2, default=10)
    fin_semana_activo = models.BooleanField(default=True)
    fin_semana_pct = models.DecimalField(max_digits=5, decimal_places=2, default=10)
    fin_semana_inicio = models.TimeField(default="17:00")  # Friday, start of the evening peak
    fin_semana_fin = models.TimeField(default="05:00")  # Monday
    festivo_activo = models.BooleanField(default=True)
    festivo_pct = models.DecimalField(max_digits=5, decimal_places=2, default=25)

    # Dispatch (Q5)
    anillos_km = models.JSONField(default=default_anillos)
    segundos_por_anillo = models.PositiveSmallIntegerField(default=25)
    busqueda_extendida_min = models.PositiveSmallIntegerField(default=10)
    alerta_central_min = models.PositiveSmallIntegerField(default=3)

    # Cash (Q2)
    efectivo_activo = models.BooleanField(default=True)
    limite_credito_efectivo = models.DecimalField(max_digits=12, decimal_places=2, default=5000)

    # Payouts (Q19). Day of week, Monday = 0.
    payout_dia_semana = models.PositiveSmallIntegerField(default=0)

    # Device location pings (Q12)
    ping_segundos = models.PositiveSmallIntegerField(default=20)
    ping_jitter_activo = models.BooleanField(default=False)
    ping_jitter_min = models.PositiveSmallIntegerField(default=15)
    ping_jitter_max = models.PositiveSmallIntegerField(default=35)

    # Folios (Q6). Prefixes are editable; the counter is daily and shared.
    folio_prefijo_particular = models.CharField(max_length=4, default="TWZ")  # people, insurers, private companies
    folio_prefijo_central = models.CharField(max_length=4, default="TWC")  # orders created by Central dispatch
    folio_prefijo_gobierno = models.CharField(max_length=4, default="TWG")  # government and authorities only

    # Uploaded photos. The apps already shrink them; the server re-encodes as a safety net (strips location data).
    foto_max_mb = models.PositiveSmallIntegerField(default=8)
    foto_lado_max_px = models.PositiveSmallIntegerField(default=1600)
    foto_calidad_jpeg = models.PositiveSmallIntegerField(default=80)

    # Staff
    max_superusuarios = models.PositiveSmallIntegerField(default=2)

    # Feature switches
    voip_activo = models.BooleanField(default=False)  # Phase 2
    login_google = models.BooleanField(default=True)
    login_facebook = models.BooleanField(default=True)
    login_apple = models.BooleanField(default=False)
    facturacion_activa = models.BooleanField(default=True)
    mapas_genericos = models.BooleanField(default=False)

    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "configuración global"
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name="configuracion_una_sola_fila"),
            models.CheckConstraint(
                condition=models.Q(split_socio_pct__gte=0, split_towz_pct__gte=0, split_api_pct__gte=0),
                name="configuracion_split_no_negativo",
            ),
        ]

    def clean(self):
        if self.split_socio_pct + self.split_towz_pct + self.split_api_pct != 100:
            raise ValidationError("El reparto debe sumar 100%.")

    def save(self, *args, **kwargs):
        self.id = 1
        self.full_clean(exclude=["actualizado_en"])
        super().save(*args, **kwargs)

    @classmethod
    def actual(cls):
        obj, _ = cls.objects.get_or_create(id=1)
        return obj


class TipoAgenda(models.TextChoices):
    PROVEEDORES = "proveedores"
    ASEGURADORAS = "aseguradoras"
    DEPENDENCIAS = "dependencias"
    MUNICIPIOS = "municipios"
    CORRALONES = "corralones"
    AGENCIAS = "agencias"


# Extra fields each kind of entry may carry (the labels Central shows in its table)
CAMPOS_AGENDA = {
    TipoAgenda.PROVEEDORES: ("Unidad", "Placas", "Tipo", "CLABE"),
    TipoAgenda.ASEGURADORAS: ("RFC", "Empresa"),
    TipoAgenda.DEPENDENCIAS: ("RFC", "Titular"),
    TipoAgenda.MUNICIPIOS: ("Alcalde",),
    TipoAgenda.CORRALONES: ("Dirección",),
    TipoAgenda.AGENCIAS: ("Marca", "Dirección"),
}


class EntradaAgenda(UUIDModel):
    """Central's address book: tow providers, insurers, authorities, impound lots and dealerships."""

    tipo = models.CharField(max_length=14, choices=TipoAgenda.choices)
    nombre = models.CharField(max_length=150)
    contacto = models.CharField(max_length=40)
    extra = models.JSONField(default=dict, blank=True)
    contactos = models.PositiveIntegerField(default=0)  # times Central reached out; reserved for the "most contacted" ranking
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["tipo", "nombre"]
        verbose_name_plural = "entradas de agenda"

    def __str__(self):
        return f"{self.get_tipo_display()}: {self.nombre}"
