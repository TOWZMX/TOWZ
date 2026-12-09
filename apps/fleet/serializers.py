from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from . import documentos
from .models import EstatusUnidad, UnidadFlotilla


class UnidadSerializer(serializers.ModelSerializer):
    # Warnings for Drive: expired, expiring soon or missing documents of this unit and its operator, and whether they block work.
    documentos = serializers.SerializerMethodField()
    bloqueada_por_documentos = serializers.SerializerMethodField()

    class Meta:
        model = UnidadFlotilla
        fields = ["id", "numero_economico", "tipo_unidad", "marca_modelo_anio", "placas", "foto_url", "estatus_operativo",
                  "lat", "lng", "velocidad_kmh", "ultimo_ping_ts", "documentos", "bloqueada_por_documentos"]
        read_only_fields = fields

    def get_documentos(self, u) -> list[dict]:
        return documentos.detalle_para_api(documentos.avisos(u.operador_actual, u))

    def get_bloqueada_por_documentos(self, u) -> bool:
        return bool(documentos.bloqueantes(u.operador_actual, u))


class PingSerializer(serializers.Serializer):
    lat = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-90, max_value=90)
    lng = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-180, max_value=180)
    velocidad_kmh = serializers.DecimalField(max_digits=5, decimal_places=1, required=False, allow_null=True)
    ts = serializers.DateTimeField()  # device time: offline queues send late

    def validate_ts(self, v):
        if v > timezone.now() + timedelta(minutes=5):
            raise serializers.ValidationError("La hora del dispositivo está en el futuro.")
        return v


class UbicacionLoteSerializer(serializers.Serializer):
    unidad = serializers.UUIDField()
    pings = PingSerializer(many=True, allow_empty=False, max_length=500)


class EstatusUnidadSerializer(serializers.Serializer):
    unidad = serializers.UUIDField()
    estatus_operativo = serializers.ChoiceField(choices=[
        EstatusUnidad.DISPONIBLE, EstatusUnidad.DESCONECTADO, EstatusUnidad.PAUSA_COMBUSTIBLE,
        EstatusUnidad.PAUSA_TECNICA, EstatusUnidad.FALLA,
    ])
