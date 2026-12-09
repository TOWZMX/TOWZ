"""Viewer portal data: the Orders and Dossiers view for government, insurers and companies.

Row-level security (docs/business-rules.md section 6):
- `viewer_gobierno`: orders of any government or authority organization with the same `municipio_jurisdiccion` as the
  viewer's own organization. Where the organization requires a `folio_oficio`, opening a dossier or exporting needs it.
- `viewer_empresa`: orders placed by the viewer's organization, or by clients whose email ends with one of its `dominios_correo`.
Every lookup is written to the audit log. Money: the total only. Payout splits, card references and phone numbers never appear.
"""
import csv
import re
from datetime import datetime, time

from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import RolUsuario, TipoEntidad
from apps.audit.service import registrar
from apps.core.throttles import ThrottleExportar, ThrottlePortal

from .models import EstatusOrden, Orden

LIMITE_DEFECTO, LIMITE_MAX, EXPORTAR_MAX = 50, 200, 5000
DOMINIO_OK = re.compile(r"@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}")


class PermisoPortal(BasePermission):
    """A viewer role with portal access switched on and an organization to filter by."""

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.rol in (RolUsuario.VIEWER_GOBIERNO, RolUsuario.VIEWER_EMPRESA)
                    and u.acceso_portal_viewer and u.organizacion_id and u.activo)


def ordenes_del_portal(usuario):
    """Queryset of the orders this viewer may see. Empty when the organization has nothing to filter by."""
    org = usuario.organizacion
    qs = Orden.objects.select_related("cliente", "operador", "unidad", "tipo_unidad", "organizacion_cliente")
    if usuario.rol == RolUsuario.VIEWER_GOBIERNO:
        municipio = (org.municipio_jurisdiccion or "").strip()
        if not municipio:
            return qs.none()
        return qs.filter(organizacion_cliente__municipio_jurisdiccion__iexact=municipio,
                         organizacion_cliente__tipo_entidad__in=[TipoEntidad.GOBIERNO, TipoEntidad.AUTORIDAD])
    cond = Q(organizacion_cliente=org)
    for d in org.dominios_correo or []:
        d = str(d).strip().lower()
        if DOMINIO_OK.fullmatch(d):  # a loose entry such as "@" or ".com" must never match everyone
            cond |= Q(cliente__correo__iendswith=d)
    return qs.filter(cond)


def _filtrar(qs, params):
    if params.get("estatus"):
        qs = qs.filter(estatus__in=[e for e in params["estatus"].split(",") if e in EstatusOrden.values])
    for clave, op in (("desde", "gte"), ("hasta", "lte")):
        try:
            d = datetime.strptime(params.get(clave, ""), "%Y-%m-%d").date()
        except ValueError:
            continue
        momento = datetime.combine(d, time.min if op == "gte" else time.max)
        qs = qs.filter(**{f"ts_solicitud__{op}": timezone.make_aware(momento)})
    q = (params.get("q") or "").strip()
    if q:
        qs = qs.filter(Q(folio_global__icontains=q) | Q(folio_oficio__icontains=q) | Q(evidencia__placas_vehiculo__icontains=q)
                       | Q(unidad__placas__icontains=q))
    return qs.order_by("-ts_solicitud")


def _m(v):
    """Money and distances as strings, like the rest of the API (a raw Decimal would be sent as a float)."""
    return None if v is None else str(v)


def _resumen_orden(o):
    ev = getattr(o, "evidencia", None)
    return {
        "id": str(o.pk), "folio": o.folio_global, "folio_oficio": o.folio_oficio, "estatus": o.estatus,
        "categoria_servicio": o.categoria_servicio, "tipo_unidad": o.tipo_unidad_id,
        "ts_solicitud": o.ts_solicitud, "ts_fin": o.ts_fin,
        "origen_direccion": o.origen_direccion, "destino_direccion": o.destino_direccion,
        "distancia_km": _m(o.distancia_estimada_km), "metodo_pago": o.metodo_pago,
        "total_final": _m(o.total_final), "cancelacion_cargo": _m(o.cancelacion_cargo),
        "unidad_placas": o.unidad.placas if o.unidad_id else None,
        "placas_vehiculo": ev.placas_vehiculo if ev else None,
        "organizacion_cliente": o.organizacion_cliente.nombre_comercial if o.organizacion_cliente_id else None,
    }


def _expediente(o):
    d = _resumen_orden(o)
    d.update({
        "origen": {"lat": _m(o.origen_lat), "lng": _m(o.origen_lng)}, "destino": {"lat": _m(o.destino_lat), "lng": _m(o.destino_lng)},
        "ts_aceptacion": o.ts_aceptacion, "ts_inicio_maniobra": o.ts_inicio_maniobra,
        "cliente": {"nombre_pila": o.cliente.nombre_pila},
        "operador": {"nombre_pila": o.operador.nombre_pila} if o.operador_id else None,
        "unidad": ({"numero_economico": o.unidad.numero_economico, "placas": o.unidad.placas,
                    "marca_modelo_anio": o.unidad.marca_modelo_anio} if o.unidad_id else None),
        "ruta_recorrida": o.ruta_recorrida,
        "historial": [{"estatus": h.estatus, "ts": h.ts, "lat": _m(h.lat), "lng": _m(h.lng)} for h in o.historial.all()],
    })
    e = getattr(o, "evidencia", None)  # a missing reverse one-to-one raises an AttributeError subclass
    d["evidencia"] = None if e is None else {
        "vehiculo_segmento": e.vehiculo_segmento, "es_gubernamental": e.es_gubernamental,
        "numero_economico_oficial": e.numero_economico_oficial, "marca": e.marca, "modelo": e.modelo, "categoria": e.categoria,
        "anio": e.anio, "placas_vehiculo": e.placas_vehiculo, "color": e.color, "razones_maniobra": e.razones_maniobra,
        "agente_transito_presente": e.agente_transito_presente, "agente_nombre": e.agente_nombre, "agente_placa": e.agente_placa,
        "fotos": {"placa": e.foto_placa_url, "frente": e.foto_frente_url, "izquierdo": e.foto_izquierdo_url,
                  "trasero": e.foto_trasero_url, "derecho": e.foto_derecho_url, "adicionales": e.fotos_adicionales_urls},
        "firma_cliente_url": e.firma_cliente_url, "reporte_estatus": e.reporte_estatus, "reporte_notas": e.reporte_notas,
        "creado_en": e.creado_en,
    }
    return d


