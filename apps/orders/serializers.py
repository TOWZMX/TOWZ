from decimal import Decimal

from rest_framework import serializers

from apps.accounts.models import RolUsuario
from apps.catalogs.models import MotivoCancelacion, UnidadTarifa

from apps.archivos.models import Proposito
from apps.archivos.validacion import resolver

from .models import CategoriaServicio, ManiobraEvidencia, MetodoPago, Orden
from .services import alerta_central, busqueda_agotada, segundos_buscando

# What each kind of viewer may see of an order. Money columns are absent (not blanked) for roles that must not see them.
BASE = [
    "id", "folio_global", "estatus", "categoria_servicio", "tipo_unidad", "origen_direccion", "origen_lat", "origen_lng",
    "destino_direccion", "destino_lat", "destino_lng", "destino_tipo", "destino_detalle", "distancia_estimada_km",
    "ts_solicitud", "ts_aceptacion", "ts_inicio_maniobra", "ts_fin", "metodo_pago", "cliente_info", "operador_info", "unidad_info",
]
VISTAS = {
    "cliente": BASE + ["total_final", "estatus_pago", "share_token", "cancelacion_cargo", "cancelacion_regla", "calificacion_estrellas",
                       "calificacion_comentario", "busqueda_agotada", "foto_contexto_cliente_url", "ruta_recorrida", "ruta_restante"],
    "operador": BASE + ["total_final", "payout_operador_monto", "cancelacion_cargo", "foto_contexto_cliente_url", "ruta_restante"],
    "socio": BASE + ["total_final", "payout_socio_monto", "payout_operador_monto", "cancelacion_cargo"],
    "restringido": BASE,
    "admin": BASE + [
        "share_token", "canal_origen", "organizacion_cliente", "organizacion_socio", "subtotal_base", "porcentaje_extra_aplicado",
        "sobrecargo_efectivo_monto", "total_final", "desglose_precio", "estatus_pago", "monto_capturado", "payout_socio_monto",
        "payout_towz_monto", "payout_api_monto", "payout_operador_monto", "payout_estatus", "cancelacion_cargo", "cancelacion_regla",
        "cancelacion_razon", "cancelado_por", "monto_reembolsado", "pago_pendiente", "pago_error", "calificacion_estrellas", "calificacion_comentario", "operadores_excluidos",
        "segundos_buscando", "alerta_central", "busqueda_agotada", "folio_oficio", "foto_contexto_cliente_url",
    ],
}


def vista_de(usuario) -> str:
    return {
        RolUsuario.CLIENTE: "cliente", RolUsuario.OPERADOR: "operador", RolUsuario.SOCIO_FLOTILLA: "socio",
        RolUsuario.ADMIN: "admin", RolUsuario.SUPERUSUARIO: "admin",
    }.get(usuario.rol, "restringido")


class OrdenSerializer(serializers.ModelSerializer):
    cliente_info = serializers.SerializerMethodField()
    operador_info = serializers.SerializerMethodField()
    unidad_info = serializers.SerializerMethodField()
    segundos_buscando = serializers.SerializerMethodField()
    alerta_central = serializers.SerializerMethodField()
    busqueda_agotada = serializers.SerializerMethodField()

    class Meta:
        model = Orden
        fields = sorted({f for v in VISTAS.values() for f in v})
        read_only_fields = fields

    def get_cliente_info(self, o) -> dict:
        # Only the first name: the phone is never exposed between client and operator.
        return {"nombre_pila": o.cliente.nombre_pila}

    def get_operador_info(self, o) -> dict | None:
        if not o.operador_id:
            return None
        return {"nombre_pila": o.operador.nombre_pila, "avatar_url": o.operador.avatar_url}

    def get_unidad_info(self, o) -> dict | None:
        u = o.unidad
        if not u:
            return None
        return {"placas": u.placas, "marca_modelo_anio": u.marca_modelo_anio, "numero_economico": u.numero_economico,
                "lat": u.lat, "lng": u.lng, "ultimo_ping_ts": u.ultimo_ping_ts}

    def get_segundos_buscando(self, o) -> int | None:
        return int(segundos_buscando(o)) if o.estatus == "buscando" else None

    def get_alerta_central(self, o) -> bool:
        return alerta_central(o)

    def get_busqueda_agotada(self, o) -> bool:
        return o.estatus == "buscando" and busqueda_agotada(o)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        permitidos = set(VISTAS[self.context.get("vista", "restringido")])
        return {k: v for k, v in data.items() if k in permitidos}


