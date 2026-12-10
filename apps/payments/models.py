from django.conf import settings
from django.db import models


class ConektaEvento(models.Model):
    """Audit trail of webhook notifications. The payload itself is not trusted or stored: we re-read the order."""

    id = models.BigAutoField(primary_key=True)
    tipo = models.CharField(max_length=60)
    conekta_order_id = models.CharField(max_length=80, blank=True)
    resultado = models.CharField(max_length=60, blank=True)
    recibido_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["conekta_order_id"])]


class ClienteConekta(models.Model):
    """The client's customer record at Conekta. Only its id is kept: it holds the saved cards on Conekta's side."""

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="conekta")
    conekta_customer_id = models.CharField(max_length=80, unique=True)
    creado_en = models.DateTimeField(auto_now_add=True)


class TarjetaGuardada(models.Model):
    """What we show about a saved card: brand, last four digits and expiry. Never the number or the CVV: the card
    itself lives at Conekta as a payment source and is charged by its id."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="tarjetas")
    conekta_source_id = models.CharField(max_length=80, unique=True)
    marca = models.CharField(max_length=30, blank=True)
    ultimos4 = models.CharField(max_length=4)
    exp_mes = models.PositiveSmallIntegerField(null=True, blank=True)
    exp_anio = models.PositiveSmallIntegerField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en"]
