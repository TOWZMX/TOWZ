from django.db import models
from django.utils import timezone


class AppOrigen(models.TextChoices):
    CENTRAL = "central"
    DRIVE = "drive"
    CLIENTE = "cliente"
    SISTEMA = "sistema"


class AuditoriaQuerySet(models.QuerySet):
    """Bulk update and delete would skip the guards on save() and delete(), so they are refused too."""

    def update(self, **kwargs):
        raise ValueError("Los registros de auditoría no se modifican.")

    def delete(self):
        raise ValueError("Los registros de auditoría no se eliminan.")


class AuditoriaLog(models.Model):
    """Table 12. Append-only trail: lookups by viewers, refunds, role changes, price changes."""

    id = models.BigAutoField(primary_key=True)
    ts = models.DateTimeField(default=timezone.now)
    usuario = models.ForeignKey("accounts.Usuario", null=True, blank=True, on_delete=models.SET_NULL)
    usuario_rol = models.CharField(max_length=20, blank=True)  # snapshot, survives role changes
    app_origen = models.CharField(max_length=10, choices=AppOrigen.choices)
    accion = models.CharField(max_length=120)
    folio_relacionado = models.CharField(max_length=20, blank=True)
    placa_consultada = models.CharField(max_length=15, blank=True)
    detalle = models.JSONField(default=dict, blank=True)

    objects = AuditoriaQuerySet.as_manager()

    class Meta:
        verbose_name_plural = "auditoría"
        indexes = [models.Index(fields=["-ts"]), models.Index(fields=["usuario", "-ts"]), models.Index(fields=["accion", "-ts"])]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError("Los registros de auditoría no se modifican.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Los registros de auditoría no se eliminan.")
