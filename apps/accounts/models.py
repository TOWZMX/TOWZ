from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models, transaction

from apps.core.models import UUIDModel
from apps.core.validators import clabe_validator, rfc_validator


class TipoEntidad(models.TextChoices):
    FLOTILLA = "flotilla"
    GOBIERNO = "gobierno"
    AUTORIDAD = "autoridad"
    ASEGURADORA = "aseguradora"
    EMPRESA = "empresa"


class MetodoPagoAutorizado(models.TextChoices):
    TARJETA = "tarjeta_digital"
    EFECTIVO = "efectivo"
    CREDITO = "credito_ppd_transferencia"


class PayoutOperadorTipo(models.TextChoices):
    PORCENTAJE = "porcentaje"
    CUOTA_FIJA = "cuota_fija"
    MANUAL_EFECTIVO = "manual_efectivo"


class Organizacion(UUIDModel):
    """Table 1. Fleet owners, government, authorities, insurers and companies."""

    tipo_entidad = models.CharField(max_length=20, choices=TipoEntidad.choices)
    nombre_comercial = models.CharField(max_length=200)
    razon_social = models.CharField(max_length=250)
    rfc = models.CharField(max_length=13, validators=[rfc_validator])
    csf_url = models.URLField(blank=True)
    logo_url = models.URLField(blank=True)
    # Row-level security: required for government and authorities.
    municipio_jurisdiccion = models.CharField(max_length=120, blank=True)
    # Row-level security for insurers and companies, e.g. ["@qualitas.com.mx"].
    dominios_correo = models.JSONField(default=list, blank=True)
    clabe_interbancaria = models.CharField(max_length=18, blank=True, validators=[clabe_validator])
    metodo_pago_autorizado = models.CharField(
        max_length=30, choices=MetodoPagoAutorizado.choices, default=MetodoPagoAutorizado.TARJETA
    )
    # Fleet only. Owner-to-operator share, always taken out of the owner's 75%.
    payout_operador_tipo = models.CharField(max_length=20, choices=PayoutOperadorTipo.choices, blank=True)
    payout_operador_valor = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    payout_dispersion_auto = models.BooleanField(default=False)
    requiere_folio_oficio = models.BooleanField(default=False)
    contrato_url = models.URLField(blank=True)
    contrato_vigencia = models.DateField(null=True, blank=True)
    # Fleet only. Overrides the global cash credit limit when set.
    limite_credito_efectivo = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    efectivo_suspendido = models.BooleanField(default=False)
    # An admin switched cash off by hand. Paying the balance down never lifts it: only an admin does.
    bloqueo_manual = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "organizaciones"
        indexes = [models.Index(fields=["tipo_entidad", "activo"])]

    def __str__(self):
        return self.nombre_comercial

    def clean(self):
        if self.tipo_entidad in (TipoEntidad.GOBIERNO, TipoEntidad.AUTORIDAD) and not self.municipio_jurisdiccion:
            raise ValidationError({"municipio_jurisdiccion": "Obligatorio para gobierno y autoridad."})
        if self.tipo_entidad != TipoEntidad.FLOTILLA and self.payout_operador_tipo:
            raise ValidationError({"payout_operador_tipo": "Solo aplica a flotillas."})


class RolUsuario(models.TextChoices):
    SUPERUSUARIO = "superusuario"
    ADMIN = "admin"
    SERVICIO_CLIENTE = "servicio_cliente"
    CONSULTOR = "consultor"
    VIEWER_GOBIERNO = "viewer_gobierno"
    VIEWER_EMPRESA = "viewer_empresa"
    SOCIO_FLOTILLA = "socio_flotilla"
    OPERADOR = "operador"
    CLIENTE = "cliente"


ROLES_STAFF = {RolUsuario.SUPERUSUARIO, RolUsuario.ADMIN, RolUsuario.SERVICIO_CLIENTE, RolUsuario.CONSULTOR}


DOMINIO_SIN_CORREO = "sin-correo.towz.invalid"  # reserved TLD (RFC 6761): never deliverable


class UsuarioManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, correo, password=None, **extra):
        if not correo:
            raise ValueError("El correo es obligatorio.")
        user = self.model(correo=self.normalize_email(correo).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_cliente_telefonico(self, nombre_pila, telefono, apellidos=""):
        """Client taken by phone. Cannot sign in; Central owns the record until the person registers."""
        import uuid

        u = self.model(
            correo=f"tel-{uuid.uuid4().hex}@{DOMINIO_SIN_CORREO}", nombre_pila=nombre_pila, apellidos=apellidos,
            telefono=telefono, rol=RolUsuario.CLIENTE, sin_cuenta=True, acceso_app_cliente=False,
        )
        u.set_unusable_password()
        u.save(using=self._db)
        return u

    def create_superuser(self, correo, password=None, **extra):
        extra.setdefault("rol", RolUsuario.SUPERUSUARIO)
        extra.setdefault("is_superuser", True)
        extra.setdefault("nombre_pila", "Admin")
        return self.create_user(correo, password, **extra)


class Usuario(UUIDModel, AbstractBaseUser, PermissionsMixin):
    """Table 2. One account per person, merged across login methods."""

    organizacion = models.ForeignKey(Organizacion, null=True, blank=True, on_delete=models.PROTECT, related_name="usuarios")
    parent_socio = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="operadores")
    rol = models.CharField(max_length=20, choices=RolUsuario.choices, default=RolUsuario.CLIENTE)
    nombre_pila = models.CharField(max_length=100)
    apellidos = models.CharField(max_length=150, blank=True)
    correo = models.EmailField(unique=True)
    correo_verificado = models.BooleanField(default=False)
    telefono = models.CharField(max_length=20, blank=True)
    avatar_url = models.URLField(blank=True)
    rfc_facturacion = models.CharField(max_length=13, blank=True, validators=[rfc_validator])
    permiso_facturacion = models.BooleanField(default=False)
    acceso_app_cliente = models.BooleanField(default=True)
    acceso_portal_viewer = models.BooleanField(default=False)
    es_operador_activo = models.BooleanField(default=False)
    licencia_numero = models.CharField(max_length=40, blank=True)
    licencia_vigencia = models.DateField(null=True, blank=True)
    clabe_operador = models.CharField(max_length=18, blank=True, validators=[clabe_validator])
    requiere_cambio_password = models.BooleanField(default=False)
    # A client created by Central from a phone call: no email, no password, cannot sign in. Placeholder correo ends in .invalid.
    sin_cuenta = models.BooleanField(default=False)
    # Operators created by an owner stay pending until Central approves them.
    pendiente_validacion = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)

    objects = UsuarioManager()
    USERNAME_FIELD = "correo"
    REQUIRED_FIELDS = ["nombre_pila"]

    class Meta:
        verbose_name_plural = "usuarios"
        indexes = [models.Index(fields=["rol", "activo"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(parent_socio__isnull=True) | models.Q(rol="operador"),
                name="usuario_parent_socio_solo_operador",
            ),
            models.CheckConstraint(
                condition=models.Q(sin_cuenta=False) | models.Q(rol="cliente"), name="usuario_sin_cuenta_solo_cliente",
            ),
        ]

    def __str__(self):
        return f"{self.nombre_pila} <{self.correo}>"

    @property
    def is_active(self):
        return self.activo

    @property
    def is_staff(self):
        return self.rol in ROLES_STAFF

    def save(self, *args, **kwargs):
        self.correo = self.correo.lower()
        if self.rol == RolUsuario.SUPERUSUARIO:
            from apps.catalogs.models import ConfiguracionGlobal

            maximo = ConfiguracionGlobal.actual().max_superusuarios
            with transaction.atomic():
                others = Usuario.objects.select_for_update().filter(rol=RolUsuario.SUPERUSUARIO, activo=True).exclude(pk=self.pk)
                if self.activo and others.count() >= maximo:
                    raise ValidationError(f"Máximo {maximo} superusuarios activos.")
                return super().save(*args, **kwargs)
        return super().save(*args, **kwargs)


class SocialIdentity(UUIDModel):
    """Links a Google or Facebook identity to the single account of a person."""

    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name="identidades_sociales")
    proveedor = models.CharField(max_length=20)  # "google" | "facebook"
    subject = models.CharField(max_length=120)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["proveedor", "subject"], name="identidad_social_unica")]


class Sugerencia(UUIDModel):
    """Buzón de sugerencias. Written from Cliente's profile, read only by superusers in Central's Panel."""

    usuario = models.ForeignKey(Usuario, on_delete=models.PROTECT, related_name="sugerencias")
    texto = models.TextField(max_length=2000)
    leida = models.BooleanField(default=False)
    leida_por = models.ForeignKey(Usuario, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    leida_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creado_en"]
        verbose_name_plural = "sugerencias"

    def __str__(self):
        return f"{self.usuario_id} {self.texto[:40]}"
