from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .access import APPS, roles_asignables
from .models import Organizacion, Usuario


class UsuarioPropioSerializer(serializers.ModelSerializer):
    """What a person sees about themselves."""

    class Meta:
        model = Usuario
        fields = [
            "id", "correo", "correo_verificado", "rol", "nombre_pila", "apellidos", "telefono", "avatar_url",
            "rfc_facturacion", "organizacion", "permiso_facturacion", "es_operador_activo",
            "licencia_numero", "licencia_vigencia", "requiere_cambio_password", "pendiente_validacion",
        ]
        read_only_fields = [f for f in fields if f not in ("nombre_pila", "apellidos", "telefono", "avatar_url", "rfc_facturacion")]


class UsuarioAdminSerializer(serializers.ModelSerializer):
    """Full view for admin and superusuario."""

    class Meta:
        model = Usuario
        fields = [
            "id", "correo", "correo_verificado", "rol", "organizacion", "parent_socio", "nombre_pila", "apellidos",
            "telefono", "avatar_url", "rfc_facturacion", "permiso_facturacion", "acceso_app_cliente",
            "acceso_portal_viewer", "es_operador_activo", "licencia_numero", "licencia_vigencia", "clabe_operador",
            "requiere_cambio_password", "pendiente_validacion", "activo", "creado_en",
        ]
        read_only_fields = ["id", "correo", "correo_verificado", "creado_en", "requiere_cambio_password"]


class UsuarioRestringidoSerializer(serializers.ModelSerializer):
    """servicio_cliente and consultor: first name only. Surnames, phone, email, RFC, CLABE and license
    are never serialized, so they cannot leak by any client-side filtering mistake."""

    class Meta:
        model = Usuario
        fields = ["id", "rol", "nombre_pila", "organizacion", "es_operador_activo", "activo"]
        read_only_fields = fields


class UsuarioCrearSerializer(serializers.ModelSerializer):
    """Admin and superusuario create an account. No password is chosen: the person gets an invitation email."""

    class Meta:
        model = Usuario
        fields = [
            "correo", "rol", "nombre_pila", "apellidos", "telefono", "organizacion", "parent_socio",
            "permiso_facturacion", "acceso_app_cliente", "acceso_portal_viewer", "es_operador_activo",
            "licencia_numero", "licencia_vigencia", "clabe_operador", "rfc_facturacion",
        ]

    def validate_correo(self, v):
        v = v.lower()
        if Usuario.objects.filter(correo=v).exists():
            raise serializers.ValidationError("Ya existe una cuenta con ese correo.")
        return v

    def validate_rol(self, v):
        if v not in roles_asignables(self.context["request"].user.rol):
            raise serializers.ValidationError("No tienes permiso para crear ese rol.")
        return v


class UsuarioActualizarSerializer(UsuarioAdminSerializer):
    def validate_rol(self, v):
        if v not in roles_asignables(self.context["request"].user.rol):
            raise serializers.ValidationError("No tienes permiso para asignar ese rol.")
        return v


def _validar_password(valor, usuario=None):
    try:
        validate_password(valor, usuario)
    except DjangoValidationError as e:
        raise serializers.ValidationError(list(e.messages))
    return valor


class RegistroSerializer(serializers.Serializer):
    correo = serializers.EmailField()
    password = serializers.CharField(write_only=True)
    nombre_pila = serializers.CharField(max_length=100)
    apellidos = serializers.CharField(max_length=150, required=False, allow_blank=True)
    telefono = serializers.CharField(max_length=20, required=False, allow_blank=True)

    def validate_password(self, v):
        return _validar_password(v)


class LoginSerializer(serializers.Serializer):
    correo = serializers.EmailField()
    password = serializers.CharField()
    app = serializers.ChoiceField(choices=APPS)


class SocialSerializer(serializers.Serializer):
    token = serializers.CharField()
    app = serializers.ChoiceField(choices=APPS, default="cliente")


class TokenSerializer(serializers.Serializer):
    token = serializers.CharField()


class CorreoSerializer(serializers.Serializer):
    correo = serializers.EmailField()


class CambiarPasswordSerializer(serializers.Serializer):
    password_actual = serializers.CharField()
    password_nueva = serializers.CharField()

    def validate_password_nueva(self, v):
        return _validar_password(v, self.context["request"].user)


class RestablecerSerializer(serializers.Serializer):
    token = serializers.CharField()
    password_nueva = serializers.CharField()

    def validate_password_nueva(self, v):
        return _validar_password(v)


class EliminarCuentaSerializer(serializers.Serializer):
    confirmacion = serializers.CharField()
    password = serializers.CharField(required=False, allow_blank=True)
