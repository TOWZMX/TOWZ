from django.conf import settings
from django.db import models

from apps.core.models import UUIDModel


class Plataforma(models.TextChoices):
    ANDROID = "android"
    IOS = "ios"
    WEB = "web"


class DispositivoPush(UUIDModel):
    """A phone or browser that can receive pushes. The token is the provider's address for it; a token belongs to one
    person at a time, so signing in with another account on the same phone moves it."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="dispositivos_push")
    token = models.CharField(max_length=512, unique=True)
    plataforma = models.CharField(max_length=10, choices=Plataforma.choices)
    app = models.CharField(max_length=10)  # cliente | drive | central
    activo = models.BooleanField(default=True)  # switched off when the provider says the token is no longer valid
    ultimo_uso = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "dispositivos push"
        indexes = [models.Index(fields=["usuario", "activo"])]


class EnvioPush(UUIDModel):
    """One notification we tried to send to one person. Kept as a trace, not as an inbox."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="envios_push")
    evento = models.CharField(max_length=40)
    orden_id = models.UUIDField(null=True, blank=True)
    titulo = models.CharField(max_length=120)
    cuerpo = models.CharField(max_length=300)
    dispositivos = models.PositiveSmallIntegerField(default=0)
    enviados = models.PositiveSmallIntegerField(default=0)
    invalidos = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=60, blank=True)

    class Meta:
        verbose_name_plural = "envíos push"
        indexes = [models.Index(fields=["usuario", "creado_en"])]


class AvisoUnico(UUIDModel):
    """Claim that this person was already told about this event of this order (for example 'oferta_nueva').
    The unique constraint is what makes two overlapping runs safe: only the one that creates the row sends the push."""

    evento = models.CharField(max_length=40)
    orden_id = models.UUIDField()
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="avisos_unicos")

    class Meta:
        verbose_name_plural = "avisos únicos"
        constraints = [models.UniqueConstraint(fields=["evento", "orden_id", "usuario"], name="aviso_unico_por_orden_y_persona")]
