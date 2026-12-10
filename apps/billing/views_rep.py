"""Payment complements of PPD invoices, and the monthly global invoice. Central records the payments and sees the global ones."""
from decimal import Decimal

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import EsAdminOSuperior
from apps.audit.service import registrar
from apps.core.throttles import ThrottleFactura

from . import cfdi, facturas_globales, rep
from .models import ComplementoPago, EstatusTimbrado, FacturaCfdi
from .views_cfdi import _err, _json, puede_factura


def _json_c(c: ComplementoPago) -> dict:
    return {
        "id": str(c.pk), "factura": str(c.factura_id), "estatus": c.estatus_timbrado, "uuid_sat": c.uuid_sat, "monto": str(c.monto),
        "fecha_pago": c.fecha_pago.isoformat(), "forma_pago_sat": c.forma_pago_sat, "referencia": c.referencia, "parcialidad": c.parcialidad,
        "saldo_anterior": str(c.saldo_anterior), "es_prueba": c.es_prueba, "error": c.error_pac, "creado_en": c.creado_en.isoformat(),
    }


class PagoSerializer(serializers.Serializer):
    monto = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    fecha_pago = serializers.DateField()
    forma_pago = serializers.RegexField(r"^\d{2}$", required=False, default="03")  # c_FormaPago; 03 = electronic transfer
    referencia = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")


class PagosDeFacturaView(APIView):
    """GET: the payments recorded for a PPD invoice and its balance. POST (admin): record a payment and stamp its complement."""

    def get_permissions(self):
        return [EsAdminOSuperior()] if self.request.method == "POST" else super().get_permissions()

    def get_throttles(self):
        return [ThrottleFactura()] if self.request.method == "POST" else super().get_throttles()

    @extend_schema(responses={200: None})
    def get(self, request, pk):
        f = get_object_or_404(FacturaCfdi.objects.select_related("orden"), pk=pk)
        if not puede_factura(request.user, f):
            return _err("sin_permiso", status.HTTP_403_FORBIDDEN)
        cs = list(f.complementos.order_by("parcialidad", "creado_en"))
        if any(c.estatus_timbrado in rep.EN_TRAMITE for c in cs):
            proveedor = cfdi.obtener_proveedor()
            for c in cs:
                rep.refrescar(c, proveedor)
        return Response({"factura": _json(f), **rep.resumen(f), "complementos": [_json_c(c) for c in cs]})

    @extend_schema(request=PagoSerializer, responses={201: None})
    def post(self, request, pk):
        f = get_object_or_404(FacturaCfdi.objects.select_related("orden"), pk=pk)
        s = PagoSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        proveedor = cfdi.obtener_proveedor()
        if proveedor is None:
            return _err("facturacion_no_configurada", status.HTTP_503_SERVICE_UNAVAILABLE)
        try:
            c = rep.registrar_pago(f, request.user, d["monto"], d["fecha_pago"], d["forma_pago"], d["referencia"], proveedor)
        except rep.ErrorRep as e:
            return _err(e.codigo, e.http, **e.extra)
        return Response({**_json_c(c), **rep.resumen(f)}, status=status.HTTP_201_CREATED)


def _complemento(request, pk) -> ComplementoPago | Response:
    c = get_object_or_404(ComplementoPago.objects.select_related("factura__orden"), pk=pk)
    if not puede_factura(request.user, c.factura):
        return _err("sin_permiso", status.HTTP_403_FORBIDDEN)
    return c


class ArchivoComplementoView(APIView):
    @extend_schema(responses={200: None})
    def get(self, request, pk, tipo):
        if tipo not in ("pdf", "xml"):
            return _err("tipo_invalido")
        c = _complemento(request, pk)
        if isinstance(c, Response):
            return c
        if c.estatus_timbrado != EstatusTimbrado.TIMBRADA or not c.pac_referencia:
            return _err("factura_no_timbrada", status.HTTP_409_CONFLICT)
        proveedor = cfdi.obtener_proveedor()
        if proveedor is None:
            return _err("facturacion_no_configurada", status.HTTP_503_SERVICE_UNAVAILABLE)
        try:
            contenido, tipo_mime = proveedor.descargar(c.pac_referencia, tipo)
        except cfdi.ErrorProveedor as e:
            return _err("pac_error", status.HTTP_502_BAD_GATEWAY, motivo=e.codigo)
        resp = HttpResponse(contenido, content_type=tipo_mime)
        resp["Content-Disposition"] = f'attachment; filename="complemento-{c.uuid_sat or c.pk}.{tipo}"'
        return resp


