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
