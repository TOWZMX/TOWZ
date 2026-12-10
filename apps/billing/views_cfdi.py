"""Invoice requests. The client of a finished order asks for its CFDI with their fiscal data; Central can do it for them."""
from decimal import Decimal

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import RolUsuario
from apps.accounts.permissions import EsAdminOSuperior
from apps.audit.service import registrar
from apps.core.throttles import ThrottleFactura
from apps.core.validators import rfc_validator
from apps.orders.models import EstatusOrden, MetodoPago, Orden

from . import cfdi, emails
from .models import EstatusTimbrado, FacturaCfdi, MetodoSat

ACTIVAS = (EstatusTimbrado.PENDIENTE, EstatusTimbrado.TIMBRADA, EstatusTimbrado.CANCELANDO)
EN_TRAMITE = (EstatusTimbrado.PENDIENTE, EstatusTimbrado.CANCELANDO)
RFC_GENERICOS = ("XAXX010101000", "XEXX010101000")  # public in general / foreign: covered by the monthly global invoice, never one by one
STAFF = (RolUsuario.ADMIN, RolUsuario.SUPERUSUARIO)


def _err(codigo: str, http: int = 400, **extra):
    return Response({"codigo": codigo, **extra}, status=http)


class SolicitudFacturaSerializer(serializers.Serializer):
    rfc = serializers.CharField(max_length=13, required=False, allow_blank=True)
    razon_social = serializers.CharField(max_length=250)
    codigo_postal = serializers.RegexField(r"^\d{5}$")
    regimen_fiscal = serializers.RegexField(r"^\d{3}$")
    uso_cfdi = serializers.RegexField(r"^[A-Z]\d{2}$", required=False, default="G03")

    def validate_rfc(self, v):
        v = v.strip().upper()
        if v:
            rfc_validator(v)
        return v


def _puede(usuario, orden: Orden) -> bool:
    if usuario.rol in STAFF or orden.cliente_id == usuario.pk:
        return True
    return bool(usuario.permiso_facturacion and usuario.organizacion_id and usuario.organizacion_id == orden.organizacion_cliente_id)


def puede_factura(usuario, f: FacturaCfdi) -> bool:
    """A global invoice has no single order or client: only staff see it."""
    return usuario.rol in STAFF if f.orden_id is None else _puede(usuario, f.orden)


def _json(f: FacturaCfdi) -> dict:
    return {
        "id": str(f.pk), "orden": str(f.orden_id), "estatus": f.estatus_timbrado, "uuid_sat": f.uuid_sat, "rfc": f.receptor_rfc,
        "razon_social": f.receptor_nombre, "metodo_sat": f.metodo_sat, "forma_pago_sat": f.forma_pago_sat, "mes_fiscal": f.mes_fiscal,
        "es_prueba": f.es_prueba, "error": f.error_pac, "creado_en": f.creado_en.isoformat(),
        "es_global": f.es_global, "emisor_rfc": f.emisor_rfc, "rep_uuid_sat": f.rep_uuid_sat,
    }


def _forma_pago(o: Orden) -> tuple[str, str]:
    if o.metodo_pago == MetodoPago.CREDITO_PPD:
        return MetodoSat.PPD, "99"
    if o.metodo_pago == MetodoPago.EFECTIVO:
        return MetodoSat.PUE, "01"
    return MetodoSat.PUE, "04"


