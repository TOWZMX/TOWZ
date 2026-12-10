"""Central records the transfers an organization makes for its credit orders. Admins only."""
from decimal import Decimal

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import EsAdminOSuperior
from apps.orders.models import MetodoPago, Orden

from . import credito
from .views_cfdi import _err


class PagoCreditoSerializer(serializers.Serializer):
    monto = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    fecha_pago = serializers.DateField()
    referencia = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")


def _json_pago(p) -> dict:
    return {"id": str(p.pk), "monto": str(p.monto), "fecha_pago": p.fecha_pago.isoformat(), "referencia": p.referencia,
            "creado_en": p.creado_en.isoformat()}


class PagoCreditoView(APIView):
    """GET: the payments recorded for a credit order and its balance. POST: record one."""

    permission_classes = [EsAdminOSuperior]

    @extend_schema(responses={200: None})
    def get(self, request, pk):
        o = get_object_or_404(Orden, pk=pk, metodo_pago=MetodoPago.CREDITO_PPD)
        return Response({**credito.resumen(o), "pagos": [_json_pago(p) for p in o.pagos_credito.order_by("fecha_pago", "creado_en")]})

    @extend_schema(request=PagoCreditoSerializer, responses={201: None})
    def post(self, request, pk):
        s = PagoCreditoSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        get_object_or_404(Orden, pk=pk)
        try:
            o, p = credito.registrar_pago(pk, request.user, d["monto"], d["fecha_pago"], d["referencia"])
        except credito.ErrorCredito as e:
            return _err(e.codigo, e.http, **e.extra)
        return Response({**_json_pago(p), **credito.resumen(o)}, status=status.HTTP_201_CREATED)
