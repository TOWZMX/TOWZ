"""Read-only views for TOWZ Central: where every unit is, and what each fleet owner owes in cash."""
from decimal import Decimal

from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Organizacion, RolUsuario, TipoEntidad
from apps.accounts.permissions import rol_requerido
from apps.billing.models import MovimientoCuentaCorriente
from apps.orders.services import limite_efectivo, saldo_efectivo

from .models import UnidadFlotilla

EsPersonalCentral = rol_requerido(RolUsuario.ADMIN, RolUsuario.SUPERUSUARIO, RolUsuario.SERVICIO_CLIENTE, RolUsuario.CONSULTOR)


class CentralUnidadesView(APIView):
    """Every active unit with its last known position, for the Central map."""

    permission_classes = [EsPersonalCentral]

    @extend_schema(responses={200: None})
    def get(self, request):
        qs = UnidadFlotilla.objects.filter(activo=True).select_related("organizacion", "operador_actual")
        return Response([{
            "id": str(u.pk), "numero_economico": u.numero_economico, "placas": u.placas, "tipo_unidad": u.tipo_unidad_id,
            "marca_modelo_anio": u.marca_modelo_anio, "estatus_operativo": u.estatus_operativo,
            "lat": u.lat, "lng": u.lng, "velocidad_kmh": u.velocidad_kmh, "ultimo_ping_ts": u.ultimo_ping_ts,
            "organizacion": u.organizacion.nombre_comercial,
            "operador": (u.operador_actual.nombre_pila if u.operador_actual else None),
        } for u in qs])


class CentralCuentasEfectivoView(APIView):
    """Cash account per fleet owner: positive balance means the owner owes TOWZ."""

    permission_classes = [EsPersonalCentral]

    @extend_schema(responses={200: None})
    def get(self, request):
        out = []
        for org in Organizacion.objects.filter(tipo_entidad=TipoEntidad.FLOTILLA).order_by("nombre_comercial"):
            saldo, limite = saldo_efectivo(org), limite_efectivo(org)
            recientes = MovimientoCuentaCorriente.objects.filter(organizacion=org).select_related("orden").order_by("-creado_en")[:5]
            out.append({
                "organizacion": str(org.pk), "nombre": org.nombre_comercial, "saldo": str(saldo), "limite": str(limite),
                "usado_pct": str((saldo / limite * 100).quantize(Decimal("0.1"))) if limite else "0.0",
                "efectivo_suspendido": org.efectivo_suspendido,
                "movimientos": [{"tipo": m.tipo, "monto": str(m.monto), "folio": (m.orden.folio_global if m.orden_id else "") or "",
                                 "fecha": m.creado_en} for m in recientes],
            })
        return Response(out)
