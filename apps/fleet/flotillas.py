"""Central's fleet screen: every fleet organization with its units and operators, and the writes that were missing: create and edit a
unit, and put an operator on it. Operators themselves are created with the existing users endpoint (role operador + organization).
Only admin and superusuario write; the rest of the staff read, with first names only for restricted roles."""
from django.db import transaction
from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Organizacion, RolUsuario, TipoEntidad, Usuario
from apps.accounts.permissions import EsAdminOSuperior, rol_requerido
from apps.audit.service import registrar
from apps.catalogs.models import UnidadTarifa
from apps.orders.models import EstatusOrden, Orden

from . import documentos
from .models import UnidadFlotilla

EsPersonalCentral = rol_requerido(RolUsuario.ADMIN, RolUsuario.SUPERUSUARIO, RolUsuario.SERVICIO_CLIENTE, RolUsuario.CONSULTOR)
EN_SERVICIO = (EstatusOrden.ASIGNADA, EstatusOrden.EN_ORIGEN, EstatusOrden.MANIOBRA, EstatusOrden.EN_TRASLADO, EstatusOrden.DESCENSO)


def _err(codigo, http=status.HTTP_400_BAD_REQUEST, **extra):
    return Response({"codigo": codigo, **extra}, status=http)


def _json_unidad(u: UnidadFlotilla) -> dict:
    return {
        "id": str(u.pk), "numero_economico": u.numero_economico, "placas": u.placas, "tipo_unidad": u.tipo_unidad_id,
        "marca_modelo_anio": u.marca_modelo_anio, "estatus_operativo": u.estatus_operativo, "activo": u.activo,
        "operador_id": str(u.operador_actual_id) if u.operador_actual_id else None,
        "poliza_vigencia": u.poliza_vigencia.isoformat() if u.poliza_vigencia else None,
        "tarjeta_circulacion_vigencia": u.tarjeta_circulacion_vigencia.isoformat() if u.tarjeta_circulacion_vigencia else None,
        "bloqueada_por_documentos": bool(documentos.bloqueantes(u.operador_actual, u)),
    }


def _json_operador(o: Usuario, completo: bool, unidad_id) -> dict:
    return {
        "id": str(o.pk), "nombre": f"{o.nombre_pila} {o.apellidos}".strip() if completo else o.nombre_pila, "rol": o.rol, "activo": o.activo,
        "correo": o.correo if completo else None, "telefono": o.telefono if completo else None,
        "licencia_vigencia": o.licencia_vigencia.isoformat() if o.licencia_vigencia else None,
        "unidad_id": str(unidad_id) if unidad_id else None,
    }


class CentralFlotillasView(APIView):
    """Fleet organizations with their units and operators. `?q=` filters by name."""

    permission_classes = [EsPersonalCentral]

    @extend_schema(responses={200: None})
    def get(self, request):
        completo = request.user.rol in (RolUsuario.ADMIN, RolUsuario.SUPERUSUARIO)
        orgs = Organizacion.objects.filter(tipo_entidad=TipoEntidad.FLOTILLA, activo=True).order_by("nombre_comercial")
        q = (request.query_params.get("q") or "").strip()
        if q:
            orgs = orgs.filter(Q(nombre_comercial__icontains=q) | Q(razon_social__icontains=q))
        out = []
        for org in orgs:
            unidades = list(UnidadFlotilla.objects.filter(organizacion=org).select_related("operador_actual", "tipo_unidad").order_by("numero_economico"))
            en_unidad = {u.operador_actual_id: u.pk for u in unidades if u.operador_actual_id and u.activo}
            ops = Usuario.objects.filter(organizacion=org).filter(Q(rol=RolUsuario.OPERADOR) | Q(rol=RolUsuario.SOCIO_FLOTILLA, es_operador_activo=True)).order_by("nombre_pila")
            out.append({
                "id": str(org.pk), "nombre_comercial": org.nombre_comercial, "razon_social": org.razon_social,
                "unidades": [_json_unidad(u) for u in unidades],
                "operadores": [_json_operador(o, completo, en_unidad.get(o.pk)) for o in ops],
            })
        return Response(out)


class UnidadSerializer(serializers.Serializer):
    numero_economico = serializers.CharField(max_length=30)
    placas = serializers.CharField(max_length=15)
    tipo_unidad = serializers.CharField(max_length=5)
    marca_modelo_anio = serializers.CharField(max_length=120)
    poliza_vigencia = serializers.DateField(required=False, allow_null=True)
    tarjeta_circulacion_vigencia = serializers.DateField(required=False, allow_null=True)
    operador = serializers.UUIDField(required=False, allow_null=True)
    activo = serializers.BooleanField(required=False)

    def validate_placas(self, v):
        return v.strip().upper()

    def validate_numero_economico(self, v):
        return v.strip()

    def validate_tipo_unidad(self, v):
        v = v.strip()
        if not UnidadTarifa.objects.filter(pk=v).exists():
            raise serializers.ValidationError("Ese tipo de unidad no existe.")
        return v


