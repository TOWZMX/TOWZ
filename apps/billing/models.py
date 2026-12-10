from django.db import models

from apps.core.models import UUIDModel


class MetodoSat(models.TextChoices):
    PUE = "PUE"
    PPD = "PPD"


class EstatusTimbrado(models.TextChoices):
    PENDIENTE = "pendiente"
    TIMBRADA = "timbrada"
    CANCELANDO = "cancelando"  # cancellation requested; the client or the SAT still has to confirm it
    CANCELADA = "cancelada"
    ERROR = "error"


class FacturaCfdi(UUIDModel):
    """Table 11. CFDI 4.0 invoice for an order. The receptor data is a snapshot taken when requested."""

    # Null only for a monthly global invoice, which covers many orders (`ordenes`) and has no single order.
    orden = models.ForeignKey("orders.Orden", null=True, blank=True, on_delete=models.PROTECT, related_name="facturas")
    ordenes = models.ManyToManyField("orders.Orden", blank=True, related_name="facturas_globales")
    emisor_rfc = models.CharField(max_length=13, blank=True)  # snapshot of the issuer's RFC (settings.CFDI_EMISOR_RFC) when stamped
    receptor_rfc = models.CharField(max_length=13)
    receptor_nombre = models.CharField(max_length=250)
    receptor_cp = models.CharField(max_length=5)
    receptor_regimen = models.CharField(max_length=3)
    uso_cfdi = models.CharField(max_length=4, blank=True)
    uuid_sat = models.CharField(max_length=36, blank=True)
    metodo_sat = models.CharField(max_length=3, choices=MetodoSat.choices, blank=True)
    forma_pago_sat = models.CharField(max_length=2, blank=True)
    estatus_timbrado = models.CharField(max_length=10, choices=EstatusTimbrado.choices, default=EstatusTimbrado.PENDIENTE)
    mes_fiscal = models.CharField(max_length=7, blank=True)  # YYYY-MM
    es_global = models.BooleanField(default=False)  # monthly global invoice for unbilled public tickets
    xml_url = models.URLField(blank=True)
    pdf_url = models.URLField(blank=True)
    rep_uuid_sat = models.CharField(max_length=36, blank=True)  # payment receipt complement (REP 2.0)
    pac_referencia = models.CharField(max_length=80, blank=True)
    es_prueba = models.BooleanField(default=False)  # stamped by the test provider: no fiscal value
    error_pac = models.CharField(max_length=40, blank=True)  # last provider error code, empty when fine

    class Meta:
        verbose_name_plural = "facturas CFDI"
        indexes = [models.Index(fields=["estatus_timbrado", "mes_fiscal"])]
        constraints = [
            models.CheckConstraint(condition=models.Q(orden__isnull=False) | models.Q(es_global=True), name="factura_con_orden_o_global"),
        ]


