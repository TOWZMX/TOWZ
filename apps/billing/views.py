"""Owner payouts: Central generates and settles them; an owner sees their own."""
from datetime import date
from decimal import Decimal

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Organizacion, RolUsuario
from apps.accounts.permissions import EsAdminOSuperior, rol_requerido
from apps.orders.services import ReglaDeNegocio, saldo_efectivo

from . import payouts
from .models import PagoSocio

PuedeVer = rol_requerido(RolUsuario.ADMIN, RolUsuario.SUPERUSUARIO, RolUsuario.CONSULTOR, RolUsuario.SOCIO_FLOTILLA)


def _regla(e: ReglaDeNegocio):
    return Response({"codigo": e.codigo}, status=e.http)


def _enmascarar(clabe: str) -> str:
    return ("•" * (len(clabe) - 4) + clabe[-4:]) if len(clabe) > 4 else clabe


def _pago_json(p: PagoSocio) -> dict:
    return {
        "id": str(p.pk), "organizacion": p.organizacion.nombre_comercial, "organizacion_id": str(p.organizacion_id),
        "periodo_inicio": p.periodo_inicio, "periodo_fin": p.periodo_fin,
        "monto_bruto": str(p.monto_bruto), "compensacion_efectivo": str(p.compensacion_efectivo), "monto_neto": str(p.monto_neto),
        "estatus": p.estatus, "referencia": p.conekta_referencia, "clabe_destino": _enmascarar(p.clabe_destino),
        "ordenes": p.ordenes.count(), "creado_en": p.creado_en,
        "retenido_sin_clabe": p.estatus == "retenido",
    }


class PagosSocioView(APIView):
    """Admins see every payout (filter with ?organizacion= and ?estatus=); an owner sees only their own."""

    permission_classes = [PuedeVer]

    @extend_schema(responses={200: None})
    def get(self, request):
        qs = PagoSocio.objects.select_related("organizacion").order_by("-periodo_fin", "organizacion__nombre_comercial")
        u = request.user
        if u.rol == RolUsuario.SOCIO_FLOTILLA:
            qs = qs.filter(organizacion_id=u.organizacion_id) if u.organizacion_id else qs.none()
        elif request.query_params.get("organizacion"):
            qs = qs.filter(organizacion_id=request.query_params["organizacion"])
        if request.query_params.get("estatus"):
            qs = qs.filter(estatus=request.query_params["estatus"])
        return Response([_pago_json(p) for p in qs[:200]])


class GenerarSerializer(serializers.Serializer):
    fecha = serializers.DateField(required=False)
    simular = serializers.BooleanField(default=True)
    organizacion = serializers.UUIDField(required=False)


class GenerarPagosView(APIView):
    """Create the payouts of the last full week. Defaults to a dry run (`simular: true`); send `simular: false` to create them."""

    permission_classes = [EsAdminOSuperior]

    @extend_schema(request=GenerarSerializer, responses={200: None})
    def post(self, request):
        s = GenerarSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        org = None
        if d.get("organizacion"):
            org = Organizacion.objects.filter(pk=d["organizacion"]).first()
            if not org:
                return Response({"codigo": "organizacion_no_existe"}, status=404)
        r = payouts.generar(d.get("fecha"), simular=d["simular"], organizacion=org, admin=request.user)
        return Response({
            "periodo_inicio": r.periodo_inicio, "periodo_fin": r.periodo_fin, "simulacion": r.simulacion,
            "organizaciones": [{**o.__dict__, "bruto": str(o.bruto), "compensacion": str(o.compensacion), "neto": str(o.neto)} for o in r.organizaciones],
        })


class DispersadoSerializer(serializers.Serializer):
    referencia = serializers.CharField(max_length=80)


class FallidoSerializer(serializers.Serializer):
    motivo = serializers.CharField(max_length=200, allow_blank=True, default="")


class MarcarDispersadoView(APIView):
    permission_classes = [EsAdminOSuperior]

    @extend_schema(request=DispersadoSerializer, responses={200: None})
    def post(self, request, pk):
        s = DispersadoSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if not PagoSocio.objects.filter(pk=pk).exists():
            return Response({"codigo": "pago_no_existe"}, status=404)
        try:
            p = payouts.marcar_dispersado(pk, request.user, s.validated_data["referencia"])
        except ReglaDeNegocio as e:
            return _regla(e)
        return Response(_pago_json(p))


class MarcarFallidoView(APIView):
    permission_classes = [EsAdminOSuperior]

    @extend_schema(request=FallidoSerializer, responses={200: None})
    def post(self, request, pk):
        s = FallidoSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if not PagoSocio.objects.filter(pk=pk).exists():
            return Response({"codigo": "pago_no_existe"}, status=404)
        try:
            p = payouts.marcar_fallido(pk, request.user, s.validated_data["motivo"])
        except ReglaDeNegocio as e:
            return _regla(e)
        return Response(_pago_json(p))


class LiquidarSerializer(serializers.Serializer):
    organizacion = serializers.UUIDField()
    monto = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    nota = serializers.CharField(max_length=250, allow_blank=True, default="")


class LiquidarEfectivoView(APIView):
    """The owner paid TOWZ some of the cash balance it owes. Records it and resumes cash trips if the balance is back under the limit."""

    permission_classes = [EsAdminOSuperior]

    @extend_schema(request=LiquidarSerializer, responses={200: None})
    def post(self, request):
        s = LiquidarSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if not Organizacion.objects.filter(pk=d["organizacion"]).exists():
            return Response({"codigo": "organizacion_no_existe"}, status=404)
        try:
            payouts.liquidar(d["organizacion"], d["monto"], request.user, d["nota"])
        except ReglaDeNegocio as e:
            return _regla(e)
        org = Organizacion.objects.get(pk=d["organizacion"])
        return Response({"saldo": str(saldo_efectivo(org)), "efectivo_suspendido": org.efectivo_suspendido, "bloqueo_manual": org.bloqueo_manual})


class BloqueoEfectivoSerializer(serializers.Serializer):
    organizacion = serializers.UUIDField()
    bloqueado = serializers.BooleanField()
    nota = serializers.CharField(max_length=200, allow_blank=True, default="")


class BloqueoEfectivoView(APIView):
    """An admin switches cash off for a fleet by hand (`bloqueado: true`) or lifts that block (`false`).
    A manual block is not lifted by the owner paying its balance: only this call lifts it."""

    permission_classes = [EsAdminOSuperior]

    @extend_schema(request=BloqueoEfectivoSerializer, responses={200: None})
    def post(self, request):
        s = BloqueoEfectivoSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if not Organizacion.objects.filter(pk=d["organizacion"], tipo_entidad="flotilla").exists():
            return Response({"codigo": "organizacion_no_existe"}, status=404)
        fn = payouts.bloquear_efectivo if d["bloqueado"] else payouts.desbloquear_efectivo
        org = fn(d["organizacion"], request.user, d["nota"])
        return Response({"efectivo_suspendido": org.efectivo_suspendido, "bloqueo_manual": org.bloqueo_manual, "saldo": str(saldo_efectivo(org))})