def _validar_operador(org, operador_id, unidad):
    """Return (usuario|None, error response|None). The operator must belong to the organization and work on one unit only."""
    if operador_id is None:
        return None, None
    op = Usuario.objects.filter(pk=operador_id, organizacion=org, activo=True).filter(
        Q(rol=RolUsuario.OPERADOR) | Q(rol=RolUsuario.SOCIO_FLOTILLA, es_operador_activo=True)).first()
    if op is None:
        return None, _err("operador_no_valido")
    otra = UnidadFlotilla.objects.filter(operador_actual=op, activo=True)
    if unidad is not None:
        otra = otra.exclude(pk=unidad.pk)
    if otra.exists():
        return None, _err("operador_ya_asignado", status.HTTP_409_CONFLICT)
    return op, None


def _choques(org, d, unidad=None):
    """Plate and economic number must be unique (the number only inside the organization)."""
    por_placas = UnidadFlotilla.objects.filter(placas=d["placas"])
    por_numero = UnidadFlotilla.objects.filter(organizacion=org, numero_economico=d["numero_economico"])
    if unidad is not None:
        por_placas, por_numero = por_placas.exclude(pk=unidad.pk), por_numero.exclude(pk=unidad.pk)
    if por_placas.exists():
        return _err("placas_repetidas", status.HTTP_409_CONFLICT)
    if por_numero.exists():
        return _err("numero_economico_repetido", status.HTTP_409_CONFLICT)
    return None


class CentralUnidadCrearView(APIView):
    permission_classes = [EsAdminOSuperior]

    @extend_schema(request=UnidadSerializer, responses={201: None})
    def post(self, request, org):
        organizacion = Organizacion.objects.filter(pk=org, tipo_entidad=TipoEntidad.FLOTILLA, activo=True).first()
        if organizacion is None:
            return _err("flotilla_no_existe", status.HTTP_404_NOT_FOUND)
        s = UnidadSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if (e := _choques(organizacion, d)) is not None:
            return e
        op, e = _validar_operador(organizacion, d.get("operador"), None)
        if e is not None:
            return e
        with transaction.atomic():
            u = UnidadFlotilla.objects.create(
                organizacion=organizacion, operador_actual=op, numero_economico=d["numero_economico"], placas=d["placas"],
                tipo_unidad_id=d["tipo_unidad"], marca_modelo_anio=d["marca_modelo_anio"],
                poliza_vigencia=d.get("poliza_vigencia"), tarjeta_circulacion_vigencia=d.get("tarjeta_circulacion_vigencia"))
            registrar(request.user, "central", "unidad_creada", placa=u.placas, unidad_id=str(u.pk), organizacion=str(organizacion.pk))
        return Response(_json_unidad(u), status=status.HTTP_201_CREATED)


class CentralUnidadEditarView(APIView):
    permission_classes = [EsAdminOSuperior]

    @extend_schema(request=UnidadSerializer, responses={200: None})
    def patch(self, request, pk):
        u = UnidadFlotilla.objects.filter(pk=pk).select_related("organizacion").first()
        if u is None:
            return _err("unidad_no_existe", status.HTTP_404_NOT_FOUND)
        base = {"numero_economico": u.numero_economico, "placas": u.placas, "tipo_unidad": u.tipo_unidad_id, "marca_modelo_anio": u.marca_modelo_anio}
        s = UnidadSerializer(data={**base, **request.data})
        s.is_valid(raise_exception=True)
        d = s.validated_data
        with transaction.atomic():
            # The unit is locked with its trips so nobody swaps the operator or switches it off in the middle of a service.
            u = UnidadFlotilla.objects.select_for_update().get(pk=u.pk)
            cambia_operador = "operador" in request.data and d.get("operador") != u.operador_actual_id
            apaga = d.get("activo") is False and u.activo
            if (cambia_operador or apaga) and Orden.objects.filter(unidad=u, estatus__in=EN_SERVICIO).exists():
                return _err("unidad_en_servicio", status.HTTP_409_CONFLICT)
            if (e := _choques(u.organizacion, d, u)) is not None:
                return e
            antes = _json_unidad(u)
            u.numero_economico, u.placas = d["numero_economico"], d["placas"]
            u.tipo_unidad_id, u.marca_modelo_anio = d["tipo_unidad"], d["marca_modelo_anio"]
            for campo in ("poliza_vigencia", "tarjeta_circulacion_vigencia"):
                if campo in request.data:
                    setattr(u, campo, d.get(campo))
            if cambia_operador:
                op, e = _validar_operador(u.organizacion, d.get("operador"), u)
                if e is not None:
                    return e
                u.operador_actual = op
            if "activo" in d:
                u.activo = d["activo"]
            u.save()
            despues = _json_unidad(u)
            if antes != despues:
                registrar(request.user, "central", "unidad_modificada", placa=u.placas, unidad_id=str(u.pk), antes=antes, despues=despues)
        return Response(despues)
