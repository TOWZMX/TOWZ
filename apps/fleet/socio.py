"""Read-only portal of a fleet owner (Drive, SocioPortal): its organization, units, operators and orders, in the shape the
portal's screens already use. A fleet owner only ever sees its own organization. Managing units and operators stays in Central."""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import RolUsuario, Usuario
from apps.accounts.permissions import rol_requerido
from apps.orders.models import EstatusOrden, Orden

from . import documentos
from .models import UnidadFlotilla

EsSocio = rol_requerido(RolUsuario.SOCIO_FLOTILLA)


def _n(v):
    return None if v is None else float(v)


def _org(u):
    return u.organizacion if u.organizacion_id else None


def _json_org(o) -> dict:
    return {
        "id": str(o.pk), "tipo_entidad": o.tipo_entidad, "nombre_comercial": o.nombre_comercial, "razon_social": o.razon_social, "rfc": o.rfc,
        "logo_url": o.logo_url or None, "clabe_interbancaria": o.clabe_interbancaria or None, "metodo_pago_autorizado": o.metodo_pago_autorizado,
        "payout_operador_tipo": o.payout_operador_tipo or None, "payout_operador_valor": _n(o.payout_operador_valor),
        "payout_dispersion_auto": o.payout_dispersion_auto, "requiere_folio_oficio": o.requiere_folio_oficio,
        "contrato_url": o.contrato_url or None, "contrato_vigencia": o.contrato_vigencia.isoformat() if o.contrato_vigencia else None, "activo": o.activo,
    }


def _json_unidad(u: UnidadFlotilla) -> dict:
    return {
        "id": str(u.pk), "organizacion_id": str(u.organizacion_id), "operador_actual_id": str(u.operador_actual_id) if u.operador_actual_id else None,
        "numero_economico": u.numero_economico, "tipo_unidad_clave": u.tipo_unidad_id, "marca_modelo_anio": u.marca_modelo_anio, "placas": u.placas,
        "foto_url": u.foto_url or None, "estatus_operativo": u.estatus_operativo, "lat": _n(u.lat), "lng": _n(u.lng),
        "velocidad_kmh": _n(u.velocidad_kmh), "ultimo_ping_ts": u.ultimo_ping_ts.isoformat() if u.ultimo_ping_ts else None,
        "documentos": documentos.detalle_para_api(documentos.avisos(u.operador_actual, u)),
        "bloqueada_por_documentos": bool(documentos.bloqueantes(u.operador_actual, u)),
    }


def _json_usuario(o: Usuario) -> dict:
    return {
        "id": str(o.pk), "organizacion_id": str(o.organizacion_id) if o.organizacion_id else None,
        "parent_socio_id": str(o.parent_socio_id) if o.parent_socio_id else None, "rol": o.rol, "nombre_pila": o.nombre_pila,
        "apellidos": o.apellidos, "correo": o.correo, "telefono": o.telefono, "avatar_url": o.avatar_url or None,
        "permiso_facturacion": o.permiso_facturacion, "acceso_app_cliente": o.acceso_app_cliente, "acceso_portal_viewer": o.acceso_portal_viewer,
        "es_operador_activo": o.es_operador_activo, "licencia_numero": o.licencia_numero or None,
        "licencia_vigencia": o.licencia_vigencia.isoformat() if o.licencia_vigencia else None, "clabe_operador": o.clabe_operador or None, "activo": o.activo,
    }


def _json_orden(o: Orden) -> dict:
    return {
        "id": str(o.pk), "folio_global": o.folio_global, "canal_origen": o.canal_origen, "categoria_servicio": o.categoria_servicio,
        "tipo_unidad_clave": o.tipo_unidad_id, "cliente_id": str(o.cliente_id), "operador_id": str(o.operador_id) if o.operador_id else None,
        "unidad_id": str(o.unidad_id) if o.unidad_id else None, "origen_direccion": o.origen_direccion, "origen_lat": _n(o.origen_lat),
        "origen_lng": _n(o.origen_lng), "destino_direccion": o.destino_direccion, "destino_lat": _n(o.destino_lat), "destino_lng": _n(o.destino_lng),
        "destino_tipo": o.destino_tipo, "distancia_estimada_km": _n(o.distancia_estimada_km) or 0, "ruta_recorrida_coords": [], "ruta_restante_coords": [],
        "estatus": o.estatus, "total_final": _n(o.total_final) or 0, "metodo_pago": o.metodo_pago,
        "payout_socio_monto": _n(o.payout_socio_monto) or 0, "payout_operador_monto": _n(o.payout_operador_monto) or 0,
        "payout_towz_monto": 0, "payout_api_monto": 0, "payout_estatus": o.payout_estatus or "pendiente",
        "subtotal_base": 0, "porcentaje_extra_aplicado": 0, "sobrecargo_efectivo_monto": 0,
        "ts_solicitud": o.ts_solicitud.isoformat(), "ts_aceptacion": o.ts_aceptacion.isoformat() if o.ts_aceptacion else None,
        "ts_inicio_maniobra": o.ts_inicio_maniobra.isoformat() if o.ts_inicio_maniobra else None, "ts_fin": o.ts_fin.isoformat() if o.ts_fin else None,
    }


class _Base(APIView):
    permission_classes = [EsSocio]


class SocioOrganizacionView(_Base):
    @extend_schema(responses={200: None})
    def get(self, request):
        org = _org(request.user)
        if org is None:
            return Response({"codigo": "sin_organizacion"}, status=404)
        return Response(_json_org(org))


class SocioUnidadesView(_Base):
    @extend_schema(responses={200: None})
    def get(self, request):
        if not request.user.organizacion_id:
            return Response([])
        qs = UnidadFlotilla.objects.filter(organizacion_id=request.user.organizacion_id, activo=True).select_related("operador_actual").order_by("numero_economico")
        return Response([_json_unidad(u) for u in qs])


class SocioOperadoresView(_Base):
    @extend_schema(responses={200: None})
    def get(self, request):
        if not request.user.organizacion_id:
            return Response([])
        qs = Usuario.objects.filter(organizacion_id=request.user.organizacion_id).filter(
            Q(rol=RolUsuario.OPERADOR) | Q(pk=request.user.pk)).order_by("nombre_pila")
        return Response([_json_usuario(o) for o in qs])


class SocioOrdenesView(_Base):
    """The fleet's orders of the last `?dias=` days (default 90, at most 365), or of the units in `?unidades=id,id`."""

    @extend_schema(responses={200: None})
    def get(self, request):
        org = request.user.organizacion_id
        if not org:
            return Response([])
        try:
            dias = min(max(int(request.query_params.get("dias", 90)), 1), 365)
        except ValueError:
            dias = 90
        qs = Orden.objects.filter(organizacion_socio_id=org, ts_solicitud__gte=timezone.now() - timedelta(days=dias)).exclude(estatus=EstatusOrden.BUSCANDO)
        ids = [i for i in (request.query_params.get("unidades") or "").split(",") if i]
        if ids:
            qs = qs.filter(unidad_id__in=ids)
        return Response([_json_orden(o) for o in qs.order_by("-ts_solicitud")[:500]])