class FacturarOrdenView(APIView):
    throttle_classes = [ThrottleFactura]

    @extend_schema(request=SolicitudFacturaSerializer, responses={201: None})
    def post(self, request, pk):
        orden = get_object_or_404(Orden.objects.select_related("cliente"), pk=pk)
        if not _puede(request.user, orden):
            return _err("sin_permiso", status.HTTP_403_FORBIDDEN)
        s = SolicitudFacturaSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        rfc = d.get("rfc") or (orden.cliente.rfc_facturacion or "")
        if not rfc:
            return _err("rfc_requerido")
        if rfc.upper() in RFC_GENERICOS:
            return _err("rfc_generico_no_soportado")  # the PAC would ask for global-invoice data we do not collect
        if orden.estatus not in (EstatusOrden.COMPLETADA, EstatusOrden.LIQUIDADA) or not orden.total_final or orden.total_final <= 0:
            return _err("orden_no_facturable", status.HTTP_409_CONFLICT)
        proveedor = cfdi.obtener_proveedor()
        if proveedor is None:
            return _err("facturacion_no_configurada", status.HTTP_503_SERVICE_UNAVAILABLE)
        metodo, forma = _forma_pago(orden)
        with transaction.atomic():
            Orden.objects.select_for_update().get(pk=orden.pk)  # two taps must not stamp two invoices
            if FacturaCfdi.objects.filter(orden=orden, estatus_timbrado__in=ACTIVAS).exists():
                return _err("ya_facturada", status.HTTP_409_CONFLICT)
            if orden.facturas_globales.filter(estatus_timbrado__in=ACTIVAS).exists():
                # The month's global invoice already covers it. To invoice it by itself, cancel the global invoice first.
                return _err("ya_en_factura_global", status.HTTP_409_CONFLICT)
            ref_fecha = orden.ts_fin or orden.creado_en
            f = FacturaCfdi.objects.create(
                orden=orden, receptor_rfc=rfc, receptor_nombre=d["razon_social"].strip(), receptor_cp=d["codigo_postal"],
                receptor_regimen=d["regimen_fiscal"], uso_cfdi=d["uso_cfdi"], metodo_sat=metodo, forma_pago_sat=forma,
                mes_fiscal=ref_fecha.strftime("%Y-%m"), emisor_rfc=settings.CFDI_EMISOR_RFC,
            )
        # The network call happens outside the transaction: the row above already marks the attempt as in flight.
        solicitud = cfdi.SolicitudCfdi(
            referencia_interna=str(f.pk),
            receptor=cfdi.Receptor(rfc, f.receptor_nombre, f.receptor_cp, f.receptor_regimen, f.uso_cfdi, "" if orden.cliente.sin_cuenta else orden.cliente.correo),
            descripcion=f"Servicio de arrastre de vehículo {orden.folio_global or ''}".strip(),
            total=Decimal(orden.total_final), metodo_pago=metodo, forma_pago=forma,
        )
        try:
            r = proveedor.timbrar(solicitud)
        except cfdi.ErrorProveedor as e:
            f.estatus_timbrado, f.error_pac = EstatusTimbrado.ERROR, e.codigo[:40]
            f.save(update_fields=["estatus_timbrado", "error_pac"])
            registrar(request.user, "cliente", "factura_error", folio=orden.folio_global or "", factura=str(f.pk), codigo=e.codigo)
            return _err("pac_error", status.HTTP_502_BAD_GATEWAY, motivo=e.codigo, detalle=e.detalle, factura=str(f.pk))
        nuevo = EstatusTimbrado.PENDIENTE if r.pendiente else EstatusTimbrado.TIMBRADA  # pending: the PAC will stamp it, see `actualizar`
        f.estatus_timbrado, f.uuid_sat, f.pac_referencia, f.es_prueba, f.error_pac = nuevo, r.uuid_sat, r.referencia[:80], r.es_prueba, ""
        f.save(update_fields=["estatus_timbrado", "uuid_sat", "pac_referencia", "es_prueba", "error_pac"])
        registrar(request.user, "cliente", "factura_pendiente" if r.pendiente else "factura_timbrada", folio=orden.folio_global or "", factura=str(f.pk), uuid=r.uuid_sat, prueba=r.es_prueba)
        if not r.pendiente:
            emails.enviar_al_confirmar(f.pk)
        return Response(_json(f), status=status.HTTP_201_CREATED)


def _refrescar(f: FacturaCfdi, proveedor) -> None:
    """Ask the PAC where a pending stamp or a pending cancellation stands and record it. Never raises: the list must still load."""
    if f.estatus_timbrado not in EN_TRAMITE or not f.pac_referencia or proveedor is None:
        return
    try:
        e = proveedor.consultar(f.pac_referencia)
    except cfdi.ErrorProveedor:
        return
    nuevo = {"timbrada": EstatusTimbrado.TIMBRADA, "cancelada": EstatusTimbrado.CANCELADA, "cancelando": EstatusTimbrado.CANCELANDO}.get(e.estado)
    if nuevo is None or (nuevo == f.estatus_timbrado and e.uuid_sat == f.uuid_sat):
        return
    f.estatus_timbrado, f.uuid_sat = nuevo, e.uuid_sat or f.uuid_sat
    f.save(update_fields=["estatus_timbrado", "uuid_sat"])
    registrar(None, "sistema", "factura_actualizada", factura=str(f.pk), estatus=nuevo, uuid=f.uuid_sat)


