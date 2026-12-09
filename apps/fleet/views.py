from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import RolUsuario
from apps.accounts.permissions import rol_requerido
from apps.orders.models import EstatusOrden, Orden

from . import documentos
from . import serializers as sz
from .models import EstatusUnidad, UbicacionPing, UnidadFlotilla

EsOperador = rol_requerido(RolUsuario.OPERADOR, RolUsuario.SOCIO_FLOTILLA)
EN_SERVICIO = (EstatusUnidad.EN_RUTA_ORIGEN, EstatusUnidad.EN_MANIOBRA, EstatusUnidad.EN_RUTA_DESTINO)


class MisUnidadesView(APIView):
    permission_classes = [EsOperador]

    @extend_schema(responses=sz.UnidadSerializer(many=True))
    def get(self, request):
        qs = UnidadFlotilla.objects.filter(operador_actual=request.user, activo=True)
        return Response(sz.UnidadSerializer(qs, many=True).data)


class UbicacionView(APIView):
    """Batch of GPS fixes from the Drive app. The offline queue sends old fixes with their original device time."""

    permission_classes = [EsOperador]

    @extend_schema(request=sz.UbicacionLoteSerializer, responses={201: None})
    def post(self, request):
        s = sz.UbicacionLoteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        with transaction.atomic():
            unidad = UnidadFlotilla.objects.select_for_update().filter(pk=s.validated_data["unidad"], operador_actual=request.user).first()
            if unidad is None:
                return Response({"codigo": "unidad_no_es_tuya"}, status=403)
            activa = Orden.objects.filter(unidad=unidad, operador=request.user).exclude(
                estatus__in=[EstatusOrden.BUSCANDO, EstatusOrden.COMPLETADA, EstatusOrden.LIQUIDADA, EstatusOrden.CANCELADA]).first()
            pings = sorted(s.validated_data["pings"], key=lambda p: p["ts"])
            UbicacionPing.objects.bulk_create([
                UbicacionPing(unidad=unidad, orden=activa, lat=p["lat"], lng=p["lng"], velocidad_kmh=p.get("velocidad_kmh"), ts_dispositivo=p["ts"])
                for p in pings
            ])
            ultimo = pings[-1]
            if unidad.ultimo_ping_ts is None or ultimo["ts"] >= unidad.ultimo_ping_ts:
                unidad.lat, unidad.lng, unidad.velocidad_kmh, unidad.ultimo_ping_ts = ultimo["lat"], ultimo["lng"], ultimo.get("velocidad_kmh"), ultimo["ts"]
                unidad.save(update_fields=["lat", "lng", "velocidad_kmh", "ultimo_ping_ts"])
        return Response({"recibidos": len(pings)}, status=201)


class EstatusUnidadView(APIView):
    """Go online, offline or pause. Not allowed while the unit is on a service."""

    permission_classes = [EsOperador]

    @extend_schema(request=sz.EstatusUnidadSerializer, responses={200: sz.UnidadSerializer})
    def post(self, request):
        s = sz.EstatusUnidadSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        with transaction.atomic():
            u = UnidadFlotilla.objects.select_for_update().filter(pk=s.validated_data["unidad"], operador_actual=request.user, activo=True).first()
            if u is None:
                return Response({"codigo": "unidad_no_es_tuya"}, status=403)
            if u.estatus_operativo in EN_SERVICIO:
                return Response({"codigo": "unidad_en_servicio"}, status=409)
            if s.validated_data["estatus_operativo"] == EstatusUnidad.DISPONIBLE and request.user.pendiente_validacion:
                return Response({"codigo": "operador_no_validado"}, status=403)
            if s.validated_data["estatus_operativo"] == EstatusUnidad.DISPONIBLE:
                fallas = documentos.bloqueantes(request.user, u)
                if fallas:
                    return Response({"codigo": "documentos_vencidos", "documentos": documentos.detalle_para_api(fallas)}, status=403)
            u.estatus_operativo = s.validated_data["estatus_operativo"]
            u.save(update_fields=["estatus_operativo"])
        return Response(sz.UnidadSerializer(u).data)
