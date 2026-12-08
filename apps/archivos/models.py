import secrets

from django.db import models

from apps.core.models import UUIDModel


class Proposito(models.TextChoices):
    EVIDENCIA = "evidencia"  # maneuver photos
    FIRMA = "firma"  # client's signature
    CONTEXTO = "contexto"  # photo the client attaches when requesting
    CHAT = "chat"


def nuevo_token():
    return secrets.token_urlsafe(24)


class Archivo(UUIDModel):
    """An uploaded, re-encoded image. The bytes live in the private bucket; this row is the index.

    The public address is /api/archivos/<id>/<token>/ . The token is random and unguessable (same idea as the tracking link),
    so the web apps can show the photo in an <img> tag without an Authorization header.
    """

    subida_por = models.ForeignKey("accounts.Usuario", null=True, on_delete=models.SET_NULL, related_name="archivos")
    proposito = models.CharField(max_length=10, choices=Proposito.choices)
    orden = models.ForeignKey("orders.Orden", null=True, blank=True, on_delete=models.SET_NULL, related_name="archivos")
    clave = models.CharField(max_length=200)  # name inside the bucket
    token = models.CharField(max_length=40, default=nuevo_token, editable=False)
    bytes = models.PositiveIntegerField()
    ancho = models.PositiveSmallIntegerField()
    alto = models.PositiveSmallIntegerField()

    class Meta:
        verbose_name_plural = "archivos"
        indexes = [models.Index(fields=["orden"]), models.Index(fields=["subida_por", "-creado_en"])]

    def ruta(self) -> str:
        return f"/api/archivos/{self.id}/{self.token}/"