class FacturasDeOrdenView(APIView):
    @extend_schema(responses={200: None})
    def get(self, request, pk):
        orden = get_object_or_404(Orden, pk=pk)
        if not _puede(request.user, orden):
            return _err("sin_permiso", status.HTTP_403_FORBIDDEN)
        facturas = list(orden.facturas.order_by("-creado_en"))
        if any(f.estatus_timbrado in EN_TRAMITE for f in facturas):
            proveedor = cfdi.obtener_proveedor()
            for f in facturas:
                _refrescar(f, proveedor)
        return Response([_json(f) for f in facturas])


class ActualizarFacturaView(APIView):
    """Same check the list does, on demand for one invoice (the Central screen's refresh button)."""

    throttle_classes = [ThrottleFactura]

    @extend_schema(request=None, responses={200: None})
    def post(self, request, pk):
        f = get_object_or_404(FacturaCfdi.objects.select_related("orden"), pk=pk)
        if not puede_factura(request.user, f):
            return _err("sin_permiso", status.HTTP_403_FORBIDDEN)
        _refrescar(f, cfdi.obtener_proveedor())
        return Response(_json(f))


class ArchivoFacturaView(APIView):
    @extend_schema(responses={200: None})
    def get(self, request, pk, tipo):
        if tipo not in ("pdf", "xml"):
            return _err("tipo_invalido")
        f = get_object_or_404(FacturaCfdi.objects.select_related("orden"), pk=pk)
        if not puede_factura(request.user, f):
            return _err("sin_permiso", status.HTTP_403_FORBIDDEN)
        if f.estatus_timbrado != EstatusTimbrado.TIMBRADA or not f.pac_referencia:
            return _err("factura_no_timbrada", status.HTTP_409_CONFLICT)
        proveedor = cfdi.obtener_proveedor()
        if proveedor is None:
            return _err("facturacion_no_configurada", status.HTTP_503_SERVICE_UNAVAILABLE)
        try:
            contenido, tipo_mime = proveedor.descargar(f.pac_referencia, tipo)
        except cfdi.ErrorProveedor as e:
            return _err("pac_error", status.HTTP_502_BAD_GATEWAY, motivo=e.codigo)
        resp = HttpResponse(contenido, content_type=tipo_mime)
        resp["Content-Disposition"] = f'attachment; filename="factura-{f.uuid_sat or f.pk}.{tipo}"'
        return resp


class CancelarFacturaSerializer(serializers.Serializer):
    motivo = serializers.ChoiceField(choices=["01", "02", "03", "04"], default="02")  # SAT cancellation motives
    sustitucion = serializers.CharField(max_length=80, required=False, allow_blank=True)  # id or UUID of the replacement invoice

    def validate(self, d):
        if d["motivo"] in ("01", "04") and not d.get("sustitucion", "").strip():
            raise serializers.ValidationError({"sustitucion": "Con el motivo 01 o 04 hay que indicar la factura que la sustituye."})
        return d


class CancelarFacturaView(APIView):
    permission_classes = [EsAdminOSuperior]
    throttle_classes = [ThrottleFactura]

    @extend_schema(request=CancelarFacturaSerializer, responses={200: None})
    def post(self, request, pk):
        s = CancelarFacturaSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        f = get_object_or_404(FacturaCfdi, pk=pk)
        if f.estatus_timbrado != EstatusTimbrado.TIMBRADA:
            return _err("factura_no_timbrada", status.HTTP_409_CONFLICT)
        if f.complementos.filter(estatus_timbrado__in=ACTIVAS).exists():
            return _err("tiene_complementos_activos", status.HTTP_409_CONFLICT)  # the SAT wants the payment complements cancelled first
        proveedor = cfdi.obtener_proveedor()
        if proveedor is None:
            return _err("facturacion_no_configurada", status.HTTP_503_SERVICE_UNAVAILABLE)
        try:
            resultado = proveedor.cancelar(f.pac_referencia, s.validated_data["motivo"], s.validated_data.get("sustitucion", "").strip())
        except cfdi.ErrorProveedor as e:
            return _err("pac_error", status.HTTP_502_BAD_GATEWAY, motivo=e.codigo, detalle=e.detalle)
        # The SAT may need the receptor's approval: until it answers the invoice stays valid and the status is "cancelando".
        f.estatus_timbrado = EstatusTimbrado.CANCELADA if resultado == "cancelada" else EstatusTimbrado.CANCELANDO
        f.save(update_fields=["estatus_timbrado"])
        registrar(request.user, "central", "factura_cancelada" if resultado == "cancelada" else "factura_cancelacion_solicitada",
                  folio=(f.orden.folio_global if f.orden_id else f"global {f.mes_fiscal}") or "", factura=str(f.pk), motivo=s.validated_data["motivo"])
        return Response(_json(f))
