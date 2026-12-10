"""Read-only views for TOWZ Central: where every unit is, and what each fleet owner owes in cash."""
from decimal import Decimal

from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Organizacion, RolUsuario, TipoEntidad, Usuario
from apps.accounts.permissions import rol_requerido
from apps.billing.models import MovimientoCuentaCorriente
from apps.orders.services import limite_efectivo, saldo_efectivo

from . import documentos
from .models import ConfiguracionDocumentos, UnidadFlotilla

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
                "efectivo_suspendido": org.efectivo_suspendido, "bloqueo_manual": org.bloqueo_manual,
                "movimientos": [{"tipo": m.tipo, "monto": str(m.monto), "folio": (m.orden.folio_global if m.orden_id else "") or "",
                                 "fecha": m.creado_en} for m in recientes],
            })
        return Response(out)


class CentralDocumentosView(APIView):
    """Licenses and unit documents that are expired, expiring soon or missing, worst first.

    `?estado=` takes a comma list of vencido, por_vencer, sin_fecha, vigente (default: vencido,por_vencer).
    Only admin and superusuario see surnames; other staff see first names.
    """

    permission_classes = [EsPersonalCentral]

    @extend_schema(responses={200: None})
    def get(self, request):
        cfg = ConfiguracionDocumentos.actual()
        pedidos = {e for e in (request.query_params.get("estado") or "vencido,por_vencer").split(",") if e}
        completo = request.user.rol in (RolUsuario.ADMIN, RolUsuario.SUPERUSUARIO)
        unidades = list(UnidadFlotilla.objects.filter(activo=True).select_related("organizacion", "operador_actual"))
        operadores = {u.operador_actual_id: u.operador_actual for u in unidades if u.operador_actual_id}
        for o in Usuario.objects.filter(activo=True).filter(Q(rol=RolUsuario.OPERADOR) | Q(rol=RolUsuario.SOCIO_FLOTILLA, es_operador_activo=True)):
            operadores.setdefault(o.pk, o)
        filas = []

        def nombre(o):
            return f"{o.nombre_pila} {o.apellidos}".strip() if completo else o.nombre_pila

        if cfg.revisar_licencia:
            for o in operadores.values():
                d = documentos.documentos_de(o, None, cfg=cfg)[0]
                filas.append({**d, "tipo": "operador", "sujeto": nombre(o), "sujeto_id": str(o.pk),
                              "organizacion": o.organizacion.nombre_comercial if o.organizacion_id else ""})
        for u in unidades:
            for d in documentos.documentos_de(None, u, cfg=cfg):
                filas.append({**d, "tipo": "unidad", "sujeto": f"{u.numero_economico} ({u.placas})", "sujeto_id": str(u.pk),
                              "organizacion": u.organizacion.nombre_comercial})
        orden = {"vencido": 0, "por_vencer": 1, "sin_fecha": 2, "vigente": 3}
        filas = [f for f in filas if f["estado"] in pedidos]
        filas.sort(key=lambda f: (orden[f["estado"]], f["dias"] if f["dias"] is not None else 10**6))
        return Response({"aviso_dias": cfg.aviso_dias, "bloqueo_activo": cfg.bloqueo_activo, "documentos": documentos.detalle_para_api(filas)})