def _exige_folio_oficio(usuario, request):
    """Government organizations that require an official folio must give it for dossiers and exports."""
    org = usuario.organizacion
    if usuario.rol == RolUsuario.VIEWER_GOBIERNO and org.requiere_folio_oficio:
        folio = (request.query_params.get("folio_oficio") or "").strip()
        return folio or None, True
    return (request.query_params.get("folio_oficio") or "").strip(), False


def _pide_folio():
    return Response({"codigo": "folio_oficio_requerido"}, status=400)


class PortalOrdenesView(APIView):
    """List of the organization's orders with a small summary. Filters: estatus (comma list), desde, hasta (YYYY-MM-DD), q."""

    permission_classes = [PermisoPortal]
    throttle_classes = [ThrottlePortal]

    @extend_schema(responses={200: None})
    def get(self, request):
        qs = _filtrar(ordenes_del_portal(request.user), request.query_params)
        try:
            limite = min(max(int(request.query_params.get("limite", LIMITE_DEFECTO)), 1), LIMITE_MAX)
            desde = max(int(request.query_params.get("desplazamiento", 0)), 0)
        except ValueError:
            return Response({"codigo": "parametro_invalido"}, status=400)
        cerradas = qs.filter(estatus__in=[EstatusOrden.COMPLETADA, EstatusOrden.LIQUIDADA])
        agg = cerradas.aggregate(n=Count("pk"), total=Sum("total_final"))
        total = qs.count()
        filas = [_resumen_orden(o) for o in qs.select_related("evidencia")[desde:desde + limite]]
        registrar(request.user, "central", "portal_listado", total=total, filtros={k: v for k, v in request.query_params.items() if k != "limite"})
        return Response({"total": total, "limite": limite, "desplazamiento": desde,
                         "resumen": {"servicios_concluidos": agg["n"], "importe_concluido": _m(agg["total"] or 0)}, "resultados": filas})


class PortalExpedienteView(APIView):
    """One order's dossier: vehicle, photos, signature, timeline and route. Logged; may need the official folio."""

    permission_classes = [PermisoPortal]
    throttle_classes = [ThrottlePortal]

    @extend_schema(operation_id="portal_expediente_retrieve", responses={200: None})
    def get(self, request, pk):
        folio_oficio, obligatorio = _exige_folio_oficio(request.user, request)
        o = get_object_or_404(ordenes_del_portal(request.user).prefetch_related("historial"), pk=pk)
        if obligatorio and not folio_oficio:
            return _pide_folio()
        d = _expediente(o)
        registrar(request.user, "central", "portal_consulta_expediente", folio=o.folio_global or "",
                  placa=(d["evidencia"] or {}).get("placas_vehiculo", ""), folio_oficio=folio_oficio)
        return Response(d)


def _celda(v):
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s  # spreadsheet formula injection


class PortalExportarView(APIView):
    """CSV of the filtered orders (up to 5000 rows), to open in Excel. Same filters as the list."""

    permission_classes = [PermisoPortal]
    throttle_classes = [ThrottlePortal, ThrottleExportar]

    @extend_schema(responses={200: None})
    def get(self, request):
        folio_oficio, obligatorio = _exige_folio_oficio(request.user, request)
        if obligatorio and not folio_oficio:
            return _pide_folio()
        qs = _filtrar(ordenes_del_portal(request.user), request.query_params).select_related("evidencia")[:EXPORTAR_MAX]
        r = HttpResponse(content_type="text/csv; charset=utf-8")
        r["Content-Disposition"] = f'attachment; filename="ordenes-{timezone.localdate():%Y%m%d}.csv"'
        r.write("﻿")  # byte-order mark so Excel reads the accents
        w = csv.writer(r)
        cols = ["folio", "folio_oficio", "fecha_solicitud", "fecha_fin", "estatus", "categoria", "tipo_unidad", "origen", "destino",
                "distancia_km", "metodo_pago", "total", "cargo_cancelacion", "placas_grua", "placas_vehiculo", "organizacion"]
        w.writerow(cols)
        n = 0
        for o in qs:
            d = _resumen_orden(o)
            w.writerow([_celda(x) for x in (
                d["folio"], d["folio_oficio"], timezone.localtime(d["ts_solicitud"]).strftime("%Y-%m-%d %H:%M"),
                timezone.localtime(d["ts_fin"]).strftime("%Y-%m-%d %H:%M") if d["ts_fin"] else "", d["estatus"], d["categoria_servicio"],
                d["tipo_unidad"], d["origen_direccion"], d["destino_direccion"], d["distancia_km"], d["metodo_pago"], d["total_final"],
                d["cancelacion_cargo"], d["unidad_placas"], d["placas_vehiculo"], d["organizacion_cliente"])])
            n += 1
        registrar(request.user, "central", "portal_exportacion", filas=n, folio_oficio=folio_oficio,
                  filtros={k: v for k, v in request.query_params.items()})
        return r