class CotizarSerializer(serializers.Serializer):
    tipo_unidad = serializers.PrimaryKeyRelatedField(queryset=UnidadTarifa.objects.filter(activo=True))
    distancia_km = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal("0"))
    metodo_pago = serializers.ChoiceField(choices=MetodoPago.choices, default=MetodoPago.CONEKTA_TARJETA)
    origen_lat = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    origen_lng = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    destino_lat = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    destino_lng = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)


class CrearOrdenSerializer(CotizarSerializer):
    categoria_servicio = serializers.ChoiceField(choices=CategoriaServicio.choices, default=CategoriaServicio.TRASLADO)
    origen_direccion = serializers.CharField(max_length=300)
    origen_lat = serializers.DecimalField(max_digits=9, decimal_places=6)
    origen_lng = serializers.DecimalField(max_digits=9, decimal_places=6)
    destino_direccion = serializers.CharField(max_length=300)
    destino_lat = serializers.DecimalField(max_digits=9, decimal_places=6)
    destino_lng = serializers.DecimalField(max_digits=9, decimal_places=6)
    destino_tipo = serializers.CharField(max_length=40, required=False, allow_blank=True)
    destino_detalle = serializers.CharField(max_length=300, required=False, allow_blank=True)
    foto_contexto_cliente_url = serializers.URLField(required=False, allow_blank=True)
    # Card payments: the app turns the card into a token with Conekta's public key; the number never reaches us.
    token_tarjeta = serializers.CharField(required=False, allow_blank=True, max_length=120)
    # ...or one of the client's saved cards, or a token plus "save this card" (a token is single use, so the card is
    # saved first and then charged).
    tarjeta_id = serializers.IntegerField(required=False)
    guardar_tarjeta = serializers.BooleanField(required=False, default=False)

    def validate_foto_contexto_cliente_url(self, v):
        return resolver(v, self.context["request"], {Proposito.CONTEXTO}) if v else ""


def normalizar_telefono(v: str) -> str:
    """Mexican numbers: keep digits, drop a leading 52, require 10 digits."""
    d = "".join(c for c in v if c.isdigit())
    if len(d) == 12 and d.startswith("52"):
        d = d[2:]
    if len(d) != 10:
        raise serializers.ValidationError("El teléfono debe tener 10 dígitos.")
    return d


class CentralCotizarSerializer(serializers.Serializer):
    tipo_unidad = serializers.PrimaryKeyRelatedField(queryset=UnidadTarifa.objects.filter(activo=True))
    distancia_km = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal("0"))
    metodo_pago = serializers.ChoiceField(choices=[MetodoPago.EFECTIVO, MetodoPago.CREDITO_PPD], default=MetodoPago.EFECTIVO)
    origen_lat = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    origen_lng = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    destino_lat = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    destino_lng = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    organizacion_cliente = serializers.UUIDField(required=False)