class CancelarComplementoView(APIView):
    permission_classes = [EsAdminOSuperior]
    throttle_classes = [ThrottleFactura]

    @extend_schema(request=None, responses={200: None})
    def post(self, request, pk):
        c = get_object_or_404(ComplementoPago.objects.select_related("factura__orden"), pk=pk)
        if c.estatus_timbrado != EstatusTimbrado.TIMBRADA:
            return _err("factura_no_timbrada", status.HTTP_409_CONFLICT)
        proveedor = cfdi.obtener_proveedor()
        if proveedor is None:
            return _err("facturacion_no_configurada", status.HTTP_503_SERVICE_UNAVAILABLE)
        try:
            resultado = proveedor.cancelar(c.pac_referencia, "02")  # a payment complement is cancelled without a replacement
        except cfdi.ErrorProveedor as e:
            return _err("pac_error", status.HTTP_502_BAD_GATEWAY, motivo=e.codigo, detalle=e.detalle)
        c.estatus_timbrado = EstatusTimbrado.CANCELADA if resultado == "cancelada" else EstatusTimbrado.CANCELANDO
        c.save(update_fields=["estatus_timbrado"])
        registrar(request.user, "central", "complemento_pago_cancelado" if resultado == "cancelada" else "complemento_pago_cancelacion_solicitada",
                  folio=c.factura.orden.folio_global or "", factura=str(c.factura_id), complemento=str(c.pk))
        return Response(_json_c(c))


class GenerarGlobalSerializer(serializers.Serializer):
    mes = serializers.RegexField(r"^\d{4}-(0[1-9]|1[0-2])$", required=False)
    simular = serializers.BooleanField(required=False, default=True)  # a dry run unless asked otherwise, like the payouts


class FacturasGlobalesView(APIView):
    """Staff only. GET ?mes=AAAA-MM: the global invoices of that month. POST: generate them (a dry run unless `simular` is false)."""

    permission_classes = [EsAdminOSuperior]

    def get_throttles(self):
        return [ThrottleFactura()] if self.request.method == "POST" else super().get_throttles()

    @extend_schema(responses={200: None})
    def get(self, request):
        mes = request.query_params.get("mes", "")
        qs = FacturaCfdi.objects.filter(es_global=True).order_by("-mes_fiscal", "forma_pago_sat", "-creado_en")
        if mes:
            qs = qs.filter(mes_fiscal=mes)
        return Response([{**_json(f), "ordenes": f.ordenes.count()} for f in qs[:100]])

    @extend_schema(request=GenerarGlobalSerializer, responses={200: None})
    def post(self, request):
        s = GenerarGlobalSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        simular = s.validated_data["simular"]
        try:
            r = facturas_globales.generar(s.validated_data.get("mes"), simular=simular)
        except facturas_globales.ErrorGlobal as e:
            return _err(e.codigo, 400 if e.codigo in ("mes_invalido", "mes_no_cerrado") else 503, detalle=e.detalle)
        if not simular:
            registrar(request.user, "central", "factura_global_generada", mes=r.mes, grupos=len(r.grupos))
        return Response({
            "mes": r.mes, "simulacion": simular, "en_revision_por_reembolso": r.en_revision, "fuera_de_plazo": r.fuera_de_plazo,
            "grupos": [{"forma_pago": g.forma_pago, "ordenes": g.ordenes, "total": str(g.total), "resultado": g.resultado, "factura": g.factura, "error": g.error} for g in r.grupos],
        })