class ComplementoPago(UUIDModel):
    """REP 2.0 (payment receipt complement) of a PPD invoice: one row per payment received. Issued after Central records the
    payment (the credit client paid by transfer). `parcialidad` and `saldo_anterior` are what the SAT asks for."""

    factura = models.ForeignKey(FacturaCfdi, on_delete=models.PROTECT, related_name="complementos")
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    fecha_pago = models.DateField()
    forma_pago_sat = models.CharField(max_length=2, default="03")  # c_FormaPago: 03 electronic transfer (SPEI)
    referencia = models.CharField(max_length=80, blank=True)  # bank tracking key or reference of the transfer
    parcialidad = models.PositiveSmallIntegerField(default=1)
    saldo_anterior = models.DecimalField(max_digits=12, decimal_places=2)
    estatus_timbrado = models.CharField(max_length=10, choices=EstatusTimbrado.choices, default=EstatusTimbrado.PENDIENTE)
    uuid_sat = models.CharField(max_length=36, blank=True)
    pac_referencia = models.CharField(max_length=80, blank=True)
    es_prueba = models.BooleanField(default=False)
    error_pac = models.CharField(max_length=40, blank=True)
    registrado_por = models.ForeignKey("accounts.Usuario", null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name_plural = "complementos de pago"
        indexes = [models.Index(fields=["factura", "estatus_timbrado"])]


class PagoCredito(UUIDModel):
    """A payment (SPEI transfer) received from an organization for one credit order. Central records it after checking the bank.
    When the payments reach the order's total, the order is marked paid and the owner's share becomes payable."""

    orden = models.ForeignKey("orders.Orden", on_delete=models.PROTECT, related_name="pagos_credito")
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    fecha_pago = models.DateField()
    referencia = models.CharField(max_length=80, blank=True)  # bank tracking key of the transfer
    registrado_por = models.ForeignKey("accounts.Usuario", null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name_plural = "pagos de crédito"
        indexes = [models.Index(fields=["orden"])]


class TipoMovimiento(models.TextChoices):
    COBRO_EFECTIVO = "cobro_efectivo"  # owner collected cash; owes TOWZ its share (positive = owes)
    COMPENSACION_PAYOUT = "compensacion_payout"  # offset against a card payout
    LIQUIDACION = "liquidacion"  # owner paid the balance
    AJUSTE = "ajuste"


class MovimientoCuentaCorriente(UUIDModel):
    """Running account per fleet owner for cash trips. Balance = sum(monto); positive means the owner owes TOWZ."""

    organizacion = models.ForeignKey("accounts.Organizacion", on_delete=models.PROTECT, related_name="movimientos")
    orden = models.ForeignKey("orders.Orden", null=True, blank=True, on_delete=models.PROTECT, related_name="movimientos")
    pago = models.ForeignKey("PagoSocio", null=True, blank=True, on_delete=models.PROTECT, related_name="movimientos")
    tipo = models.CharField(max_length=20, choices=TipoMovimiento.choices)
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    nota = models.CharField(max_length=250, blank=True)

    class Meta:
        indexes = [models.Index(fields=["organizacion", "creado_en"])]


class EstatusPagoSocio(models.TextChoices):
    PENDIENTE = "pendiente"
    PROGRAMADO = "programado"
    DISPERSADO = "dispersado"
    FALLIDO = "fallido"
    RETENIDO = "retenido"  # held: the owner has no CLABE yet. Released by itself once one is saved.


class PagoSocio(UUIDModel):
    """Weekly payout to a fleet owner by SPEI (Conekta). Net = gross - cash balance offset."""

    organizacion = models.ForeignKey("accounts.Organizacion", on_delete=models.PROTECT, related_name="pagos")
    periodo_inicio = models.DateField()
    periodo_fin = models.DateField()
    monto_bruto = models.DecimalField(max_digits=12, decimal_places=2)
    compensacion_efectivo = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    monto_neto = models.DecimalField(max_digits=12, decimal_places=2)
    estatus = models.CharField(max_length=12, choices=EstatusPagoSocio.choices, default=EstatusPagoSocio.PENDIENTE)
    conekta_referencia = models.CharField(max_length=80, blank=True)
    clabe_destino = models.CharField(max_length=18, blank=True)  # snapshot; empty while the payout is held

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organizacion", "periodo_inicio", "periodo_fin"], name="pago_socio_un_periodo"),
        ]


class ConfiguracionFiscal(models.Model):
    """Single row with the fiscal defaults used to stamp invoices. The superuser edits it in Central's Control Panel.

    It lives in billing, next to the code that uses it, and not in ConfiguracionGlobal: it only matters to invoicing and
    keeps the pricing settings migration history untouched. The environment variables only seed the first row."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    clave_prod_serv = models.CharField("Clave SAT de producto o servicio", max_length=8, default="78101803")
    clave_unidad = models.CharField("Clave SAT de unidad", max_length=3, default="E48")
    precio_incluye_iva = models.BooleanField("El precio al cliente ya incluye el IVA", default=True)

    class Meta:
        verbose_name_plural = "configuración fiscal"

    def __str__(self):
        return "Configuración fiscal"

    @classmethod
    def actual(cls):
        from django.conf import settings

        obj, _ = cls.objects.get_or_create(id=1, defaults={
            "clave_prod_serv": settings.CFDI_CLAVE_PROD_SERV, "clave_unidad": settings.CFDI_CLAVE_UNIDAD,
            "precio_incluye_iva": settings.CFDI_PRECIO_INCLUYE_IVA,
        })
        return obj