class CentralCrearOrdenSerializer(CentralCotizarSerializer):
    """A service taken by phone. The caller needs no email and no account."""

    nombre_pila = serializers.CharField(max_length=100)
    apellidos = serializers.CharField(max_length=150, required=False, allow_blank=True)
    telefono = serializers.CharField(max_length=20)
    categoria_servicio = serializers.ChoiceField(choices=CategoriaServicio.choices, default=CategoriaServicio.TRASLADO)
    origen_direccion = serializers.CharField(max_length=300)
    origen_lat = serializers.DecimalField(max_digits=9, decimal_places=6)
    origen_lng = serializers.DecimalField(max_digits=9, decimal_places=6)
    destino_direccion = serializers.CharField(max_length=300)
    destino_lat = serializers.DecimalField(max_digits=9, decimal_places=6)
    destino_lng = serializers.DecimalField(max_digits=9, decimal_places=6)
    destino_tipo = serializers.CharField(max_length=40, required=False, allow_blank=True)
    destino_detalle = serializers.CharField(max_length=300, required=False, allow_blank=True)
    folio_oficio = serializers.CharField(max_length=60, required=False, allow_blank=True)

    def validate_telefono(self, v):
        return normalizar_telefono(v)


class ReembolsoSerializer(serializers.Serializer):
    monto = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, min_value=Decimal("0.01"))
    razon = serializers.CharField(max_length=200, required=False, default="requested_by_client")


class AceptarSerializer(serializers.Serializer):
    unidad = serializers.UUIDField()


class AvanzarSerializer(serializers.Serializer):
    estatus = serializers.ChoiceField(choices=["en_origen", "maniobra", "en_traslado", "descenso", "completada"])
    lat = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    lng = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)


class CancelarSerializer(serializers.Serializer):
    motivo = serializers.PrimaryKeyRelatedField(queryset=MotivoCancelacion.objects.filter(activo=True), required=False)
    razon = serializers.CharField(max_length=300, required=False, allow_blank=True)

    def validate(self, d):
        m = d.get("motivo")
        if m and m.pide_texto_libre and not d.get("razon"):
            raise serializers.ValidationError({"razon": "Escribe el motivo."})
        return d


class CalificarSerializer(serializers.Serializer):
    estrellas = serializers.IntegerField(min_value=1, max_value=5)
    comentario = serializers.CharField(max_length=500, required=False, allow_blank=True)


class AsignarSerializer(serializers.Serializer):
    unidad = serializers.UUIDField()


class EvidenciaSerializer(serializers.ModelSerializer):
    """Every photo link must be a file this operator uploaded to TOWZ for this order."""

    CAMPOS_FOTO = ["foto_placa_url", "foto_frente_url", "foto_izquierdo_url", "foto_trasero_url", "foto_derecho_url"]

    class Meta:
        model = ManiobraEvidencia
        exclude = ["orden"]

    def validate(self, d):
        req, orden = self.context.get("request"), self.context.get("orden")
        if req is None:
            return d
        errores = {}

        def comprobar(campo, valor, propositos):
            try:
                return resolver(valor, req, propositos, orden)
            except serializers.ValidationError as e:
                errores[campo] = e.detail
                return valor

        for campo in self.CAMPOS_FOTO:
            if campo in d:
                d[campo] = comprobar(campo, d[campo], {Proposito.EVIDENCIA})
        if d.get("firma_cliente_url"):
            d["firma_cliente_url"] = comprobar("firma_cliente_url", d["firma_cliente_url"], {Proposito.FIRMA})
        if "fotos_adicionales_urls" in d:
            d["fotos_adicionales_urls"] = [comprobar("fotos_adicionales_urls", u, {Proposito.EVIDENCIA}) for u in d["fotos_adicionales_urls"]]
        if errores:
            raise serializers.ValidationError(errores)
        return d
        for campo in self.CAMPOS_FOTO:
            if campo in d:
                d[campo] = resolver(d[campo], req, {Proposito.EVIDENCIA}, orden)
        if d.get("firma_cliente_url"):
            d["firma_cliente_url"] = resolver(d["firma_cliente_url"], req, {Proposito.FIRMA}, orden)
        if "fotos_adicionales_urls" in d:
            d["fotos_adicionales_urls"] = [resolver(u, req, {Proposito.EVIDENCIA}, orden) for u in d["fotos_adicionales_urls"]]
        return d
